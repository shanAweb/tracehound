# How it works

Why Tracehound gives the answers it gives: the methods behind each stage, the experiments that
chose them, how accuracy is measured, and where it falls short.

```text
incident folder --> 1 Ingest --> 2 Detect --> 3 Correlate --> 4 Localize --> 5 Report
(metrics + traces)  typed data   anomalies +   one incident    ranked causes   JSON + text
                                 onset times   time window     + evidence
```

| Page | What it explains |
|---|---|
| [Detection](detection.md) | how a signal's change and its start are found, and why the thresholds are what they are |
| [Signals from traces](traces.md) | self time, where failures begin, clock skew, services without spans |
| [How a root cause is ranked](ranking.md) | episodes, suspects, the blame walk, the score |
| [Is it an incident at all?](verdict.md) | telling a real change from chance |
| [How Guard decides](guard-statistics.md) | run summaries, the moderated t-test, Holm's correction |
| [How quality is measured](accuracy.md) | the protocol, and results against the targets |
| [Accuracy per realism setting](realism.md) | what clock skew, untraced services, queueing and glitches cost |
| [Known limitations](limitations.md) | what does not work well yet, and why |

```{toctree}
:hidden:

detection
traces
ranking
verdict
guard-statistics
accuracy
realism
limitations
```
