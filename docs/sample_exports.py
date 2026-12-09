"""Export a Tracehound incident as OpenTelemetry and Prometheus would, for the docs' examples.

Traces become OTLP JSON lines (one export request per service and batch), metrics become one
Prometheus range-query response per metric, with each value stamped at the end of its interval.
``check_examples.py`` runs the conversion how-to on these files.
"""

import json
from pathlib import Path
from typing import Any

import tracehound as th

BATCH = 2000


def _span(spans: Any, i: int) -> dict[str, Any]:
    span: dict[str, Any] = {
        "traceId": str(spans.trace_id[i]),
        "spanId": str(spans.span_id[i]),
        "name": str(spans.name[i]),
        "kind": 2,
        "startTimeUnixNano": str(int(spans.start_ns[i])),
        "endTimeUnixNano": str(int(spans.end_ns[i])),
        "status": {"code": 2} if bool(spans.error[i]) else {},
    }
    if spans.parent_span_id[i]:
        span["parentSpanId"] = str(spans.parent_span_id[i])
    return span


def write_traces(incident: th.Incident, path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for service in incident.spans.services:
            spans = incident.spans.of_service(service)
            for first in range(0, len(spans.span_id), BATCH):
                resource = {
                    "attributes": [{"key": "service.name", "value": {"stringValue": service}}]
                }
                batch = [
                    _span(spans, i) for i in range(first, min(first + BATCH, len(spans.span_id)))
                ]
                request = {
                    "resourceSpans": [
                        {"resource": resource, "scopeSpans": [{"scope": {}, "spans": batch}]}
                    ]
                }
                f.write(json.dumps(request) + "\n")


def write_metrics(incident: th.Incident, folder: Path) -> None:
    step_s = incident.meta.metric_interval_s
    by_metric: dict[str, list[dict[str, Any]]] = {}
    for (service, metric), series in incident.metrics.items():
        values = [
            [round(int(ts) / 1000 + step_s, 3), repr(float(v))]
            for ts, v in zip(series.timestamps_ms, series.values, strict=True)
        ]
        by_metric.setdefault(metric, []).append({"metric": {"job": service}, "values": values})
    folder.mkdir(parents=True, exist_ok=True)
    for metric, result in by_metric.items():
        response = {"status": "success", "data": {"resultType": "matrix", "result": result}}
        (folder / f"{metric}.json").write_text(json.dumps(response) + "\n", encoding="utf-8")


def write_exports(incident_folder: Path, out: Path) -> None:
    """``out/traces.jsonl`` and ``out/prometheus/*.json`` for the incident in the folder."""
    incident = th.load(incident_folder)
    out.mkdir(parents=True, exist_ok=True)
    write_traces(incident, out / "traces.jsonl")
    write_metrics(incident, out / "prometheus")
