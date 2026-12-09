"""How times, signals and values are written in a report: fixed rules, so output is byte-stable.

Times are UTC. JSON carries ISO 8601 with milliseconds; text shows the time of day. Values are
rounded before they are written, never formatted from raw floats (D-005).
"""

from datetime import UTC, datetime

from tracehound import _format as fmt
from tracehound.detect.signals import SELF_TIME

# signal -> (label, unit, multiplier for display). Rates are shown as percentages.
SIGNALS: dict[str, tuple[str, str, float]] = {
    fmt.ERROR_RATE: ("error rate", "%", 100.0),
    fmt.LATENCY_P50: ("latency p50", "ms", 1.0),
    fmt.LATENCY_P95: ("latency p95", "ms", 1.0),
    fmt.LATENCY_P99: ("latency p99", "ms", 1.0),
    SELF_TIME: ("self time", "ms", 1.0),
    fmt.UTILIZATION: ("utilization", "%", 100.0),
    fmt.THROUGHPUT: ("throughput", "rps", 1.0),
}

# Among anomalies of equal evidence, the one a reader grasps fastest is shown first.
DISPLAY_ORDER = (
    fmt.ERROR_RATE,
    fmt.LATENCY_P95,
    fmt.LATENCY_P50,
    fmt.LATENCY_P99,
    SELF_TIME,
    fmt.UTILIZATION,
    fmt.THROUGHPUT,
)


def iso(t_ns: int) -> str:
    """ISO 8601 UTC with milliseconds, computed with integers only.

    >>> iso(1_767_225_839_200_000_000)
    '2026-01-01T00:03:59.200Z'
    """
    seconds, rest = divmod(t_ns, fmt.NS_PER_S)
    stamp = datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{stamp}.{rest // fmt.NS_PER_MS:03d}Z"


def clock(t_ns: int) -> str:
    """Time of day, UTC, to the second (rounded down).

    >>> clock(1_767_225_839_999_000_000)
    '00:03:59'
    """
    return datetime.fromtimestamp(t_ns // fmt.NS_PER_S, UTC).strftime("%H:%M:%S")


def day(t_ns: int) -> str:
    """The UTC date.

    >>> day(1_767_225_839_200_000_000)
    '2026-01-01'
    """
    return datetime.fromtimestamp(t_ns // fmt.NS_PER_S, UTC).strftime("%Y-%m-%d")


def seconds(span_ns: int) -> float:
    """A duration or offset in seconds, rounded to milliseconds.

    >>> seconds(239_200_400_000)
    239.2
    """
    return round(span_ns / fmt.NS_PER_S, 3)


def lasting(span_ns: int) -> str:
    """A duration for reading: whole seconds from 10 s up, tenths below.

    >>> lasting(360_815_000_000), lasting(4_250_000_000)
    ('361 s', '4.2 s')
    """
    value = span_ns / fmt.NS_PER_S
    return f"{value:.0f} s" if value >= 10 else f"{fmt.format_value(value, 1)} s"


def number(value: float, decimals: int = 4) -> float:
    """A float rounded for JSON; ``-0.0`` becomes ``0.0``.

    >>> number(0.80749999), number(-0.00001)
    (0.8075, 0.0)
    """
    return round(value, decimals) + 0.0


def count(n: int, noun: str) -> str:
    """``n`` and the noun, plural unless ``n`` is 1.

    >>> count(1, "anomalous service"), count(4, "failed request")
    ('1 anomalous service', '4 failed requests')
    """
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def signal_label(signal: str) -> str:
    return SIGNALS.get(signal, (signal, "", 1.0))[0]


def show(signal: str, value: float) -> str:
    """A value in the signal's display unit: whole from 10 up, 1 decimal from 1, else 2.

    >>> show("latency_p95_ms", 1250.3), show("error_rate", 0.003), show("utilization", 0.255)
    ('1250 ms', '0.3%', '26%')
    """
    _, unit, scale = SIGNALS.get(signal, (signal, "", 1.0))
    shown = value * scale
    decimals = 0 if abs(shown) >= 10 else 1 if abs(shown) >= 1 else 2
    text = fmt.format_value(shown, decimals) if decimals else f"{shown:.0f}"
    text = "0" if text == "-0" else text
    return f"{text}%" if unit == "%" else f"{text} {unit}".rstrip()


def change(signal: str, baseline: float, observed: float) -> str:
    """``label from -> to``, both in the signal's display unit.

    >>> change("latency_p95_ms", 57.2, 1250.3)
    'latency p95 57 -> 1250 ms'
    """
    _, unit, _ = SIGNALS.get(signal, (signal, "", 1.0))
    before, after = show(signal, baseline), show(signal, observed)
    if unit and unit != "%":
        before = before.removesuffix(f" {unit}")
    return f"{signal_label(signal)} {before} -> {after}"
