# Tracehound

**Find the root cause of an incident in recorded metrics and traces, and catch performance
regressions before they ship.** Pure Python, offline, no model download, no API key.

```bash
pip install --pre tracehound
tracehound demo
```

:::{note}
Tracehound is a **pre-release** (0.1.0 alpha). Explain and Guard work and are measured; see the
[known limitations](explanation/limitations.md) and the [roadmap](release-notes/roadmap.md).
:::

::::{grid} 1 2 3 3
:gutter: 3

:::{grid-item-card} Getting started
:link: getting-started/index
:link-type: doc

Install Tracehound, run the demo, and try both modes in a few minutes.
:::

:::{grid-item-card} Tutorial
:link: getting-started/tutorial
:link-type: doc

10 minutes to Tracehound: make an incident, explain it, check a release.
:::

:::{grid-item-card} User guide
:link: user-guide/index
:link-type: doc

How to explain an incident, guard a release, and generate incidents with the simulator.
:::

:::{grid-item-card} How-to guides
:link: how-to/index
:link-type: doc

Convert OpenTelemetry and Prometheus data, run Guard in CI, investigate results.
:::

:::{grid-item-card} Reference
:link: reference/index
:link-type: doc

Every function, command-line option, file format, JSON field and setting.
:::

:::{grid-item-card} How it works
:link: explanation/index
:link-type: doc

The methods behind each answer, the experiments that chose them, and measured accuracy.
:::
::::

## Why Tracehound

When a distributed system misbehaves, a dozen services report errors and high latency within
seconds. Which one is the **cause**, and which are just **victims** of it?

```text
checkout     error rate   0.00 -> 0.34    from 14:02:11   victim
cart         error rate   0.00 -> 0.29    from 14:02:09   victim
payments-db  latency      40ms -> 900ms   from 14:02:03   ROOT CAUSE: earliest, and the others call into it
```

Noticing that a number looks wrong is anomaly detection, a solved and crowded problem.
Tracehound does the step after it: it rebuilds the service dependency graph from traces and ranks
which anomalous service best explains all the others, with the evidence for every verdict.

| | |
|---|---|
| **Offline-first** | Works on recorded telemetry in a folder. No agents, no infrastructure. |
| **No model, no key** | Classic statistics and graph algorithms, computed in-process. |
| **Explains itself** | Every ranked cause carries its evidence: timing, size of the change, which victims it explains. |
| **Deterministic** | Same input, byte-identical report, every run. |
| **Honest numbers** | Accuracy measured on incidents with known causes, with confidence intervals and false alarms ([accuracy](explanation/accuracy.md)). |

## Two modes, and a third later

| Mode | When | Question it answers | Status |
|---|---|---|---|
| **[Explain](user-guide/explain.md)** | After it breaks | "Across everything that looks broken, what is the most likely root cause?" | available |
| **[Guard](user-guide/guard.md)** | Before you ship | "Did my change make it measurably worse than the known-good baseline?" | available |
| **Watch** | While it runs | "Is a visible trend heading for a limit, and how long until it hits?" | planned for v1 |

```{toctree}
:hidden:

getting-started/index
user-guide/index
how-to/index
reference/index
explanation/index
release-notes/index
```
