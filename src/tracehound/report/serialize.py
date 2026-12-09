"""The report as JSON: plain values, rounded numbers, sorted keys, one trailing newline.

The layout is versioned (``FORMAT``, ``VERSION``) and documented in the docs:
https://shanaweb.github.io/tracehound/guide/explain.html#the-json-record. Times appear twice:
ISO 8601 UTC, and seconds since the recording began (``_s``).
"""

import json
from dataclasses import asdict
from typing import TYPE_CHECKING

from tracehound._format import JsonValue
from tracehound.detect import Anomaly
from tracehound.localize import is_starvation
from tracehound.report.fmt import iso, number, seconds
from tracehound.report.verdict import could_be_chance

if TYPE_CHECKING:
    from tracehound.report.model import Cause, Report

FORMAT = "tracehound.report"
VERSION = 1


def dumps(data: dict[str, JsonValue]) -> str:
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def report_dict(report: "Report") -> dict[str, JsonValue]:
    incident, detection, found = report.incident, report.detection, report.localization
    meta = incident.meta
    start = meta.start_ns

    def at(t_ns: int) -> dict[str, JsonValue]:
        return {"time": iso(t_ns), "s": seconds(t_ns - start)}

    episodes: list[JsonValue] = []
    for i, episode in enumerate(found.episodes):
        mine = [c for c in report.causes if c.hypothesis.episode == i]
        episodes.append({
            "index": i,
            "start": at(episode.start_ns),
            "end": at(episode.end_ns),
            "share": number(sum(c.hypothesis.score for c in mine)),
            "services": list(episode.services),
            "suspects": [c.service for c in mine],
            "anomalies": len(episode.anomalies),
            "could_be_chance": could_be_chance(episode),
        })  # fmt: skip
    return {
        "format": FORMAT,
        "version": VERSION,
        "incident": {
            "path": incident.path.as_posix() if incident.path else None,
            "start": at(start),
            "end": at(meta.end_ns),
            "metric_interval_s": number(meta.metric_interval_s),
            "services": list(incident.services),
            "metric_series": len(incident.metrics),
            "spans": len(incident.spans),
            "untraced": list(found.untraced),
        },
        "verdict": {
            "status": report.verdict.status,
            "summary": report.verdict.summary,
            "reasons": list(report.verdict.reasons),
        },
        "episodes": episodes,
        "causes": [_cause(c, at) for c in report.causes],
        "graph": {
            "edges": [[a, b, n] for a, b, n in found.graph.edges],
            "untraced_edges": [[a, b] for a, b in found.untraced_edges],
        },
        "detection": {
            "baseline_end": at(detection.baseline_end_ns),
            "signals_checked": detection.signals_checked,
            "skipped": [[service, signal] for service, signal in detection.skipped],
            "config": {k: _plain(v) for k, v in asdict(detection.config).items()},
        },
    }


def _cause(cause: "Cause", at: "_At") -> dict[str, JsonValue]:
    h = cause.hypothesis
    return {
        "rank": cause.rank,
        "service": h.service,
        "score": number(h.score),
        "role": cause.role,
        "victim_of": list(cause.victim_of),
        "episode": h.episode,
        "traced": cause.traced,
        "onset": at(h.onset_ns),
        "earliest_in_episode": cause.earliest,
        "victims": list(h.victims),
        "other_suspects": cause.others,
        "starved": list(h.starved),
        "failed_requests": {"began_here": h.failures_began_here, "in_episode": h.failed_requests},
        "anomalies": [_anomaly(a, at) for a in cause.anomalies],
    }


def _anomaly(a: Anomaly, at: "_At") -> dict[str, JsonValue]:
    return {
        "signal": a.signal,
        "direction": a.direction,
        "source": a.source,
        "traffic_drop": is_starvation(a),
        "onset": at(a.onset_ns),
        "end": at(a.end_ns),
        "resolution_s": seconds(a.resolution_ns),
        "baseline": number(a.baseline),
        "observed": number(a.observed),
        "shift_sigma": number(a.shift, 2),
        "evidence": number(a.evidence, 2),
    }


def _plain(value: object) -> JsonValue:
    if isinstance(value, float):
        return number(value, 6)
    if isinstance(value, bool | int | str) or value is None:
        return value
    raise TypeError(f"unexpected setting {value!r}")


if TYPE_CHECKING:
    from collections.abc import Callable

    _At = Callable[[int], dict[str, JsonValue]]
