"""Plain text output."""


def table(headers, rows):
    rows = [[str(c) for c in r] for r in rows]
    widths = [len(h) for h in headers]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    lines = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip()]
    for r in rows:
        lines.append("  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip())
    return "\n".join(lines)


def header(p):
    s = "%d files, %d lines, %d entries" % (p["files"], p["lines"], p["entries"])
    extra = []
    if p["bad_lines"]:
        extra.append("%d bad lines" % p["bad_lines"])
    if p["non_object_lines"]:
        extra.append("%d non-object lines" % p["non_object_lines"])
    if p["unreadable_files"]:
        extra.append("%d unreadable files" % p["unreadable_files"])
    return s + (" (" + ", ".join(extra) + ")" if extra else "")


def scan_text(p, seconds=None):
    out = [header(p) + ("; %.1f s" % seconds if seconds is not None else "")]
    rows = []
    for name, t in sorted(p["types"].items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        flags = ",".join(
            "%s=%d" % (k, n) for k, n in sorted(t["flags"].items()) if n
        )
        rows.append([name, t["count"], t["first_version"], t["last_version"],
                     len(t["keys"]), flags])
    out += ["", table(["type", "count", "first", "last", "keys", "true flags"], rows)]
    if p["content"]:
        crow = [[c, i["n"], i["first"], i["last"]]
                for c, i in sorted(p["content"].items(), key=lambda kv: -kv[1]["n"])]
        out += ["", table(["content part", "count", "first", "last"], crow)]
    return "\n".join(out)


def diff_text(d, base, cur):
    out = ["baseline: " + header(base), "now:      " + header(cur), ""]
    if not d["drift"]:
        out.append("no drift")
        return "\n".join(out)
    if d["new_types"]:
        out += ["NEW types",
                table(["type", "count", "first seen in"],
                      [[x["type"], x["count"], x["first_version"]] for x in d["new_types"]]), ""]
    if d["vanished_types"]:
        out += ["VANISHED types",
                table(["type", "baseline count", "last seen in"],
                      [[x["type"], x["baseline_count"], x["last_version"]]
                       for x in d["vanished_types"]]), ""]
    if d["new_keys"]:
        rows = [[t, x["key"], x["count"], x["first_version"]]
                for t, xs in d["new_keys"].items() for x in xs]
        out += ["NEW keys", table(["type", "key", "count", "first seen in"], rows), ""]
    if d["vanished_keys"]:
        rows = [[t, x["key"], "%d%%" % round(x["baseline_share"] * 100), x["last_version"]]
                for t, xs in d["vanished_keys"].items() for x in xs]
        out += ["VANISHED keys", table(["type", "key", "baseline share", "last seen in"], rows), ""]
    if d["new_content"]:
        out += ["NEW content parts",
                table(["part", "count", "first seen in"],
                      [[x["type"], x["count"], x["first_version"]] for x in d["new_content"]]), ""]
    return "\n".join(out).rstrip()


def check_text(c):
    out = []
    if c["missing_types"]:
        out.append("missing types: " + ", ".join(c["missing_types"]))
    for t, keys in c["missing_keys"].items():
        out.append("missing keys in %s: %s" % (t, ", ".join(keys)))
    if c["missing_content"]:
        out.append("missing content parts: " + ", ".join(c["missing_content"]))
    if c["ok"]:
        out.append("all expectations found")
    out.append("")
    out.append("coverage: %.1f%% of observed types, %.1f%% of entries"
               % (c["coverage_types_pct"], c["coverage_entries_pct"]))
    if c["uncovered_types"]:
        out += ["", "observed types your tool does not list",
                table(["type", "count"], [[x["type"], x["count"]] for x in c["uncovered_types"]])]
    if c["uncovered_content"]:
        out += ["", "observed content parts your tool does not list: "
                + ", ".join(c["uncovered_content"])]
    return "\n".join(out)
