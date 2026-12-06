"""``correlate``: anomalies whose periods overlap form one episode."""

import itertools

from tracehound.correlate import Episode, correlate
from tracehound.detect import Anomaly

S = 1_000_000_000


def anomaly(service: str, onset_s: float, end_s: float, signal: str = "error_rate") -> Anomaly:
    return Anomaly(service, signal, "up", int(onset_s * S), int(end_s * S), S, 0.0, 1.0, 5.0, 9.0)


def shape(episodes: tuple[Episode, ...]) -> list[tuple[float, float, tuple[str, ...]]]:
    return [(e.start_ns / S, e.end_ns / S, e.services) for e in episodes]


def test_a_cascade_stays_together_and_an_unrelated_burst_does_not() -> None:
    found = correlate(
        [
            anomaly("catalog-db", 10, 15),  # an early burst, over before the fault
            anomaly("payments-db", 100, 600, "self_time_ms"),  # the cause, slow to build up
            anomaly("cart", 190, 600),  # victims show up minutes later
            anomaly("frontend", 300, 600),
            anomaly("auth", 600, 610),  # touches the end: still linked
            anomaly("catalog", 700, 705),
        ]
    )
    assert shape(found) == [
        (10, 15, ("catalog-db",)),
        (100, 610, ("auth", "cart", "frontend", "payments-db")),
        (700, 705, ("catalog",)),
    ]


def test_a_chain_of_overlaps_links_anomalies_that_do_not_overlap_each_other() -> None:
    (episode,) = correlate([anomaly("a", 0, 10), anomaly("b", 8, 20), anomaly("c", 18, 30)])
    assert episode.services == ("a", "b", "c") and (episode.start_ns, episode.end_ns) == (0, 30 * S)


def test_a_long_anomaly_holds_later_short_ones_even_after_a_gap() -> None:
    found = correlate([anomaly("a", 0, 100), anomaly("b", 1, 2), anomaly("c", 50, 51)])
    assert shape(found) == [(0, 100, ("a", "b", "c"))]


def test_the_result_does_not_depend_on_input_order() -> None:
    anomalies = [anomaly("a", 0, 10), anomaly("b", 5, 20), anomaly("c", 30, 40)]
    anomalies.append(anomaly("d", 35, 36))
    results = {correlate(list(p)) for p in itertools.permutations(anomalies)}
    assert len(results) == 1


def test_episodes_keep_the_detection_order_and_know_their_window() -> None:
    (episode,) = correlate([anomaly("b", 5, 9), anomaly("a", 5, 9), anomaly("c", 0, 6)])
    assert [a.service for a in episode.anomalies] == ["c", "a", "b"]
    assert episode.contains(0) and episode.contains(9 * S - 1) and not episode.contains(9 * S)


def test_no_anomalies_means_no_episodes() -> None:
    assert correlate([]) == ()
