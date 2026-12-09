"""Is there an incident at all? The verdict separates real changes from what chance produces.

Detect accepts a signal at evidence 7, which keeps each signal's chance of a false alarm under
0.1% on Gaussian noise. An incident has about 56 signals, and real telemetry is heavier-tailed
than Gaussian, so a few recordings of a healthy system still show one anomaly. Noise crosses
the threshold the way a lucky streak does: *briefly and barely*. A shift that lasts, or one that
clears the threshold by a wide margin, is not what noise produces.

So an episode **could be chance** when its strongest anomaly has evidence under
``CHANCE_EVIDENCE`` and none of its anomalies lasts ``CHANCE_SECONDS`` or longer. Seconds, not
data points: at 15 s metrics a single point already lasts 15 s. The verdict is

- ``none``: nothing to blame (no anomaly, or only traffic drops);
- ``weak``: every episode could be chance. The causes are still listed, as leads;
- ``incident``: at least one episode could not be chance.

Measured on dev seeds (900 healthy runs and 1,440 incidents over nine realism settings and
both metric intervals): all 21 healthy runs with a hypothesis had evidence 8.1 or less and
lasted 16 s or less, so all became ``weak``; no incident whose cause Detect found became
``weak``. The two limits leave a margin over those worst healthy cases; they are not fitted.
"""

from tracehound._format import NS_PER_S
from tracehound.correlate import Episode
from tracehound.detect import Anomaly, Detection
from tracehound.localize import Localization, is_starvation
from tracehound.report.fmt import change, count, lasting
from tracehound.report.model import Verdict

CHANCE_EVIDENCE = 8.5  # Detect's threshold is 7
CHANCE_SECONDS = 30.0


def could_be_chance(episode: Episode) -> bool:
    """Brief and borderline: what a healthy system shows now and then by chance alone."""
    found = [a for a in episode.anomalies if not is_starvation(a)]
    if not found:
        return False
    longest = max(a.end_ns - a.onset_ns for a in found)
    return max(a.evidence for a in found) < CHANCE_EVIDENCE and longest < CHANCE_SECONDS * NS_PER_S


def judge(detection: Detection, found: Localization) -> Verdict:
    """The verdict for a localization, with the facts behind it."""
    if not found.hypotheses:
        what = "only traffic drops" if detection.anomalies else "no anomaly"
        reason = f"{count(detection.signals_checked, 'signal')} checked against their baselines"
        return Verdict("none", f"{what}, so nothing to blame", (reason,))
    chance = [could_be_chance(e) for e in found.episodes]
    real = [h for h in found.hypotheses if not chance[h.episode]]
    if real:
        top = real[0]
        episode = found.episodes[top.episode]
        services = len({a.service for a in _suspects(episode)})
        reasons = [
            f"episode {top.episode + 1}: {count(services, 'anomalous service')} over "
            f"{lasting(episode.end_ns - episode.start_ns)}; strongest evidence "
            f"{_strongest(episode):.1f}"
        ]
        reasons += [
            f"episode {i + 1} is brief and borderline: it could be chance"
            for i, maybe in enumerate(chance)
            if maybe
        ]
        summary = f"{top.service} is the most likely root cause (score {top.score:.2f})"
        return Verdict("incident", summary, tuple(reasons))
    reasons = [
        f"every episode is brief and borderline: evidence under {CHANCE_EVIDENCE:g}, "
        f"no anomaly lasting {CHANCE_SECONDS:g} s"
    ]
    for i, episode in enumerate(found.episodes):
        if _suspects(episode):
            first = max(_suspects(episode), key=lambda a: a.evidence)
            what = change(first.signal, first.baseline, first.observed)
            reasons.append(
                f"episode {i + 1}: {first.service} {what} for "
                f"{lasting(first.end_ns - first.onset_ns)}, evidence {first.evidence:.1f}"
            )
    summary = "nothing a healthy system does not also show now and then by chance"
    return Verdict("weak", summary, tuple(reasons))


def _suspects(episode: Episode) -> list[Anomaly]:
    return [a for a in episode.anomalies if not is_starvation(a)]


def _strongest(episode: Episode) -> float:
    return max(a.evidence for a in _suspects(episode))
