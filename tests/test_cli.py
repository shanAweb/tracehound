"""The ``tracehound`` command: ``explain`` an incident folder, and the one-command ``demo``."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from tests.report.cases import two_episodes
from tracehound import cli, explain
from tracehound.cli import main
from tracehound.ingest import Incident
from tracehound.report import Report
from tracehound.sim import Fault, System


def test_explain_prints_the_top_causes_and_writes_the_full_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    incident = two_episodes()
    assert main(["explain", "incidents/two", "--top", "2", "--json", "out.json"]) == 0
    printed = capsys.readouterr().out
    report = explain(incident)
    assert printed == report.top(2) + "\nfull report: out.json\n"
    assert json.loads(Path("out.json").read_text())["causes"][0]["service"] == "cart"


def test_the_demo_plants_a_cause_and_finds_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["demo"]) == 0
    printed = capsys.readouterr().out
    assert "INCIDENT  tracehound-demo" in printed and "#1 payments-db" in printed
    assert printed.rstrip().endswith(
        "Planted cause: latency in payments-db. Tracehound: ranked #1."
    )


def test_the_demo_can_keep_its_folder_and_rejects_unknown_services(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["demo", "--service", "nope"]) == 2
    assert "unknown service 'nope'" in capsys.readouterr().err
    kept = tmp_path / "demo"
    assert main(["demo", "--kind", "error", "--service", "catalog", "--save", str(kept)]) == 0
    assert (kept / "meta.json").is_file() and "#1 catalog" in capsys.readouterr().out


def test_python_dash_m_runs_the_same_command() -> None:
    done = subprocess.run([sys.executable, "-m", "tracehound", "--version"],
                          capture_output=True, text=True, check=True)  # fmt: skip
    assert done.stdout.startswith("tracehound ")


def test_the_demo_fails_when_the_planted_cause_is_not_ranked_first(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def blind(incident: Incident) -> Report:
        return replace(explain(incident), causes=())

    monkeypatch.setattr(cli, "explain", blind)
    assert main(["demo"]) == 1
    assert capsys.readouterr().out.rstrip().endswith("Tracehound: not found.")


def test_guard_exits_1_on_a_regression_0_without_and_2_without_enough_baseline_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shop = System.example("shop")
    for seed in (1, 2, 3):
        shop.run(duration="2m", rps=30, seed=seed).save(tmp_path / "main" / str(seed))
    shop.run(duration="2m", rps=30, seed=4).save(tmp_path / "same")
    bad = [Fault("regression", "payments-db")]
    shop.run(duration="2m", rps=30, seed=5, faults=bad).save(tmp_path / "slower")
    main_runs = [str(p) for p in sorted((tmp_path / "main").iterdir())]
    assert main(["guard", str(tmp_path / "same"), str(tmp_path / "main")]) == 0
    assert capsys.readouterr().out.startswith("GUARD     PASSED")
    out = tmp_path / "guard.json"
    assert main(["guard", str(tmp_path / "slower"), *main_runs, "--json", str(out)]) == 1
    assert "MOST LIKELY CAUSE  payments-db" in capsys.readouterr().out
    assert json.loads(out.read_text())["ok"] is False
    assert main(["guard", str(tmp_path / "same"), main_runs[0]]) == 2
    assert "at least 3 baseline runs" in capsys.readouterr().err
