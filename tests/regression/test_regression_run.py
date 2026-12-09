"""``guard`` on simulated load tests: fail the slower version, pass the same one, name the cause."""

import json
from pathlib import Path

import pytest

import tracehound
from tracehound import load
from tracehound.regression import GuardResult, guard, summarize
from tracehound.sim import Fault, Realism, System

SHOP = System.example("shop")


def save(folder: Path, seed: int, *faults: Fault) -> Path:
    return SHOP.run(duration="3m", rps=30, seed=seed, faults=list(faults)).save(folder)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("runs")
    for seed in (1, 2, 3):
        save(root / "main" / f"run{seed}", seed)
    save(root / "same", 4)
    save(root / "slower", 5, Fault("regression", "payments-db"))
    save(root / "glitch", 6, Fault("error", "catalog", at=60.0, duration=6.0, strength=0.2))
    return root


@pytest.fixture(scope="module")
def slower(runs: Path) -> GuardResult:
    return guard(runs / "slower", runs / "main")


def test_a_slower_service_fails_the_run_and_is_named_before_its_callers(
    slower: GuardResult,
) -> None:
    assert not slower.ok and slower.suspects[0].service == "payments-db"
    assert slower.suspects[0].share > 0.5
    first = slower.regressions[0]
    assert (first.service, first.regressed, first.change > 0.25) == ("payments-db", True, True)
    assert {s.service for s in slower.suspects[1:]} <= {"cart", "payments", "checkout", "frontend"}


def test_the_same_version_passes(runs: Path) -> None:
    result = guard(runs / "same", runs / "main")
    assert result.ok and result.regressions == () and len(result.checks) == 56


def test_a_six_second_glitch_does_not_fail_a_three_minute_run(runs: Path) -> None:
    assert guard(runs / "glitch", runs / "main").ok  # every summary is a median
    burst = summarize(load(runs / "glitch")).values[("catalog", "error_rate")]
    assert burst < 0.005  # a 20% burst for 6 s; the median minute is untouched


def test_the_baseline_is_a_folder_of_runs_or_a_list_and_needs_three(runs: Path) -> None:
    listed = guard(runs / "slower", sorted((runs / "main").iterdir()))
    assert listed.to_json() == guard(runs / "slower", runs / "main").to_json()
    for too_few in (runs / "main" / "run1", [runs / "main" / "run1", runs / "main" / "run2"]):
        with pytest.raises(ValueError, match="at least 3 baseline runs"):
            guard(runs / "same", too_few)
    with pytest.raises(FileNotFoundError):
        guard(runs / "same", runs / "nowhere")


def test_text_and_json_say_the_same_thing(slower: GuardResult, tmp_path: Path) -> None:
    text = slower.to_text()
    assert text.startswith("GUARD     FAILED: ") and "MOST LIKELY CAUSE  payments-db" in text
    assert text.isascii() and str(slower) == text
    data = json.loads(slower.to_json(tmp_path / "guard.json"))
    assert (data["format"], data["version"], data["ok"]) == ("tracehound.guard", 1, False)
    assert data["suspects"][0]["service"] == "payments-db" and len(data["checks"]) == 56
    assert (tmp_path / "guard.json").read_text() == slower.to_json()


def test_the_top_level_guard_is_the_same(runs: Path) -> None:
    result = tracehound.guard(runs / "slower", runs / "main")
    assert result.to_json() == guard(runs / "slower", runs / "main").to_json()


def test_a_brief_latency_spike_moves_no_median(tmp_path: Path) -> None:
    spike = Fault("latency", "catalog", at=60.0, duration=6.0, strength=300.0)
    with_spike = summarize(load(save(tmp_path / "spike", 7, spike))).values
    without = summarize(load(save(tmp_path / "calm", 7))).values
    for signal in ("latency_p50_ms", "self_time_ms"):
        key = ("catalog", signal)
        assert with_spike[key] == pytest.approx(without[key], rel=0.02)  # a mean moves by ~40%


def test_an_untraced_cause_is_still_named_first(tmp_path: Path) -> None:
    hidden = Realism(untraced=("payments-db",))

    def untraced_run(name: str, seed: int, *faults: Fault) -> Path:
        run = SHOP.run(duration="3m", rps=30, seed=seed, faults=list(faults), realism=hidden)
        return run.save(tmp_path / name)

    for seed in (1, 2, 3):
        untraced_run(f"main/{seed}", seed)
    slower = untraced_run("slower", 5, Fault("regression", "payments-db"))
    result = guard(slower, tmp_path / "main")
    assert result.suspects[0].service == "payments-db"  # its callers explain nothing on their own


def test_the_json_has_sorted_keys(slower: GuardResult) -> None:
    text = slower.to_json()
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=2) + "\n"
