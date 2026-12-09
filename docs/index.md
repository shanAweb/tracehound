# Tracehound

**An offline, dependency-graph root-cause engine for distributed systems.** Tracehound reads
recorded metrics and traces, ranks the most likely root cause with the evidence behind it, and
catches performance regressions before they ship. Pure Python, no model download, no API key,
benchmarked on a built-in fault simulator.

```bash
pip install --pre tracehound
tracehound demo
```

:::{note}
Tracehound is a **pre-release** (0.1.0 alpha). Explain and Guard work and are measured; the
[roadmap](roadmap.md) lists what comes before 0.1.0.
:::

## Why Tracehound

When a distributed system misbehaves, symptoms appear everywhere at once: a dozen services report
errors and high latency within seconds. The on-call engineer then plays detective: which service is
the **cause**, and which are just **victims** of it?

```text
checkout     error rate   0.00 -> 0.34    from 14:02:11   victim
cart         error rate   0.00 -> 0.29    from 14:02:09   victim
payments-db  latency      40ms -> 900ms   from 14:02:03   ROOT CAUSE: earliest, and the others call into it
```

Noticing that a number looks wrong (anomaly detection) is a solved, crowded problem. Tracehound's
contribution is the step after it, **causal localization**: it rebuilds the service dependency
graph from traces and ranks which anomalous service best explains all the others.

| Property | What it means for you |
|---|---|
| **Offline-first** | Works on recorded telemetry in a folder. No Kubernetes, agents or infrastructure. |
| **No model, no key** | Classic statistics + graph algorithms, computed in-process. Nothing to download. |
| **A library, not a SaaS** | `import tracehound` inside CI, a notebook, or your own tooling. |
| **Explains itself** | Every ranked cause carries its evidence: timing, magnitude, which victims it explains. |
| **Deterministic** | Same input -> byte-identical report, every run. |
| **Honest numbers** | Accuracy is measured on incidents with known causes and reported with confidence intervals, false alarms included ([accuracy](accuracy/index.md)). |

## Two modes today, a third later

| Mode | When | Question it answers | Status |
|---|---|---|---|
| **[Explain](guide/explain.md)** | After it breaks (post-incident) | "Across everything that looks broken, what is the most likely root cause?" | works |
| **[Guard](guide/guard.md)** | Before you ship (CI / load test) | "Did my change make it measurably worse than the known-good baseline?" | works |
| **Watch** | While it runs (early warning) | "Is a visible trend heading for a limit, and how long until it hits?" | v1 |

Watch will only extrapolate trends that are already visible (for example, a connection pool
filling up). It will never claim to predict incidents with unknown causes.

## How it works

Every mode runs the same five-stage pipeline.

```text
incident folder --> 1 Ingest --> 2 Detect --> 3 Correlate --> 4 Localize --> 5 Report
(metrics + traces)  typed data   anomalies +   one incident    ranked causes   JSON + text
                                 onset times   time window     + evidence
```

| Stage | Does | Technique (no model, no key) |
|---|---|---|
| 1 Ingest | Reads and validates metrics and trace spans ([incident folder format](guide/incident-format.md)) | stdlib `csv`/`json` + numpy |
| 2 Detect | Finds when each signal moved away from its own baseline, and how far ([details](concepts/detection.md)) | robust baselines, rank-based normal scores, a scan statistic, minimum effect sizes |
| 3 Correlate | Groups anomalies that overlap in time into episodes: a fault and its victims stay together | interval overlap |
| 4 Localize | Rebuilds the service graph from traces and ranks each episode's suspects, with evidence ([details](concepts/ranking.md)) | span tree with clock alignment ([details](concepts/traces.md)) + a blame walk that generalizes personalized PageRank |
| 5 Report | Says whether there is an incident at all, and lists the causes with their roles and evidence ([details](guide/explain.md)) | a test for chance + deterministic JSON and text |

```{toctree}
:hidden:
:caption: Get started

getting-started
```

```{toctree}
:hidden:
:caption: User guide

guide/explain
guide/guard
guide/cli
guide/incident-format
guide/simulator
guide/pipeline-in-python
```

```{toctree}
:hidden:
:caption: How it works

concepts/detection
concepts/traces
concepts/ranking
```

```{toctree}
:hidden:
:caption: Accuracy

accuracy/index
accuracy/realism
```

```{toctree}
:hidden:
:caption: Reference

api
changelog
roadmap
```
