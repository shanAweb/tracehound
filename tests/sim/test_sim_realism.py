"""Realism knobs: clock skew, parallel calls, untraced services, queueing. Off means unchanged."""

import random

import pytest

from tracehound.sim import Call, Realism, Service, SimRun, System, Topology
from tracehound.sim.pools import WorkerPools
from tracehound.sim.realism import clock_offsets, recorded
from tracehound.sim.request import RequestSimulator, SpanRecord, ms_to_ns

SHOP = System.example("shop")


def fan_out(*, b_ms: float = 20, c_ms: float = 5, b_error: float = 0.0, b_timeout: float = 1000,
            c_error: float = 0.0, capacity: float = 10.0) -> Topology:  # fmt: skip
    """``a -> b`` then ``a -> c``, zero jitter, so every time is exact."""
    services = [
        Service("a", "A", base_ms=10, jitter=0.0, error_rate=0.0, capacity=capacity),
        Service("b", "B", base_ms=b_ms, jitter=0.0, error_rate=b_error),
        Service("c", "C", base_ms=c_ms, jitter=0.0, error_rate=c_error),
    ]
    calls = [Call("a", "b", timeout_ms=b_timeout), Call("a", "c")]
    return Topology("fan", services, calls, entry="a")


def spans_at(topology: Topology, *arrivals_ms: float, **knobs: object) -> list[SpanRecord]:
    sim = RequestSimulator(topology, random.Random(0), **knobs)  # type: ignore[arg-type]
    out: list[SpanRecord] = []
    for t in arrivals_ms:
        out += sim.simulate(ms_to_ns(t), sampled=True)
    return out


def ms(span: SpanRecord) -> tuple[float, float]:
    return span.start_ns / 1e6, span.end_ns / 1e6


def one_request(**knobs: object) -> dict[str, tuple[float, float, bool]]:
    """``service -> (start ms, end ms, failed)`` for one request at time 0."""
    topology = knobs.pop("topology", fan_out())
    return {s.service: (*ms(s), s.error) for s in spans_at(topology, 0, **knobs)}  # type: ignore[arg-type]


def test_all_knobs_off_changes_nothing() -> None:
    plain = SHOP.run(duration="30s", rps=20, seed=4)
    off = SHOP.run(duration="30s", rps=20, seed=4, realism=Realism())
    assert (plain.spans, plain.metric_rows, plain.ground_truth) == (
        off.spans, off.metric_rows, off.ground_truth,
    )  # fmt: skip
    assert "realism" not in off.ground_truth


def test_settings_are_checked_and_normalized() -> None:
    assert Realism(untraced=["cart", "auth", "cart"]).untraced == ("auth", "cart")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Realism(untraced="cart")  # type: ignore[arg-type]
    for skew, limit in ((-1.0, 9.0), (float("inf"), 9.0), (0.0, 0.0), (0.0, float("nan"))):
        with pytest.raises(ValueError):
            Realism(clock_skew_ms=skew, queue_limit_ms=limit)
    with pytest.raises(ValueError, match="not in the topology"):
        SHOP.run(duration="5s", realism=Realism(untraced=("nope",)))


def test_clock_skew_shifts_each_services_spans_by_its_own_offset() -> None:
    plain = SHOP.run(duration="30s", rps=20, seed=4)
    skewed = SHOP.run(duration="30s", rps=20, seed=4, realism=Realism(clock_skew_ms=20))
    offsets = skewed.ground_truth["realism"]["clock_offset_ns"]  # type: ignore[call-overload,index]
    assert offsets == clock_offsets(SHOP.topology.services, 4, 20)
    assert len(set(offsets.values())) == len(offsets)  # every service has its own clock
    before = {s.span_id: s for s in plain.spans}
    both = [s for s in skewed.spans if s.span_id in before]
    assert len(both) > 0.99 * len(plain.spans)  # only spans at the window's edges differ
    for span in both:
        was = before[span.span_id]
        shift = offsets[span.service]
        assert (span.start_ns - was.start_ns, span.end_ns - was.end_ns) == (shift, shift)
    assert skewed.metric_rows == plain.metric_rows  # metrics use the collector's clock
    assert clock_offsets(["b", "a"], 4, 0) == {"a": 0, "b": 0}


def test_recorded_spans_are_cut_by_their_recorded_start() -> None:
    def span(service: str, start: int) -> SpanRecord:
        return SpanRecord("t", service + str(start), None, service, start, start + 5, False)

    spans = [span("early", 1), span("late", 98), span("fine", 50), span("gone", 50)]
    offsets = {"early": -2, "late": 3, "fine": 7, "gone": 0}
    kept = recorded(spans, ["gone"], offsets, start_ns=0, end_ns=100)
    assert [(s.service, s.start_ns, s.end_ns) for s in kept] == [("fine", 57, 62)]


def test_untraced_services_leave_orphans_but_keep_their_metrics() -> None:
    run = SHOP.run(duration="30s", rps=20, seed=4, realism=Realism(untraced=("checkout",)))
    assert "checkout" not in {s.service for s in run.spans}
    ids = {s.span_id for s in run.spans}
    orphans = {s.service for s in run.spans if s.parent_span_id and s.parent_span_id not in ids}
    assert orphans == {"cart", "payments"}  # checkout's callees name a span that is not there
    assert "checkout" in {r.service for r in run.metric_rows}


def test_parallel_calls_overlap_and_the_caller_waits_for_the_slowest() -> None:
    sequential = one_request()
    assert sequential == {"a": (0, 35, False), "b": (5, 25, False), "c": (25, 30, False)}
    parallel = one_request(parallel=True)
    assert parallel == {"a": (0, 30, False), "b": (5, 25, False), "c": (5, 10, False)}


def test_parallel_calls_fail_fast_while_the_others_run_on() -> None:
    timed_out = one_request(topology=fan_out(b_ms=50, b_timeout=30), parallel=True)
    # a gave up on b after 30 ms, then spent its last 5 ms; b ran on, and c was still made.
    assert timed_out == {"a": (0, 40, True), "b": (5, 55, False), "c": (5, 10, False)}
    failed = one_request(topology=fan_out(b_ms=2, c_ms=40, b_error=1.0), parallel=True)
    # b failed at 7 ms, so a failed at once without waiting for c.
    assert failed == {"a": (0, 12, True), "b": (5, 7, True), "c": (5, 45, False)}
    both = one_request(topology=fan_out(b_ms=50, b_timeout=30, c_error=1.0), parallel=True)
    # c failed at 10 ms, before a gave up on b at 35 ms: the first failure is the one that counts.
    assert both == {"a": (0, 15, True), "b": (5, 55, False), "c": (5, 10, True)}


def test_a_busy_service_queues_requests_inside_their_spans() -> None:
    pools = WorkerPools(fan_out(capacity=1), limit_ns=ms_to_ns(1000))
    spans = spans_at(fan_out(capacity=1), 0, 1, pools=pools)
    first, second = (s for s in spans if s.service == "a")
    assert ms(first) == (0, 35)
    # The second request arrived at 1 ms and waited for the only worker, held for a's whole
    # span, including the time a spent waiting for b and c.
    assert ms(second) == (1, 35 + 35)
    b2 = [s for s in spans if s.service == "b"][1]
    assert ms(b2)[0] == 35 + 5


def test_a_request_that_would_wait_too_long_is_rejected() -> None:
    pools = WorkerPools(fan_out(capacity=1), limit_ns=ms_to_ns(10))
    spans = spans_at(fan_out(capacity=1), 0, 1, pools=pools)
    rejected = spans[-1]
    assert rejected.service == "a" and rejected.error and ms(rejected) == (1, 11)
    assert [s.service for s in spans].count("b") == 1  # the rejected request made no calls


def test_worker_count_is_the_whole_capacity_and_at_least_one() -> None:
    def pools(capacity: float) -> WorkerPools:
        service = Service("x", "X", base_ms=1, capacity=capacity)
        return WorkerPools(Topology("one", [service], [], entry="x"), limit_ns=100)

    two = pools(2.9)
    assert two.acquire("x", 0) == 0 and two.acquire("x", 0) == 0
    one = pools(0.5)
    assert one.acquire("x", 0) == 0
    one.release("x", 0, 500)
    assert one.acquire("x", 10) is None  # its only worker is busy until 500: too long a wait
    assert one.acquire("x", 450) == 500


def test_a_request_never_waits_for_one_that_arrived_after_it() -> None:
    service = Service("x", "X", base_ms=1, capacity=1)
    pools = WorkerPools(Topology("one", [service], [], entry="x"), limit_ns=1000)
    pools.release("x", 100, 150)  # simulated first, but arrived at 100
    assert pools.acquire("x", 40) == 40  # arrived earlier: in reality it was served first
    pools.release("x", 40, 60)
    pools.release("x", 120, 700)  # a request that waited and was in the service from 120
    # Arriving at 130: two requests that came earlier are still there and there is one
    # worker, so this one waits for both to leave.
    assert pools.acquire("x", 130) == 700


def test_queueing_on_a_healthy_shop_adds_little_wait() -> None:
    plain = SHOP.run(duration="60s", rps=50, seed=2)
    queued = SHOP.run(duration="60s", rps=50, seed=2, realism=Realism(queueing=True))
    assert plain.n_requests == queued.n_requests
    errors = sum(s.error for s in queued.spans) - sum(s.error for s in plain.spans)
    assert errors == 0  # healthy load never fills a queue for a whole second

    def p50(run: SimRun) -> float:
        spans = sorted(s.end_ns - s.start_ns for s in run.spans if s.service == "frontend")
        return spans[len(spans) // 2] / 1e6

    assert p50(plain) <= p50(queued) < 1.2 * p50(plain)
