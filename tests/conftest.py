import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def write_jsonl(path, entries):
    """Write entries (dicts, or raw strings for bad lines) as a jsonl file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        for e in entries:
            fh.write((e if isinstance(e, str) else json.dumps(e)) + "\n")
    return path


@pytest.fixture
def root(tmp_path):
    return tmp_path / "projects"


@pytest.fixture
def mk():
    return write_jsonl
