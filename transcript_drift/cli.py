import argparse
import json
import os
import sys
import time

from . import __version__, compare, profile, report

DEFAULT_ROOT = "~/.claude/projects"
DEFAULT_BASELINE = ".transcript-drift.json"


class Fail(Exception):
    pass


def _common():
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--root", default=DEFAULT_ROOT,
                   help="transcript directory (default: %s)" % DEFAULT_ROOT)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--since", type=float, metavar="DAYS",
                   help="only files modified in the last DAYS days")
    g.add_argument("--last", type=int, metavar="N",
                   help="only the N most recently modified files")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    return p


def _parser():
    common = _common()
    ap = argparse.ArgumentParser(
        prog="transcript-drift",
        description="Notice when the Claude Code transcript format changes.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan", parents=[common], help="print the shape profile")
    b = sub.add_parser("baseline", help="baseline commands")
    bsub = b.add_subparsers(dest="bcmd", required=True)
    save = bsub.add_parser("save", parents=[common], help="write the profile to a file")
    save.add_argument("--out", default=DEFAULT_BASELINE)
    d = sub.add_parser("diff", parents=[common], help="compare with a baseline")
    d.add_argument("--baseline", default=DEFAULT_BASELINE)
    d.add_argument("--warn-only", action="store_true", help="always exit 0")
    c = sub.add_parser("check", parents=[common], help="check a parser's expectations")
    c.add_argument("--expect", required=True, metavar="FILE")
    return ap


def _load_json(path, what):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as e:
        raise Fail("cannot read %s: %s" % (what, e.strerror or e))
    except ValueError as e:
        raise Fail("%s is not valid JSON: %s" % (what, e))


def _scan(args, need_files=False):
    root = os.path.expanduser(args.root)
    if not os.path.isdir(root):
        raise Fail("not a directory: %s" % args.root)
    paths = profile.find_files(root, args.since, args.last)
    if need_files and not paths:
        raise Fail("no transcripts found in the selected window")
    t0 = time.time()
    prof = profile.build_profile(paths)
    return prof, time.time() - t0


def _dump(obj):
    print(json.dumps(obj, indent=2, sort_keys=True))


def _run(args):
    if args.cmd == "scan":
        prof, secs = _scan(args)
        if args.json:
            _dump(prof)
        else:
            print(report.scan_text(prof, secs))
        return 0
    if args.cmd == "baseline":
        prof, secs = _scan(args, need_files=True)
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                json.dump(prof, fh, indent=1, sort_keys=True)
                fh.write("\n")
        except OSError as e:
            raise Fail("cannot write %s: %s" % (args.out, e.strerror or e))
        print("baseline saved: %s; %.1f s" % (report.header(prof), secs))
        return 0
    if args.cmd == "diff":
        base = _load_json(args.baseline, "baseline")
        if not isinstance(base, dict) or not isinstance(base.get("types"), dict) \
                or not isinstance(base.get("content"), dict):
            raise Fail("baseline file is not a transcript-drift profile")
        cur, _ = _scan(args, need_files=True)
        d = compare.diff(base, cur)
        if args.json:
            _dump(d)
        else:
            print(report.diff_text(d, base, cur))
        return 1 if d["drift"] and not args.warn_only else 0
    if args.cmd == "check":
        expect = _load_json(args.expect, "expectations file")
        cur, _ = _scan(args, need_files=True)
        try:
            c = compare.check(expect, cur)
        except compare.ExpectError as e:
            raise Fail("bad expectations file: %s" % e)
        if args.json:
            _dump(c)
        else:
            print(report.check_text(c))
        return 0 if c["ok"] else 1
    raise Fail("unknown command")


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except Fail as e:
        print("transcript-drift: %s" % e, file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0
