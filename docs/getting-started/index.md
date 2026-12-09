# Getting started

Install Tracehound, see it work, and run each mode once. New to it? The
[10-minute tutorial](tutorial.md) walks through everything step by step.

## Install

Tracehound needs Python **3.12 or newer**. Its only dependencies are `numpy`, `scipy` and
`networkx`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --pre tracehound
```

`--pre` asks pip for the pre-release explicitly. Optional extras: `pip install --pre
"tracehound[pandas]"` (DataFrame helpers) and `"tracehound[ml]"` (scikit-learn detectors).

## See it work: the demo

```bash
tracehound demo
```

The demo simulates 10 minutes of an 8-service web shop at 50 requests per second, plants a
latency fault in `payments-db` without telling Tracehound where, explains the incident, and
checks the answer against the planted cause. It takes about 3 seconds; the first cause it
reports, and its last line:

```text
#1 payments-db  score 0.81  <- ROOT CAUSE
   onset 00:03:59, earliest in episode | self time 40 -> 881 ms (+4 more)
   explains 4 of 4 other anomalous services: cart, checkout, frontend, payments
   479 of 486 failed requests began here
...
Planted cause: latency in payments-db. Tracehound: ranked #1.
```

`tracehound demo --kind error --service catalog` plants a different fault; `--save DIR` keeps the
incident folder so you can explain it again yourself.

## Explain an incident

Record the incident's metrics and traces as an [incident folder](../reference/incident-format.md), then:

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")
print(report.top(1))  # the verdict and the most likely cause, with its evidence
report.to_json("report.json")  # everything, as JSON
```

```{code-block} text
:caption: Output

INCIDENT  incidents/payments_latency
...
VERDICT   incident: payments-db is the most likely root cause (score 0.81)
...
#1 payments-db  score 0.81  <- ROOT CAUSE
   onset 00:03:59, earliest in episode | self time 40 -> 881 ms (+4 more)
   explains 4 of 4 other anomalous services: cart, checkout, frontend, payments
   479 of 486 failed requests began here
(+4 more causes not shown; the JSON report lists every one)
```

or, from a shell, `tracehound explain incidents/payments_latency/`. See
[Explain an incident](../user-guide/explain.md) for how to read it.

## Guard a release

Record a load test of the new version and at least 3 of the current one, each as an incident
folder, then:

```python
import tracehound as th

result = th.guard("runs/pr_241/", "runs/main/")  # main/ holds the baseline runs
print(result.to_text())
```

```{code-block} text
:caption: Output

GUARD     FAILED: 16 checks regressed in 5 services
...
MOST LIKELY CAUSE  payments-db (share 0.84)
...
```

In a test, `assert result.ok, result.regressions` fails with the regressed checks; in CI,
`tracehound guard runs/pr_241/ runs/main/` exits with status 1. See
[Guard a release](../user-guide/guard.md).

## No data yet?

The built-in [simulator](../user-guide/simulator.md) produces incidents with known causes, in the same
folder format, so you can try everything without a production system:

```python
from tracehound.sim import Fault, System

shop = System.example("shop")
latency = Fault("latency", service="payments-db", at="+4m")
run = shop.run(duration="10m", rps=50, seed=7, faults=[latency])
run.save("incidents/payments_latency/")
```

## Next

- [10 minutes to Tracehound](tutorial.md): a guided tour with the simulator.
- [How-to guides](../how-to/index.md): your own data, CI, and investigating results.
- [Troubleshooting and FAQ](../how-to/faq.md).

```{toctree}
:hidden:

tutorial
```
