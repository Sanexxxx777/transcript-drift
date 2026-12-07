# transcript-drift

Tells you when the Claude Code transcript format changes.

Claude Code keeps every session as a JSONL file under `~/.claude/projects/`. The format is not documented. Updates add entry types, rename keys and drop flags without notice. A tool that reads these files then counts wrong and prints no error.

transcript-drift builds a profile of the shape of your transcripts and compares it with an earlier profile. It reports what is new, what is gone and in which Claude Code version the change first showed up.

On one machine, the last 60 transcript files held 28 entry types. Several have no public description that I could find. About half of the entries had no `version` key.

A check on real data: a baseline from 80 sessions of September 2026, compared with 60 sessions of December 2026 (Claude Code 2.1.29x to 2.1.335). The diff found 14 new entry types, the largest of them with about 8,000 entries, and 46 new keys on existing types. Nothing vanished. Each change came with the version where it first appeared. A parser written in September sees none of this.

## What it stores

Only key names, type names, counts and Claude Code versions. Values are never stored or printed. Key names that look like data (long, with spaces or slashes, or hex strings over 24 characters) are counted as `<dynamic-key>`.

## Install

    pipx install git+https://github.com/Sanexxxx777/transcript-drift

Python 3.9 or newer. No other packages. No network access.

## Use

Save a baseline once:

    transcript-drift baseline save --since 30 --out ~/.transcript-drift.json

Later, compare:

    transcript-drift diff --since 30 --baseline ~/.transcript-drift.json

Exit code 1 means drift. Exit code 0 means none. `--warn-only` always exits 0. `--json` prints the same result for scripts.

Example, using a small made-up set of transcripts:

    baseline: 1 files, 91 lines, 91 entries
    now:      1 files, 98 lines, 98 entries

    NEW types
    type               count  first seen in
    data-flow-records  12     2.1.0

    VANISHED types
    type             baseline count  last seen in
    queue-operation  5               2.0.1

    VANISHED keys
    type       key        baseline share  last seen in
    assistant  requestId  100%            2.0.1

    NEW content parts
    part      count  first seen in
    thinking  40     2.1.0

### Commands

| Command | What it does |
|---|---|
| `scan` | Prints the profile: types, counts, versions, key counts, content parts. |
| `baseline save` | Writes the profile to a file. Default `.transcript-drift.json`. |
| `diff` | Compares now with the baseline. |
| `check --expect FILE` | Checks what your own parser relies on. |

All commands take `--root DIR` (default `~/.claude/projects`), and either `--since DAYS` or `--last N` (files, newest first). Subagent files in nested folders count as files.

### What diff reports

- New entry types, and types that were in the baseline and are now absent.
- New keys per type.
- Vanished keys per type. A key counts as vanished when it was on at least half of a type's entries in the baseline and is on none now.
- New `message.content[].type` values.
- For each change, the Claude Code version where it first appears (or last appeared, for vanished things).

A version is taken from the entry. If the entry has none, the nearest earlier entry in the same file is used. If there is none, it is `unknown`.

### check

If you wrote a parser, list what it relies on:

    {"types": {"assistant": ["message", "uuid"], "user": ["message"]},
     "content": ["text", "tool_use"]}

Then run:

    transcript-drift check --expect expect.json --last 60

It lists expected types, keys and content parts that no recent entry has. It also lists observed types your parser does not mention, and gives coverage as a share of types and a share of entries. Exit code 1 when something expected is missing. Uncovered types are reported but do not change the exit code.

Output for the same made-up set:

    missing keys in assistant: requestId

    coverage: 75.0% of observed types, 87.8% of entries

    observed types your tool does not list
    type               count
    data-flow-records  12

    observed content parts your tool does not list: <string>, thinking

`<string>` is a message whose content is a plain string, not a list.

## Run it on a schedule

Weekly cron. Cron mails any output to you:

    0 9 * * 1  transcript-drift diff --since 30 --baseline $HOME/.transcript-drift.json

SessionStart hook in `~/.claude/settings.json`. The output goes to a log file, because a SessionStart hook's output is added to the session context:

    {"hooks": {"SessionStart": [{"hooks": [{"type": "command",
      "command": "transcript-drift diff --since 30 --warn-only --baseline ~/.transcript-drift.json >> ~/.transcript-drift.log 2>&1"}]}]}}

After you update your parser for a change, save a new baseline.

## Limits

- Drift means change against your own baseline. It does not mean change against a specification, because there is none.
- Detection of data-like key names is a heuristic. A short key that holds data will not be caught.
- Use the same window for the baseline and for the diff. A baseline over 30 days compared with a 2-day window reports rare types as vanished.
- Only top-level keys and content part types are profiled. Changes deeper inside a message are not seen.
- Type names are stored as written, unless they look like data. Do not run this on files where the `type` field may hold secrets.
- 60 transcript files (about 550 MB) took 2 seconds on a laptop. The tool streams each file line by line.

## Tests

    pip install pytest
    python -m pytest -q

## Credit

The idea comes from two projects that classify transcript entries with a fixed list of known types:

- `claude_code_capture.py` in [lcm-x](https://github.com/electricsheephq/lcm-x) by electricsheephq (MIT).
- `session-reels` in [ibelick/skills](https://github.com/ibelick/skills) (MIT).

Both hardcode the schema and do not notice when it changes. This tool is written from scratch. No code was copied.

## Author and licence

Aleksandr Shulgin ([@Aleksandr_NFA](https://t.me/Aleksandr_NFA), [github.com/Sanexxxx777](https://github.com/Sanexxxx777)).

MIT licence, © 2026 Aleksandr Shulgin. See `LICENSE`.
