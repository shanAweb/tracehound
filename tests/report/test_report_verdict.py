"""The verdict (incident, weak, none) and the roles it decides, on hand-made anomalies."""

import json
from dataclasses import replace

import pytest

from tests.report.cases import quiet
from tracehound.correlate import Episode
from tracehound.detect import Anomaly, Detection, detect
from tracehound.ingest import Incident
from tracehound.localize import localize
from tracehound.report import CHANCE_EVIDENCE, CHANCE_SECONDS, Report, build_report, could_be_chance

S = 1_000_000_000


def anomaly(service: str, onset_s: float, end_s: float, evidence: float,
            signal: str = "error_rate", direction: str = "up", at: int = 0) -> Anomaly:  # fmt: skip
    return Anomaly(service, signal, direction, at + round(onset_s * S), at + round(end_s * S), S,  # type: ignore[arg-type]
                   0.0, 0.1, 5.0, evidence)  # fmt: skip


def episode(*found: Anomaly) -> Episode:
    return Episode(min(a.onset_ns for a in found), max(a.end_ns for a in found), found)


def test_an_episode_could_be_chance_only_if_brief_and_borderline() -> None:
    assert (CHANCE_EVIDENCE, CHANCE_SECONDS) == (8.5, 30.0)
    assert could_be_chance(episode(anomaly("auth", 0, 29.9, 8.49)))
    assert not could_be_chance(episode(anomaly("auth", 0, 30, 7.2)))  # lasted 30 s
    assert not could_be_chance(episode(anomaly("auth", 0, 4, 8.5)))  # clear of the margin
    burst, drop = (
        anomaly("auth", 0, 4, 7.5),
        anomaly("cart", 0, 300, 30.0, "throughput_rps", "down"),
    )
    assert could_be_chance(episode(burst, drop))  # a traffic drop is not evidence of a fault
    assert not could_be_chance(episode(drop))  # nothing to blame is not chance either


@pytest.fixture(scope="module")
def calm(tmp_path_factory: pytest.TempPathFactory) -> tuple[Incident, Detection]:
    incident = quiet(tmp_path_factory.mktemp("quiet"))
    return incident, detect(incident)


def report_with(calm: tuple[Incident, Detection], *found: Anomaly) -> Report:
    incident, detection = calm
    start = incident.meta.start_ns
    moved = tuple(replace(a, onset_ns=a.onset_ns + start, end_ns=a.end_ns + start) for a in found)
    detection = replace(detection, anomalies=moved)
    return build_report(incident, detection, localize(incident, detection))


def test_no_anomaly_or_only_traffic_drops_is_no_incident(calm: tuple[Incident, Detection]) -> None:
    assert report_with(calm).verdict.status == "none"
    drop = report_with(calm, anomaly("cart", 10, 60, 20.0, "throughput_rps", "down"))
    assert drop.verdict.status == "none" and drop.verdict.summary.startswith("only traffic drops")
    assert drop.causes == ()


def test_only_chance_like_episodes_make_weak_evidence_and_no_root_cause(
    calm: tuple[Incident, Detection],
) -> None:
    report = report_with(calm, anomaly("auth", 10, 14, 7.6), anomaly("cart", 50, 60, 8.0))
    assert report.verdict.status == "weak" and len(report.verdict.reasons) == 3
    assert [c.role for c in report.causes] == ["suspect", "suspect"]


def test_the_root_cause_comes_from_an_episode_that_cannot_be_chance(
    calm: tuple[Incident, Detection],
) -> None:
    # A chance-like burst whose strength (8.4 x sqrt(29.9) = 45.9) outranks a real but faint
    # change (7.1 x sqrt(31) = 39.5): the real one is still the root cause.
    report = report_with(calm, anomaly("auth", 10, 39.9, 8.4), anomaly("cart", 60, 91, 7.1))
    assert [(c.service, c.role) for c in report.causes] == [("auth", "suspect"),
                                                           ("cart", "root cause")]  # fmt: skip
    assert report.verdict.status == "incident" and report.verdict.summary.startswith("cart ")
    episodes = json.loads(report.to_json())["episodes"]
    assert [e["could_be_chance"] for e in episodes] == [True, False]
    assert "episode 1 is brief and borderline: it could be chance" in report.verdict.reasons


def test_a_service_is_a_likely_victim_only_within_the_same_episode(
    calm: tuple[Incident, Detection],
) -> None:
    # auth fails and frontend (its caller) with it; later frontend misbehaves on its own.
    report = report_with(calm, anomaly("auth", 10, 70, 30.0), anomaly("frontend", 11, 70, 20.0),
                         anomaly("frontend", 200, 260, 12.0))  # fmt: skip
    roles = [(c.service, c.hypothesis.episode, c.role) for c in report.causes]
    assert roles == [("auth", 0, "root cause"), ("frontend", 1, "suspect"),
                     ("frontend", 0, "likely victim")]  # fmt: skip
