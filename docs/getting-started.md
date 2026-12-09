# Getting started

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

Record the incident's metrics and traces as an [incident folder](guide/incident-format.md), then:

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")
print(report.top(3))  # the most likely causes, with their evidence
report.to_json("report.json")  # everything, as JSON
```

or, from a shell, `tracehound explain incidents/payments_latency/`. See
[the Explain report](guide/explain.md) for how to read it.

## Guard a release

Record a load test of the new version and at least 3 of the current one, each as an incident
folder, then:

```python
import tracehound as th

result = th.guard("runs/pr_241/", "runs/main/")  # main/ holds the baseline runs
assert result.ok, result.regressions
```

In CI, `tracehound guard runs/pr_241/ runs/main/` exits with status 1 on a regression. See
[Guard a release](guide/guard.md).

## No data yet?

The built-in [simulator](guide/simulator.md) produces incidents with known causes, in the same
folder format, so you can try everything without a production system:

```python
from tracehound.sim import Fault, System

run = System.example("shop").run(
    duration="10m", rps=50, seed=7, faults=[Fault("latency", service="payments-db", at="+4m")]
)
run.save("incidents/payments_latency/")
```
