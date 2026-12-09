"""Small simulated incidents for report tests. Each is saved under ``root`` (by default the
working directory), so inside a temporary working directory the folder name in a report is the
same relative path on every machine."""

from collections.abc import Callable
from pathlib import Path

from tracehound import load
from tracehound.ingest import Incident
from tracehound.sim import Fault, Realism, System

SHOP = System.example("shop")
MESSY = Realism(clock_skew_ms=10, parallel_calls=True, untraced=("payments-db",), queueing=True)


def latency(root: Path = Path()) -> Incident:
    """payments-db slows down: a clean cascade through its four callers."""
    run = SHOP.run(
        duration="6m", rps=50, seed=21, faults=[Fault("latency", "payments-db", at=150.3)]
    )
    return load(run.save(root / Path("incidents/latency")))


def two_episodes(root: Path = Path()) -> Incident:
    """A 6 s error burst in auth, then a lasting +30% regression in cart."""
    faults = [Fault("error", "auth", at=60.0, duration=6.0, strength=0.15),
              Fault("regression", "cart", at=170.4)]  # fmt: skip
    return load(
        SHOP.run(duration="6m", rps=50, seed=12, faults=faults).save(root / Path("incidents/two"))
    )


def messy(root: Path = Path()) -> Incident:
    """The latency fault again, in messy telemetry with the cause itself untraced."""
    fault = Fault("latency", "payments-db", at=150.3)
    run = SHOP.run(duration="6m", rps=50, seed=21, faults=[fault], realism=MESSY)
    return load(run.save(root / Path("incidents/messy")))


def chance(root: Path = Path()) -> Incident:
    """A healthy run whose only anomaly is an 11 s error-rate burst at catalog."""
    return load(SHOP.run(duration="10m", rps=50, seed=4).save(root / Path("incidents/healthy")))


def quiet(root: Path = Path()) -> Incident:
    """A short healthy run with no anomaly at all."""
    return load(SHOP.run(duration="2m", rps=20, seed=3).save(root / Path("incidents/quiet")))


CASES: dict[str, Callable[[], Incident]] = {
    "latency": latency,
    "two_episodes": two_episodes,
    "messy": messy,
    "chance": chance,
    "quiet": quiet,
}
