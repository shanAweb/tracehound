"""The report, byte for byte, against golden files (and across processes, in their own test).

To accept an intended change, regenerate the files and review the diff:
``TRACEHOUND_UPDATE_GOLDEN=1 pytest tests/report/test_report_golden.py``.
"""

import os
from pathlib import Path

import pytest

from tests.report.cases import CASES
from tracehound import explain

GOLDEN = Path(__file__).parent / "golden"
UPDATE = os.environ.get("TRACEHOUND_UPDATE_GOLDEN") == "1"


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_report_matches_its_golden_files(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    report = explain(CASES[name]())
    for suffix, text in ((".txt", report.to_text()), (".json", report.to_json())):
        golden = GOLDEN / f"{name}{suffix}"
        if UPDATE:
            golden.write_text(text, encoding="utf-8", newline="\n")
            continue
        expected = golden.read_text(encoding="utf-8")
        assert text == expected, f"{golden.name} changed (see this file's docstring to update)"
