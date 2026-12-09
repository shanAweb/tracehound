"""Same input, same bytes: the report does not depend on the process that made it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.report.cases import two_episodes
from tracehound import explain

PROBE = (
    "import sys, tracehound as th; r = th.explain(sys.argv[1]); "
    "sys.stdout.write(r.to_text() + r.to_json())"
)


def test_three_processes_with_different_hash_seeds_write_the_same_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    incident = two_episodes()  # two episodes and several causes: the most to keep in order
    here = explain(incident)
    outputs = set()
    for seed in ("0", "1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run([sys.executable, "-c", PROBE, "incidents/two"], cwd=tmp_path,
                              env=env, capture_output=True, text=True, check=True)  # fmt: skip
        outputs.add(done.stdout)
    assert outputs == {here.to_text() + here.to_json()}


def test_writing_the_json_file_gives_the_same_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report = explain(two_episodes())
    text = report.to_json("report.json")
    assert Path("report.json").read_bytes() == text.encode("utf-8") and text.endswith("}\n")
