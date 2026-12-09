"""What a report says about each cause, in text and in JSON."""

import json
from pathlib import Path

import pytest

from tests.report.cases import latency, messy
from tracehound import explain
from tracehound.report import FORMAT, VERSION, Report


@pytest.fixture(scope="module")
def cascade(tmp_path_factory: pytest.TempPathFactory) -> Report:
    return explain(latency(tmp_path_factory.mktemp("latency")))


def test_the_root_cause_explains_its_callers_and_they_are_its_likely_victims(
    cascade: Report,
) -> None:
    first, *rest = cascade.causes
    assert (first.service, first.role, first.victim_of) == ("payments-db", "root cause", ())
    assert first.earliest and first.others == 4 and first.traced
    assert {c.service for c in rest} == set(first.hypothesis.victims)
    assert all(c.role == "likely victim" and "payments-db" in c.victim_of for c in rest)
    assert [c.rank for c in cascade.causes] == list(range(1, len(cascade.causes) + 1))


def test_a_cause_shows_its_strongest_signal_first(cascade: Report) -> None:
    evidence = [a.evidence for a in cascade.causes[0].anomalies]
    assert evidence == sorted(evidence, reverse=True)


def test_text_shows_the_first_causes_and_counts_the_rest(cascade: Report) -> None:
    short, full = cascade.top(1), cascade.to_text()
    assert str(cascade) == full and full.startswith(short.split("#1 ")[0])
    assert "#1 payments-db" in short and "#2 " not in short
    assert short.rstrip().endswith("(+4 more causes not shown; the JSON report lists every one)")
    assert "<- ROOT CAUSE" in short and "explains 4 of 4 other anomalous services" in short
    assert full.count("likely victim of payments-db") == 4 and full.isascii()


def test_json_holds_every_cause_with_its_evidence(cascade: Report) -> None:
    data = json.loads(cascade.to_json())
    assert (data["format"], data["version"]) == (FORMAT, VERSION) == ("tracehound.report", 1)
    assert set(data) == {"format", "version", "incident", "verdict", "episodes", "causes",
                         "graph", "detection"}  # fmt: skip
    assert data["verdict"]["status"] == "incident" and len(data["causes"]) == 5
    first = data["causes"][0]
    assert first["service"] == "payments-db" and first["victims"] == sorted(first["victims"])
    assert first["onset"]["time"].endswith("Z") and 0 < first["onset"]["s"] < 360
    signals = {a["signal"] for a in first["anomalies"]}
    assert "latency_p95_ms" in signals and data["detection"]["signals_checked"] == 56
    assert data["incident"]["path"].endswith("incidents/latency")


def test_an_untraced_cause_says_what_cannot_be_known(tmp_path: Path) -> None:
    report = explain(messy(tmp_path))
    first = report.causes[0]
    assert (first.service, first.role, first.traced) == ("payments-db", "root cause", False)
    text = report.top(1)
    assert "UNTRACED  payments-db" in text and "its victims are unknown" in text
    assert "failed requests began here" not in text.split("#1 ")[1]
