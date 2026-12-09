# Test Tracehound on a model of your system

The accuracy numbers in these docs come from one simulated shop. Before relying on Tracehound,
check it on a system shaped like yours: describe your services and calls, plant a fault in each
service, and see whether Explain names it.

## 1. Describe the system

A `Service` has a median own processing time (`base_ms`) and a `capacity` (how many requests it
works on at once); a `Call` says who calls whom, for which share of requests, and when the caller
gives up. Calls run one after another, in the order given.

```python
from tracehound.sim import Call, Service, System, Topology

services = [
    Service("gateway", "GET /orders", base_ms=5, capacity=10),
    Service("orders", "POST /orders", base_ms=15, capacity=4),
    Service("inventory", "GET /stock", base_ms=8, capacity=2),
    Service("payments", "POST /pay", base_ms=25, capacity=4),
    Service("ledger-db", "INSERT entry", base_ms=10, capacity=2),
]
calls = [
    Call("gateway", "orders", timeout_ms=2000),
    Call("orders", "inventory", timeout_ms=300),
    Call("orders", "payments", probability=0.8, timeout_ms=1000),
    Call("payments", "ledger-db", timeout_ms=300),
]
system = System(Topology("orders", services, calls, entry="gateway"))
```

The topology must be acyclic, with one entry service from which every service is reachable.
`Service` also takes `jitter` (spread of its own time, default 0.25) and `error_rate` (its own
failure rate, default 0.001).

## 2. Check that a healthy run is quiet

Size capacities so that healthy utilization stays well under 1, as in a real system:

```python
import tracehound as th

healthy = th.load(system.run(duration="5m", rps=30, seed=1).save("sim/healthy/"))
for service in healthy.services:
    print(service, round(float(healthy.metrics[service, "utilization"].values.mean()), 2))
print(th.explain(healthy).verdict.status)
```

```{code-block} text
:caption: Output

gateway 0.18
inventory 0.13
ledger-db 0.13
orders 0.4
payments 0.22
none
```

## 3. Plant a fault in every service

```python
from tracehound.sim import Fault

for kind in ("latency", "error", "regression"):
    first = 0
    for service in system.topology.service_names:
        fault = Fault(kind, service=service, at="+2m")
        run = system.run(duration="5m", rps=30, seed=1, faults=[fault])
        report = th.explain(run.save(f"sim/{kind}-{service}/"))
        first += report.localization.rank_of(service) == 1
    print(f"{kind}: planted cause ranked first in {first} of {len(services)} services")
```

```{code-block} text
:caption: Output

latency: planted cause ranked first in 5 of 5 services
error: planted cause ranked first in 5 of 5 services
regression: planted cause ranked first in 5 of 5 services
```

Fault kinds and their default strengths are in the [simulator guide](../user-guide/simulator.md).
Try each `at` time and several seeds: one run per case is a smoke test, not a measurement.

## 4. Add what makes your telemetry messy

[Realism settings](../user-guide/simulator.md#realism-knobs) add effects of real systems. Here
the database has no spans of its own and every service queues when busy:

```python
from tracehound.sim import Realism

messy = Realism(untraced=("ledger-db",), queueing=True)
for service in system.topology.service_names:
    fault = Fault("latency", service=service, at="+2m")
    run = system.run(duration="5m", rps=30, seed=1, faults=[fault], realism=messy)
    report = th.explain(run.save(f"sim/messy-{service}/"))
    print(service, report.localization.rank_of(service))
```

```{code-block} text
:caption: Output

gateway 1
inventory 1
ledger-db 1
orders 1
payments 1
```

When a planted cause is not ranked first, the report shows why: compare its evidence lines with
those of the service ranked above it ([investigate an incident](investigate-incident.md)).

## 5. Try Guard the same way

Record three healthy runs with different seeds as the baseline, and a candidate with a
`Fault("regression", service=...)` from the start (`at=0`), then run `th.guard` as in
[Guard a release](../user-guide/guard.md).
