import json
import os
import subprocess
import sys
import time

import pytest

from transcript_drift import cli, compare, profile

SECRET = "sk-LIVE-planted-secret-4242"
HEXKEY = "deadbeef" * 5  # 40 hex chars


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def asst(ver=None, **extra):
    e = {"type": "assistant", "uuid": "u1",
         "message": {"content": [{"type": "text", "text": "hi"}]}}
    if ver:
        e["version"] = ver
    e.update(extra)
    return e


def user(ver=None, **extra):
    e = {"type": "user", "uuid": "u2", "message": {"content": "hello"}}
    if ver:
        e["version"] = ver
    e.update(extra)
    return e


def prof(root):
    return profile.build_profile(profile.find_files(str(root)))


# ---- profile ---------------------------------------------------------------

def test_counts_and_content_parts(root, mk):
    mk(root / "p" / "s.jsonl", [
        asst("2.0.1"), asst(),
        user(),
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "x"}, {"type": "text", "text": "a"}]}},
    ])
    p = prof(root)
    assert p["types"]["assistant"]["count"] == 3
    assert p["types"]["user"]["count"] == 1
    assert p["content"]["text"]["n"] == 3
    assert p["content"]["tool_use"]["n"] == 1
    assert p["content"]["<string>"]["n"] == 1
    assert p["types"]["assistant"]["content"]["tool_use"]["n"] == 1


def test_version_inference(root, mk):
    mk(root / "p" / "s.jsonl", [
        {"type": "summary"},                 # before any version: unknown
        {"type": "system", "version": "2.0.9"},
        {"type": "summary"},                 # inherits 2.0.9
        {"type": "system", "version": "2.1.0"},
        {"type": "summary"},                 # inherits 2.1.0
    ])
    mk(root / "p" / "t.jsonl", [{"type": "summary"}])  # new file: unknown again
    p = prof(root)
    s = p["types"]["summary"]
    assert s["count"] == 4
    assert s["unversioned"] == 2
    assert s["first_version"] == "2.0.9"
    assert s["last_version"] == "2.1.0"
    sysv = p["types"]["system"]
    assert (sysv["first_version"], sysv["last_version"]) == ("2.0.9", "2.1.0")


def test_version_order_is_numeric_not_text(root, mk):
    mk(root / "s.jsonl", [
        {"type": "a", "version": "2.0.9"}, {"type": "a", "version": "2.0.10"}])
    assert prof(root)["types"]["a"]["last_version"] == "2.0.10"


def test_junk_version_string_is_ignored(root, mk):
    mk(root / "s.jsonl", [{"type": "a", "version": SECRET + " / x"}])
    t = prof(root)["types"]["a"]
    assert t["first_version"] == "unknown"
    assert SECRET not in json.dumps(prof(root))


def test_bad_lines_are_skipped_and_counted(root, mk):
    mk(root / "s.jsonl", [
        {"type": "a"}, "{not json", "", "[1, 2]", '"str"', {"type": "a"}])
    p = prof(root)
    assert p["bad_lines"] == 1
    assert p["non_object_lines"] == 2
    assert p["types"]["a"]["count"] == 2
    assert p["lines"] == 5  # blank lines are not counted


def test_nested_subagents_dir_is_walked(root, mk):
    mk(root / "proj" / "one.jsonl", [{"type": "a"}])
    mk(root / "proj" / "one" / "subagents" / "agent-1.jsonl", [{"type": "b"}])
    mk(root / "proj" / "notes.txt", [])
    p = prof(root)
    assert p["files"] == 2
    assert set(p["types"]) == {"a", "b"}


@pytest.mark.parametrize("key", [
    "/home/someone/file.py", "has space", "C:\\dir\\x", HEXKEY,
    "a-b-c-d-e-f-0123456789abcdef0123", "k" * 41,
])
def test_dynamic_key_bucketing(root, mk, key):
    mk(root / "s.jsonl", [{"type": "a", key: 1, "uuid": "x"}])
    keys = prof(root)["types"]["a"]["keys"]
    assert profile.DYNAMIC in keys
    assert key not in keys
    assert "uuid" in keys


def test_normal_keys_are_kept(root, mk):
    names = ["isSidechain", "parentUuid", "data-flow-records", "tool_use_id", "x" * 40]
    mk(root / "s.jsonl", [dict({"type": "a"}, **{n: 1 for n in names})])
    keys = prof(root)["types"]["a"]["keys"]
    assert all(n in keys for n in names)
    assert profile.DYNAMIC not in keys


def test_many_dynamic_keys_count_once_per_entry(root, mk):
    mk(root / "s.jsonl", [{"type": "a", "a b": 1, "c d": 2, "e f": 3}])
    k = prof(root)["types"]["a"]["keys"][profile.DYNAMIC]
    assert k["n"] == 1


def test_flags_true_count(root, mk):
    mk(root / "s.jsonl", [
        {"type": "a", "isMeta": True}, {"type": "a", "isMeta": False},
        {"type": "a", "isMeta": True}, {"type": "a", "isSidechain": False},
        {"type": "a", "n": 1}])
    f = prof(root)["types"]["a"]["flags"]
    assert f["isMeta"] == 2
    assert f["isSidechain"] == 0
    assert "n" not in f


def test_odd_type_values(root, mk):
    mk(root / "s.jsonl", [{"x": 1}, {"type": 5}, {"type": None},
                          {"type": "path/like/type"}])
    assert set(prof(root)["types"]) == {"<none>", "<non-string>", profile.DYNAMIC}


def test_odd_content_shapes(root, mk):
    mk(root / "s.jsonl", [
        {"type": "user", "message": "plain"},
        {"type": "user", "message": {"content": None}},
        {"type": "user", "message": {"content": ["x", {"a": 1}, {"type": 3}]}},
    ])
    c = prof(root)["content"]
    assert set(c) == {"<non-object>", "<none>", "<non-string>"}


def test_window_options(root, mk):
    old = mk(root / "old.jsonl", [{"type": "old"}])
    mk(root / "mid.jsonl", [{"type": "mid"}])
    mk(root / "new.jsonl", [{"type": "new"}])
    now = time.time()
    os.utime(old, (now - 10 * 86400,) * 2)
    os.utime(root / "mid.jsonl", (now - 5 * 86400,) * 2)
    assert len(profile.find_files(str(root), last=2)) == 2
    assert set(prof_of(root, last=1)["types"]) == {"new"}
    assert set(prof_of(root, since=7)["types"]) == {"mid", "new"}


def prof_of(root, **kw):
    return profile.build_profile(profile.find_files(str(root), **kw))


# ---- diff ------------------------------------------------------------------

def base_and_cur(tmp_path, mk, base_entries, cur_entries):
    b, c = tmp_path / "b", tmp_path / "c"
    mk(b / "s.jsonl", base_entries)
    mk(c / "s.jsonl", cur_entries)
    return prof(b), prof(c)


def test_new_type(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [{"type": "a"}],
                        [{"type": "a"}, {"type": "z", "version": "3.0.0"}])
    d = compare.diff(b, c)
    assert d["new_types"] == [{"type": "z", "count": 1, "first_version": "3.0.0"}]
    assert d["drift"]


def test_vanished_type(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [{"type": "a", "version": "2.0.0"}, {"type": "gone", "version": "2.0.0"}],
                        [{"type": "a"}])
    d = compare.diff(b, c)
    assert d["vanished_types"] == [
        {"type": "gone", "baseline_count": 1, "last_version": "2.0.0"}]


def test_new_key_with_version(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [{"type": "a", "k": 1, "version": "2.0.0"}],
                        [{"type": "a", "k": 1, "version": "2.5.0"},
                         {"type": "a", "k": 1, "extra": 1}])
    d = compare.diff(b, c)
    assert d["new_keys"]["a"] == [
        {"key": "extra", "count": 1, "first_version": "2.5.0"}]


def test_vanished_key_over_threshold(tmp_path, mk):
    base = [{"type": "a", "k": 1}, {"type": "a", "k": 1}, {"type": "a"}]  # 67 %
    cur = [{"type": "a"}, {"type": "a"}]
    b, c = base_and_cur(tmp_path, mk, base, cur)
    d = compare.diff(b, c)
    assert [x["key"] for x in d["vanished_keys"]["a"]] == ["k"]
    assert d["vanished_keys"]["a"][0]["baseline_share"] == pytest.approx(0.667, abs=0.001)


def test_vanished_key_under_threshold_is_ignored(tmp_path, mk):
    base = [{"type": "a", "k": 1}, {"type": "a"}, {"type": "a"}]  # 33 %
    b, c = base_and_cur(tmp_path, mk, base, [{"type": "a"}])
    d = compare.diff(b, c)
    assert d["vanished_keys"] == {}
    assert not d["drift"]


def test_vanished_key_exactly_half_counts(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [{"type": "a", "k": 1}, {"type": "a"}],
                        [{"type": "a"}])
    assert "a" in compare.diff(b, c)["vanished_keys"]


def test_key_still_present_a_little_is_not_vanished(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [{"type": "a", "k": 1}],
                        [{"type": "a", "k": 1}] + [{"type": "a"}] * 50)
    assert compare.diff(b, c)["vanished_keys"] == {}


def test_new_content_part(tmp_path, mk):
    base = [asst()]
    cur = [asst("2.2.2"), {"type": "assistant", "version": "2.2.2",
                           "message": {"content": [{"type": "thinking"}]}}]
    b, c = base_and_cur(tmp_path, mk, base, cur)
    d = compare.diff(b, c)
    assert d["new_content"] == [{"type": "thinking", "count": 1, "first_version": "2.2.2"}]


def test_no_drift(tmp_path, mk):
    b, c = base_and_cur(tmp_path, mk, [asst(), user()], [user(), asst(), asst()])
    assert not compare.diff(b, c)["drift"]


# ---- CLI: exit codes, outputs ----------------------------------------------

def test_cli_diff_exit_codes(root, mk, tmp_path, capsys):
    mk(root / "s.jsonl", [asst(), user()])
    bl = str(tmp_path / "base.json")
    code, out, _ = run(capsys, "baseline", "save", "--root", str(root), "--out", bl)
    assert code == 0 and "baseline saved" in out
    code, out, _ = run(capsys, "diff", "--root", str(root), "--baseline", bl)
    assert code == 0 and "no drift" in out
    mk(root / "two.jsonl", [{"type": "brand-new"}])
    code, out, _ = run(capsys, "diff", "--root", str(root), "--baseline", bl)
    assert code == 1 and "NEW types" in out and "brand-new" in out
    code, _, _ = run(capsys, "diff", "--root", str(root), "--baseline", bl, "--warn-only")
    assert code == 0
    code, out, _ = run(capsys, "diff", "--root", str(root), "--baseline", bl, "--json")
    assert code == 1 and json.loads(out)["drift"] is True


def test_cli_errors_exit_2(root, mk, tmp_path, capsys):
    mk(root / "s.jsonl", [asst()])
    code, _, err = run(capsys, "diff", "--root", str(root), "--baseline", str(tmp_path / "none.json"))
    assert code == 2 and "cannot read baseline" in err
    bad = tmp_path / "bad.json"
    bad.write_text("{oops")
    assert run(capsys, "diff", "--root", str(root), "--baseline", str(bad))[0] == 2
    notprof = tmp_path / "np.json"
    notprof.write_text("[]")
    assert run(capsys, "diff", "--root", str(root), "--baseline", str(notprof))[0] == 2
    assert run(capsys, "scan", "--root", str(tmp_path / "missing"))[0] == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run(capsys, "diff", "--root", str(empty), "--baseline", str(notprof))[0] == 2
    assert run(capsys, "baseline", "save", "--root", str(empty), "--out", str(tmp_path / "o.json"))[0] == 2
    assert run(capsys, "scan", "--root", str(empty))[0] == 0  # scan of nothing is fine


def test_cli_scan_text_and_json(root, mk, capsys):
    mk(root / "s.jsonl", [asst("2.0.0"), user(), "{bad"])
    code, out, _ = run(capsys, "scan", "--root", str(root))
    assert code == 0
    assert "assistant" in out and "1 bad lines" in out and "content part" in out
    code, out, _ = run(capsys, "scan", "--root", str(root), "--json", "--last", "5")
    data = json.loads(out)
    assert data["types"]["assistant"]["count"] == 1 and data["bad_lines"] == 1


def test_since_and_last_are_exclusive(root, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["scan", "--root", str(root), "--since", "1", "--last", "2"])
    assert e.value.code == 2


def test_values_never_appear_in_any_output(root, mk, tmp_path, capsys):
    secret_entries = [
        {"type": "user", "cwd": "/home/%s/work" % SECRET, "sessionId": SECRET,
         "gitBranch": SECRET, "version": "2.0.0",
         "message": {"role": "user", "content": SECRET}},
        {"type": "assistant", "uuid": SECRET, "requestId": SECRET,
         "message": {"content": [{"type": "text", "text": SECRET},
                                 {"type": "tool_use", "input": {"cmd": SECRET}}]},
         SECRET + " with space": SECRET, "/path/" + SECRET: SECRET,
         HEXKEY: SECRET, "isMeta": True},
    ]
    mk(root / "s.jsonl", secret_entries)
    bl = tmp_path / "base.json"
    exp = tmp_path / "exp.json"
    exp.write_text(json.dumps({"types": {"assistant": ["uuid"]}, "content": ["text"]}))
    mk(root / "two.jsonl", [{"type": "extra", SECRET + " k": SECRET}])
    runs = [
        ("scan", "--root", str(root)),
        ("scan", "--root", str(root), "--json"),
        ("baseline", "save", "--root", str(root), "--out", str(bl)),
        ("diff", "--root", str(root), "--baseline", str(bl)),
        ("diff", "--root", str(root), "--baseline", str(bl), "--json"),
        ("check", "--root", str(root), "--expect", str(exp)),
        ("check", "--root", str(root), "--expect", str(exp), "--json"),
    ]
    for argv in runs:
        _, out, err = run(capsys, *argv)
        assert SECRET not in out + err, argv
        assert HEXKEY not in out + err, argv
        assert "/home/" not in out + err, argv
    assert SECRET not in bl.read_text()
    assert HEXKEY not in bl.read_text()


def test_module_entry_point(root, mk):
    mk(root / "s.jsonl", [asst()])
    repo = os.path.join(os.path.dirname(__file__), "..")
    r = subprocess.run(
        [sys.executable, "-m", "transcript_drift", "scan", "--root", str(root), "--json"],
        cwd=repo, capture_output=True, text=True)
    assert r.returncode == 0
    assert json.loads(r.stdout)["types"]["assistant"]["count"] == 1


# ---- check -----------------------------------------------------------------

def test_check_coverage_and_missing(root, mk, tmp_path, capsys):
    mk(root / "s.jsonl", [asst()] * 3 + [user()] + [{"type": "mystery"}] * 6)
    exp = tmp_path / "exp.json"
    exp.write_text(json.dumps({
        "types": {"assistant": ["message", "uuid", "gone-key"],
                  "user": ["message"], "never-seen": []},
        "content": ["text", "tool_use"]}))
    code, out, _ = run(capsys, "check", "--root", str(root), "--expect", str(exp), "--json")
    c = json.loads(out)
    assert code == 1
    assert c["missing_types"] == ["never-seen"]
    assert c["missing_keys"] == {"assistant": ["gone-key"]}
    assert c["missing_content"] == ["tool_use"]
    assert c["uncovered_types"] == [{"type": "mystery", "count": 6}]
    assert c["uncovered_content"] == ["<string>"]
    assert c["coverage_types_pct"] == pytest.approx(66.7, abs=0.05)
    assert c["coverage_entries_pct"] == pytest.approx(40.0)
    code, out, _ = run(capsys, "check", "--root", str(root), "--expect", str(exp))
    assert code == 1 and "missing types: never-seen" in out and "mystery" in out


def test_check_ok_exit_0_even_with_uncovered(root, mk, tmp_path, capsys):
    mk(root / "s.jsonl", [asst(), {"type": "other"}])
    exp = tmp_path / "exp.json"
    exp.write_text(json.dumps({"types": {"assistant": ["uuid"]}, "content": ["text"]}))
    code, out, _ = run(capsys, "check", "--root", str(root), "--expect", str(exp))
    assert code == 0 and "all expectations found" in out and "other" in out


def test_check_accepts_type_list_and_rejects_bad_files(root, mk, tmp_path, capsys):
    mk(root / "s.jsonl", [asst()])
    exp = tmp_path / "exp.json"
    exp.write_text(json.dumps({"types": ["assistant"]}))
    assert run(capsys, "check", "--root", str(root), "--expect", str(exp))[0] == 0
    for bad in ('[]', '{"types": 5}', '{"types": {"a": "x"}}', '{"content": [1]}'):
        exp.write_text(bad)
        code, _, err = run(capsys, "check", "--root", str(root), "--expect", str(exp))
        assert code == 2 and "bad expectations" in err, bad
