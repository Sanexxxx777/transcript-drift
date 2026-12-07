"""Build a shape profile of Claude Code transcripts.

Only key names, type names, counts and versions are kept. Values are read
to be classified (bool or not, string or not) and then dropped.
"""

import json
import os
import re
import time
from collections import Counter
from functools import lru_cache

from . import __version__

FORMAT = 1
UNKNOWN = "unknown"
DYNAMIC = "<dynamic-key>"
CONTENT_TYPES_FOR = ("user", "assistant")

_HEX = re.compile(r"[0-9a-fA-F-]{25,}")
_VERSION = re.compile(r"\d+(\.\d+){1,3}[\w.+-]{0,16}")


@lru_cache(maxsize=8192)
def bucket(name):
    """Return the name, or DYNAMIC if it looks like data rather than a key."""
    if len(name) > 40 or _HEX.fullmatch(name):
        return DYNAMIC
    for ch in name:
        if ch in " /\\\t\r\n":
            return DYNAMIC
    return name


def version_key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def _summary(counter):
    known = [v for v in counter if v != UNKNOWN]
    return {
        "n": sum(counter.values()),
        "first": min(known, key=version_key) if known else UNKNOWN,
        "last": max(known, key=version_key) if known else UNKNOWN,
    }


def _type_name(entry):
    if "type" not in entry:
        return "<none>"
    t = entry["type"]
    if not isinstance(t, str):
        return "<non-string>"
    return bucket(t)


def find_files(root, since=None, last=None):
    """List *.jsonl files under root, newest first, optionally limited."""
    found = []
    for dirpath, _dirs, names in os.walk(root):
        for name in names:
            if name.endswith(".jsonl"):
                path = os.path.join(dirpath, name)
                try:
                    found.append((os.stat(path).st_mtime, path))
                except OSError:
                    continue
    if since is not None:
        cutoff = time.time() - since * 86400
        found = [f for f in found if f[0] >= cutoff]
    found.sort(reverse=True)
    if last is not None:
        found = found[:last]
    return [p for _m, p in found]


class _Acc:
    def __init__(self):
        self.types = {}
        self.files = 0
        self.lines = 0
        self.bad = 0
        self.non_object = 0
        self.unreadable = 0

    def type_rec(self, name):
        rec = self.types.get(name)
        if rec is None:
            rec = self.types[name] = {
                "versions": Counter(),
                "keys": {},
                "content": {},
                "flags": {},
            }
        return rec


def _count_content(rec, entry, ver):
    message = entry.get("message")
    if not isinstance(message, dict):
        return
    content = message.get("content")
    if isinstance(content, str):
        parts = ["<string>"]
    elif isinstance(content, list):
        parts = []
        for p in content:
            if not isinstance(p, dict):
                parts.append("<non-object>")
            elif "type" not in p:
                parts.append("<none>")
            elif isinstance(p["type"], str):
                parts.append(bucket(p["type"]))
            else:
                parts.append("<non-string>")
    else:
        return
    for ptype in parts:
        c = rec["content"].get(ptype)
        if c is None:
            c = rec["content"][ptype] = Counter()
        c[ver] += 1


def _scan_file(path, acc):
    ver = UNKNOWN
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        acc.unreadable += 1
        return
    acc.files += 1
    with fh:
        try:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                acc.lines += 1
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):
                    acc.bad += 1
                    continue
                if not isinstance(entry, dict):
                    acc.non_object += 1
                    continue
                v = entry.get("version")
                if isinstance(v, str) and _VERSION.fullmatch(v):
                    ver = v
                rec = acc.type_rec(_type_name(entry))
                rec["versions"][ver] += 1
                keys = rec["keys"]
                flags = rec["flags"]
                seen = set()
                for k, val in entry.items():
                    bk = bucket(k)
                    if bk in seen:
                        continue
                    seen.add(bk)
                    c = keys.get(bk)
                    if c is None:
                        c = keys[bk] = Counter()
                    c[ver] += 1
                    if isinstance(val, bool):
                        flags[bk] = flags.get(bk, 0) + (1 if val else 0)
                if entry.get("type") in CONTENT_TYPES_FOR:
                    _count_content(rec, entry, ver)
        except OSError:
            acc.unreadable += 1


def build_profile(paths):
    acc = _Acc()
    for p in paths:
        _scan_file(p, acc)
    types = {}
    content_all = {}
    entries = 0
    for name, rec in acc.types.items():
        vs = _summary(rec["versions"])
        entries += vs["n"]
        content = {}
        for ctype, counter in rec["content"].items():
            content[ctype] = _summary(counter)
            content_all.setdefault(ctype, Counter()).update(counter)
        types[name] = {
            "count": vs["n"],
            "first_version": vs["first"],
            "last_version": vs["last"],
            "unversioned": rec["versions"].get(UNKNOWN, 0),
            "keys": {k: _summary(c) for k, c in rec["keys"].items()},
            "content": content,
            "flags": dict(rec["flags"]),
        }
    return {
        "format": FORMAT,
        "tool_version": __version__,
        "files": acc.files,
        "lines": acc.lines,
        "entries": entries,
        "bad_lines": acc.bad,
        "non_object_lines": acc.non_object,
        "unreadable_files": acc.unreadable,
        "types": types,
        "content": {c: _summary(counter) for c, counter in content_all.items()},
    }
