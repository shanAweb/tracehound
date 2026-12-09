"""Convert OpenTelemetry traces and Prometheus metrics into a Tracehound incident folder.

Traces: OTLP JSON, as the OpenTelemetry Collector's file exporter writes it (one export request
per line). Metrics: Prometheus range-query responses (``/api/v1/query_range``), one JSON file per
Tracehound metric, named after it: ``latency_p95_ms.json``, ``error_rate.json``, ...

    python otel_to_incident.py --traces traces.jsonl --metrics prometheus/ \\
        --start 2026-01-01T00:00:00Z --end 2026-01-01T00:30:00Z --step 15 \\
        --out incidents/checkout_outage/

Needs only Python 3.12+ and Tracehound, which checks the folder at the end.
"""

import argparse
import csv
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import tracehound as th

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def to_ns(text: str) -> int:
    """An ISO 8601 time with a time zone, such as 2026-01-01T00:00:00Z, in Unix nanoseconds."""
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError(f"{text!r} has no time zone; add Z for UTC")
    return (when - EPOCH) // timedelta(microseconds=1) * 1000


def number(value: float) -> str:
    """Rounded to 4 decimals, trailing zeros dropped: 3, 41.2, 0.0012."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def service_of(resource: dict[str, Any]) -> str:
    for attribute in resource.get("attributes", []):
        if attribute.get("key") == "service.name":
            return str(attribute["value"].get("stringValue", "unknown_service"))
    return "unknown_service"


def failed(span: dict[str, Any]) -> bool:
    """OTLP status code 2 is ERROR; some exporters write the enum's name instead."""
    return span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")


def read_spans(path: Path, start_ns: int, end_ns: int) -> list[dict[str, Any]]:
    """Every span that starts inside [start_ns, end_ns), in Tracehound's span format."""
    spans = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        for resource_spans in json.loads(line).get("resourceSpans", []):
            service = service_of(resource_spans.get("resource", {}))
            for scope_spans in resource_spans.get("scopeSpans", []):
                for span in scope_spans.get("spans", []):
                    begin = int(span["startTimeUnixNano"])
                    if not start_ns <= begin < end_ns:
                        continue
                    spans.append(
                        {
                            "trace_id": span["traceId"],
                            "span_id": span["spanId"],
                            "parent_span_id": span.get("parentSpanId") or None,
                            "service": service,
                            "name": span.get("name", ""),
                            "start_ns": begin,
                            "end_ns": int(span["endTimeUnixNano"]),
                            "status": "error" if failed(span) else "ok",
                        }
                    )
    return sorted(spans, key=lambda s: (s["start_ns"], s["span_id"]))


def read_metrics(
    folder: Path, step_s: float, label: str, start_ns: int, end_ns: int
) -> list[tuple[int, str, str, float]]:
    """(timestamp_ms, service, metric, value) rows from the range-query files in ``folder``.

    A value at time t describes the step before t, so its row starts at t - step. NaN (no
    requests in the window) and infinite values are left out, as the format requires.
    """
    rows = []
    for path in sorted(folder.glob("*.json")):
        response = json.loads(path.read_text(encoding="utf-8"))
        for series in response["data"]["result"]:
            if label not in series["metric"]:
                raise ValueError(f"{path}: a series has no {label!r} label; sum by ({label})")
            service = series["metric"][label]
            for t, text in series["values"]:
                value = float(text)
                timestamp_ms = round((float(t) - step_s) * 1000)
                if math.isfinite(value) and start_ns <= timestamp_ms * 1_000_000 < end_ns:
                    rows.append((timestamp_ms, service, path.stem, value))
    return sorted(rows, key=lambda r: (r[1], r[2], r[0]))


def convert(
    traces: str | Path,
    metrics: str | Path,
    out: str | Path,
    *,
    start: str,
    end: str,
    step: float,
    label: str = "job",
    sample_rate: float | None = None,
) -> th.Incident:
    """Write the incident folder ``out`` and return it, loaded and checked by Tracehound."""
    start_ns, end_ns, folder = to_ns(start), to_ns(end), Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    meta: dict[str, Any] = {
        "format_version": 1,
        "start_ns": start_ns,
        "end_ns": end_ns,
        "metric_interval_s": step,
        "source": "otel+prometheus",
    }
    if sample_rate is not None:
        meta["trace_sample_rate"] = sample_rate
    (folder / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    with (folder / "metrics.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["timestamp_ms", "service", "metric", "value"])
        for timestamp_ms, service, metric, value in read_metrics(
            Path(metrics), step, label, start_ns, end_ns
        ):
            writer.writerow([timestamp_ms, service, metric, number(value)])
    with (folder / "traces.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for span in read_spans(Path(traces), start_ns, end_ns):
            f.write(json.dumps(span) + "\n")
    return th.load(folder)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--traces", required=True, help="OTLP JSON file, one request per line")
    parser.add_argument("--metrics", required=True, help="folder of range-query JSON files")
    parser.add_argument("--out", required=True, help="the incident folder to write")
    parser.add_argument("--start", required=True, help="e.g. 2026-01-01T00:00:00Z")
    parser.add_argument("--end", required=True, help="e.g. 2026-01-01T00:30:00Z")
    parser.add_argument("--step", type=float, required=True, help="the query step, seconds")
    parser.add_argument("--label", default="job", help="the label naming the service")
    parser.add_argument("--sample-rate", type=float, help="share of requests traced")
    args = parser.parse_args()
    incident = convert(
        args.traces,
        args.metrics,
        args.out,
        start=args.start,
        end=args.end,
        step=args.step,
        label=args.label,
        sample_rate=args.sample_rate,
    )
    print(incident)


if __name__ == "__main__":
    main()
