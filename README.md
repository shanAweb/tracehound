# Tracehound

**Find the root cause of an incident in recorded metrics and traces, and catch performance
regressions before they ship.** Pure Python, offline, no model download, no API key.

[![PyPI](https://img.shields.io/pypi/v/tracehound)](https://pypi.org/project/tracehound/)
[![Python](https://img.shields.io/pypi/pyversions/tracehound)](https://pypi.org/project/tracehound/)
[![CI](https://github.com/shanAweb/tracehound/actions/workflows/ci.yml/badge.svg)](https://github.com/shanAweb/tracehound/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-shanaweb.github.io-blue)](https://shanaweb.github.io/tracehound/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/shanAweb/tracehound/blob/main/LICENSE)

**[Documentation](https://shanaweb.github.io/tracehound/)** ·
**[Getting started](https://shanaweb.github.io/tracehound/getting-started/index.html)** ·
**[Tutorial](https://shanaweb.github.io/tracehound/getting-started/tutorial.html)** ·
**[User guide](https://shanaweb.github.io/tracehound/user-guide/index.html)** ·
**[How-to guides](https://shanaweb.github.io/tracehound/how-to/index.html)** ·
**[API reference](https://shanaweb.github.io/tracehound/reference/api/index.html)** ·
**[Release notes](https://shanaweb.github.io/tracehound/release-notes/index.html)**

> **Pre-release (0.1.0 alpha).** Explain and Guard work and are measured; a few known
> limitations are listed under [known limitations](https://shanaweb.github.io/tracehound/explanation/limitations.html).

## Why

When a distributed system misbehaves, a dozen services report errors and high latency within
seconds. Which one is the **cause**, and which are just **victims** of it?

```text
checkout     error rate   0.00 -> 0.34    from 14:02:11   victim
cart         error rate   0.00 -> 0.29    from 14:02:09   victim
payments-db  latency      40ms -> 900ms   from 14:02:03   ROOT CAUSE: earliest, and the others call into it
```

Tracehound rebuilds the service dependency graph from traces and ranks which anomalous service
best explains all the others, with the evidence for each verdict. It works on telemetry recorded
in a folder: no agents, no infrastructure, deterministic output.

## Install and try it

```bash
pip install --pre tracehound
tracehound demo
```

The demo simulates 10 minutes of an 8-service web shop, plants a slow database without telling
Tracehound where, and checks its answer:

```text
#1 payments-db  score 0.81  <- ROOT CAUSE
   onset 00:03:59, earliest in episode | self time 40 -> 881 ms (+4 more)
   explains 4 of 4 other anomalous services: cart, checkout, frontend, payments
   479 of 486 failed requests began here
...
Planted cause: latency in payments-db. Tracehound: ranked #1.
```

## Explain: what caused this incident?

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")  # metrics + traces in a folder
print(report.top(3))  # the most likely causes, with their evidence
report.to_json("report.json")  # everything, byte-identical on every run
```

Every report also says whether the recording shows an incident at all, or only the brief,
borderline blips a healthy system shows by chance. [The Explain
report](https://shanaweb.github.io/tracehound/user-guide/explain.html) shows how to read it.

## Guard: is the new version worse?

```python
result = th.guard("runs/pr_241/", "runs/main/")  # a load test vs >= 3 baseline load tests
assert result.ok, result.regressions
```

```text
GUARD     FAILED: 16 checks regressed in 5 services
...
MOST LIKELY CAUSE  payments-db (share 0.84)
#1 payments-db  share 0.84
   self time    40.1 -> 52.6 ms (+31%)  baseline 40.1, 40.0, 40.1  p < 1e-12
...
```

In CI, `tracehound guard runs/pr_241/ runs/main/` exits with status 1 on a regression. [How
Guard decides](https://shanaweb.github.io/tracehound/explanation/guard-statistics.html) explains the statistics.

## How accurate is it?

Measured on simulated incidents with known causes, on held-out runs never used to tune anything,
with 95% intervals. The headline numbers include clock skew, parallel calls, an untraced service,
queueing and unrelated glitches all at once.

| | Target | Result |
|---|---|---|
| Explain: true cause ranked first | >= 0.75 | **0.969** [0.929, 0.987], every realism effect on |
| Explain: true cause in the top 3 | >= 0.90 | **0.975** [0.937, 0.990] |
| Guard: regressions caught | >= 0.90 | **1.000** [0.981, 1.00] clean; 0.975 [0.94, 0.99] every effect on (dev runs only) |
| Guard: clean runs failed | <= 0.05 | **0.000** [0, 0.019] clean; 0.010 [0.003, 0.036] every effect on (dev runs only) |

Known limits, such as Guard under clock skew alone (recall 0.91 [0.86, 0.94]), are listed under
[known limitations](https://shanaweb.github.io/tracehound/explanation/limitations.html). Once loaded, an
incident of about 16,000 spans takes about 70 ms to analyse.

## How it works

Detect finds when each signal (metrics, and each service's own time from traces) moved away from
its baseline; Correlate groups anomalies that overlap in time; Localize walks the call graph
from anomalous callers to anomalous callees, because faults travel the other way, so blame
collects at the service that explains the others. [How it
works](https://shanaweb.github.io/tracehound/explanation/index.html) has the details and the
experiments behind every choice.

## Documentation

- [Getting started](https://shanaweb.github.io/tracehound/getting-started/index.html): install, run the demo, first incident;
  then [10 minutes to Tracehound](https://shanaweb.github.io/tracehound/getting-started/tutorial.html)
- [User guide](https://shanaweb.github.io/tracehound/user-guide/index.html): [Explain an incident](https://shanaweb.github.io/tracehound/user-guide/explain.html) ·
  [Guard a release](https://shanaweb.github.io/tracehound/user-guide/guard.html) · [Simulator](https://shanaweb.github.io/tracehound/user-guide/simulator.html)
- [How-to guides](https://shanaweb.github.io/tracehound/how-to/index.html):
  [OpenTelemetry + Prometheus](https://shanaweb.github.io/tracehound/how-to/convert-otel-prometheus.html) ·
  [Investigate an incident](https://shanaweb.github.io/tracehound/how-to/investigate-incident.html) ·
  [Guard in GitHub Actions](https://shanaweb.github.io/tracehound/how-to/guard-github-actions.html) ·
  [FAQ](https://shanaweb.github.io/tracehound/how-to/faq.html)
- [Reference](https://shanaweb.github.io/tracehound/reference/index.html): [Python API](https://shanaweb.github.io/tracehound/reference/api/index.html) ·
  [Command line](https://shanaweb.github.io/tracehound/reference/cli.html) ·
  [Incident folder format](https://shanaweb.github.io/tracehound/reference/incident-format.html) ·
  [Settings](https://shanaweb.github.io/tracehound/reference/settings.html)
- [How it works](https://shanaweb.github.io/tracehound/explanation/index.html): [Accuracy](https://shanaweb.github.io/tracehound/explanation/accuracy.html) ·
  [Known limitations](https://shanaweb.github.io/tracehound/explanation/limitations.html)
- [Release notes](https://shanaweb.github.io/tracehound/release-notes/index.html) · [Roadmap](https://shanaweb.github.io/tracehound/release-notes/roadmap.html)

## Contributing and license

See [CONTRIBUTING.md](https://github.com/shanAweb/tracehound/blob/main/CONTRIBUTING.md) for the
development setup. MIT licensed; see
[LICENSE](https://github.com/shanAweb/tracehound/blob/main/LICENSE).
