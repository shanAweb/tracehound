"""The report as text a person reads: what was recorded, the verdict, the episodes, and the
ranked causes, each with the evidence behind it. ASCII only, so every terminal shows it."""

from typing import TYPE_CHECKING

from tracehound.localize import is_starvation
from tracehound.report.fmt import change, clock, count, day, lasting
from tracehound.report.verdict import could_be_chance

if TYPE_CHECKING:
    from tracehound.report.model import Cause, Report

HEADS = {"incident": "incident", "weak": "weak evidence", "none": "no incident"}


def render_text(report: "Report", top: int | None) -> str:
    incident, found = report.incident, report.localization
    meta = incident.meta
    start, end = meta.start_ns, meta.end_ns
    lines = [
        f"INCIDENT  {incident.path.as_posix() if incident.path else '(not from a folder)'}",
        f"RECORDED  {day(start)} {clock(start)} to {_end(start, end)} UTC"
        f" ({lasting(end - start)}), {len(incident.services)} services,"
        f" {len(incident.metrics)} metric series, {len(incident.spans)} spans",
        f"VERDICT   {HEADS[report.verdict.status]}: {report.verdict.summary}",
    ]
    lines += [f"          {reason}" for reason in report.verdict.reasons]
    if found.untraced:
        lines.append(f"UNTRACED  {', '.join(found.untraced)} (metrics only: callers unknown)")
    if found.episodes:
        lines += ["", f"EPISODES  {len(found.episodes)}"]
    for i, episode in enumerate(found.episodes):
        mine = [c for c in report.causes if c.hypothesis.episode == i]
        share = sum(c.hypothesis.score for c in mine)
        names = ", ".join(c.service for c in mine) or "(traffic drops only)"
        maybe = "  (brief and borderline: could be chance)" if could_be_chance(episode) else ""
        lasts = lasting(episode.end_ns - episode.start_ns)
        lines.append(
            f"  {i + 1}  {clock(episode.start_ns)} to {_end(episode.start_ns, episode.end_ns)}"
            f" ({lasts})  share {share:.2f}  {names}{maybe}"
        )
    shown = report.causes if top is None else report.causes[:top]
    if shown:
        lines.append("")
    width = max(len(c.service) for c in shown) if shown else 0
    for cause in shown:
        lines += _cause(cause, width, len(found.episodes) > 1)
    if len(shown) < len(report.causes):
        hidden = count(len(report.causes) - len(shown), "more cause")
        lines.append(f"(+{hidden} not shown; the JSON report lists every one)")
    return "\n".join(lines) + "\n"


def _cause(cause: "Cause", width: int, many: bool) -> list[str]:
    h = cause.hypothesis
    tag = "suspect"
    if cause.role == "root cause":
        tag = "<- ROOT CAUSE"
    elif cause.role == "likely victim":
        tag = "likely victim of " + ", ".join(cause.victim_of)
    where = f"  episode {h.episode + 1}" if many else ""
    head = f"#{cause.rank} {cause.service:<{width}}  score {h.score:.2f}  {tag}{where}"
    signals = [a for a in cause.anomalies if not is_starvation(a)]
    first = signals[0]
    more = f" (+{len(signals) - 1} more)" if len(signals) > 1 else ""
    onset = f"onset {clock(h.onset_ns)}" + (", earliest in episode" if cause.earliest else "")
    lines = [head, f"   {onset} | {change(first.signal, first.baseline, first.observed)}{more}"]
    if not cause.traced:  # no spans: who calls it, and which failures began in it, are unknown
        lines.append("   untraced: metrics only, so its victims are unknown, and failures it")
        lines.append("   caused show up as beginning in the services that call it")
        return lines
    root = cause.role == "root cause"
    if cause.others and (h.victims or root):
        listed = f": {', '.join(h.victims)}" if h.victims else ""
        explained = f"{len(h.victims)} of {count(cause.others, 'other anomalous service')}"
        lines.append(f"   explains {explained}{listed}")
    if h.starved:
        lines.append(f"   traffic cut off: {', '.join(h.starved)}")
    if h.failed_requests and (h.failures_began_here or root):
        began = f"{h.failures_began_here} of {count(h.failed_requests, 'failed request')}"
        lines.append(f"   {began} began here")
    return lines


def _end(start_ns: int, end_ns: int) -> str:
    """The end time, with its date when it falls on a later day than the start."""
    return clock(end_ns) if day(end_ns) == day(start_ns) else f"{day(end_ns)} {clock(end_ns)}"
