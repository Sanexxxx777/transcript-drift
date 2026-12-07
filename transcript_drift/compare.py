"""Compare two profiles (diff) and check a profile against expectations."""

VANISH_SHARE = 0.5


def diff(base, cur):
    bt, ct = base["types"], cur["types"]
    out = {
        "new_types": [],
        "vanished_types": [],
        "new_keys": {},
        "vanished_keys": {},
        "new_content": [],
    }
    for name in sorted(ct):
        if name not in bt:
            out["new_types"].append(
                {"type": name, "count": ct[name]["count"],
                 "first_version": ct[name]["first_version"]}
            )
    for name in sorted(bt):
        if name not in ct:
            out["vanished_types"].append(
                {"type": name, "baseline_count": bt[name]["count"],
                 "last_version": bt[name]["last_version"]}
            )
    for name in sorted(set(bt) & set(ct)):
        bkeys, ckeys = bt[name]["keys"], ct[name]["keys"]
        new = [
            {"key": k, "count": ckeys[k]["n"], "first_version": ckeys[k]["first"]}
            for k in sorted(ckeys) if k not in bkeys
        ]
        if new:
            out["new_keys"][name] = new
        gone = []
        total = bt[name]["count"]
        for k in sorted(bkeys):
            share = bkeys[k]["n"] / total if total else 0.0
            if k not in ckeys and share >= VANISH_SHARE:
                gone.append({"key": k, "baseline_share": round(share, 3),
                             "last_version": bkeys[k]["last"]})
        if gone:
            out["vanished_keys"][name] = gone
    for c in sorted(cur["content"]):
        if c not in base["content"]:
            info = cur["content"][c]
            out["new_content"].append(
                {"type": c, "count": info["n"], "first_version": info["first"]}
            )
    out["drift"] = bool(
        out["new_types"] or out["vanished_types"] or out["new_keys"]
        or out["vanished_keys"] or out["new_content"]
    )
    return out


class ExpectError(ValueError):
    pass


def parse_expect(data):
    """Validate an expectations dict; return (types: {name: [keys]}, content: [names])."""
    if not isinstance(data, dict):
        raise ExpectError("expectations must be a JSON object")
    types = data.get("types", {})
    if isinstance(types, list):
        types = {t: [] for t in types}
    if not isinstance(types, dict):
        raise ExpectError('"types" must be an object or a list')
    for name, keys in types.items():
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            raise ExpectError('keys of type "%s" must be a list of strings' % name)
    content = data.get("content", [])
    if not isinstance(content, list) or not all(isinstance(c, str) for c in content):
        raise ExpectError('"content" must be a list of strings')
    return types, content


def check(expect, cur):
    types, content = parse_expect(expect)
    ct = cur["types"]
    missing_types = sorted(t for t in types if t not in ct)
    missing_keys = {}
    for t, keys in sorted(types.items()):
        if t in ct:
            gone = [k for k in keys if k not in ct[t]["keys"]]
            if gone:
                missing_keys[t] = gone
    missing_content = sorted(c for c in content if c not in cur["content"])
    uncovered = sorted(t for t in ct if t not in types)
    uncovered_content = sorted(c for c in cur["content"] if c not in content)
    n_types = len(ct)
    n_entries = sum(v["count"] for v in ct.values())
    covered_entries = sum(v["count"] for t, v in ct.items() if t in types)
    out = {
        "missing_types": missing_types,
        "missing_keys": missing_keys,
        "missing_content": missing_content,
        "uncovered_types": [
            {"type": t, "count": ct[t]["count"]} for t in uncovered
        ],
        "uncovered_content": uncovered_content,
        "coverage_types_pct": round(100.0 * (n_types - len(uncovered)) / n_types, 1)
        if n_types else 100.0,
        "coverage_entries_pct": round(100.0 * covered_entries / n_entries, 1)
        if n_entries else 100.0,
    }
    out["ok"] = not (missing_types or missing_keys or missing_content)
    return out
