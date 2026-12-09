# The built-in simulator

Real multi-service incident data with a *known* cause is hard to get, so Tracehound ships its own
source. The simulator runs synthetic traffic through a small microservice system and plants
faults in it. Because we planted them, the true cause is known. That makes accuracy
measurable, makes the benchmark reproducible, and gives every reader a demo that needs none of
their own data.

**The `shop` system** has 8 services. Arrows mean "calls", and checkout is called on 30% of requests:

```text
frontend ─┬─> auth
          ├─> catalog ──> catalog-db
          └─> checkout (30%) ─┬─> cart ─────> payments-db
                              └─> payments ─> payments-db
```

`payments-db` has two callers, so a fault there creates victims along two paths.

**How one request is simulated:**

| Rule | Detail |
|---|---|
| Arrivals | Poisson process at the requested `rps`, entering at `frontend`. |
| Own processing time | Lognormal around each service's median (`base_ms`, jitter sigma 0.25), split half before and half after its calls. |
| Calls | Made one after another, in topology order. A span's duration is its own time plus its callees' time. (With `parallel_calls`, all at once; see [Realism knobs](#realism-knobs).) |
| Errors | Each service fails by itself with probability `error_rate` (0.1% by default). A failure propagates to the caller, which stops making further calls. |
| Timeouts | Each call has a timeout. If the callee is slower, the caller gives up and fails, while the callee's own span keeps running, as in real systems. Healthy `shop` latencies are at least 5x below every timeout. |
| Metrics | Computed from **every** request, per service, per interval (default 1 s): p50/p95/p99 latency, error rate, throughput, utilization. |
| Utilization | Requests in flight ÷ the service's `capacity` (Little's law), plus any pool share held by a saturation leak, capped at 1.0 like a real pool gauge. Every service reports it, so its presence never gives away the faulty one. Capacities are sized for about 50 rps (healthy utilization 0.2-0.35); higher rps only raises the gauge. Requests queue for workers only with the `queueing` knob. |
| Traces | **Head-sampled** (default 10%): a request's whole trace is kept or dropped. |
| Window | The run records spans that *start* inside `[start, start + duration)`, like an export cut at end time. |
| Determinism | One seeded generator (`random.Random(seed)`) drives everything. The same seed gives byte-identical files. |

**Measured** (macOS x86_64, Python 3.12, `duration="10m", rps=50, seed=7`):

| Quantity | Value |
|---|---|
| Requests simulated | 29,721 (Poisson mean 30,000) |
| Traces kept | 2,927 (9.85%) with 15,679 spans, 5.36 spans per trace |
| Simulation time | 0.98 s (best of 3), plus 0.16 s to write the files |
| Folder size | 5.0 MB (3.8 MB traces, 1.2 MB metrics) |

## Realism knobs

The plain simulator is too clean for an honest benchmark: clocks agree, calls run one after
another, every service is traced and a slow callee never slows its caller's own work. A fault
then leaves a clean trail, which flatters any ranking. `Realism` adds those effects back. Every
knob is off by default, and a run with all knobs off is byte-identical to one made before they
existed (checked on 8 reference runs).

```python
from tracehound.sim import Realism, System

messy = Realism(
    clock_skew_ms=10,
    parallel_calls=True,
    untraced=("auth",),
    queueing=True,
)
run = System.example("shop").run(duration="10m", rps=50, seed=7, realism=messy)
# the settings and every service's clock offset are recorded in ground_truth.json
```

| Knob | What it models | How |
|---|---|---|
| `clock_skew_ms` | hosts whose clocks disagree | every service's clock is off by a fixed amount, drawn once per run (normal, this standard deviation). Spans carry their service's clock; metrics are timestamped by the collector, so they are not skewed |
| `parallel_calls` | fan-out: a service calls its dependencies concurrently | all calls start at once and the caller waits for all of them; it fails as soon as the first fails or times out, while the others run on |
| `untraced` | uninstrumented services (often databases) | these services emit no spans, only metrics. Their callees' spans still name the missing span as parent |
| `queueing` (+ `queue_limit_ms`, default 1000) | worker pools: a slow callee ties up its callers | each service has `capacity` workers. A request holds one until its span ends, *including while it waits for callees*, and queues (first come, first served, inside its span) when all are busy. One that would wait longer than the limit is rejected: it fails without making calls. (A server that starts its span only when a worker picks the request up would hide the wait from its own span; putting it inside is the harder case for self time.) |

The fifth source of mess, **unrelated anomalies**, needs no knob: it is an extra, short `Fault`
elsewhere in the run. The benchmark adds one per incident (see
[accuracy per knob](../explanation/realism.md)).

## Planting faults

```python
from tracehound.sim import Fault

# payments-db is slower from 4 minutes after the start to the end
Fault("latency", service="payments-db", at="+4m")
# half of cart's requests fail, for 1 minute from 2 minutes after the start
Fault("error", service="cart", at="+2m", duration="1m", strength=0.5)
```

`at` is the offset from the start of the run (`0`, `90`, `"4m"` or `"+4m"`). `duration` defaults to
"until the run ends". `strength` defaults per kind:

| Kind | `strength` means | Default | What it models |
|---|---|---|---|
| `latency` | extra own processing time, in ms | 850 | a slow dependency (the spec's "40 ms -> 900 ms") |
| `error` | chance a request fails inside the service | 0.3 | a bad deploy or a failing dependency |
| `saturation` | seconds until the service's pool is exhausted | 300 | a connection or memory leak: requests queue as the pool fills (own time x 1/(1 - leaked), at most 20x), then every request is rejected |
| `regression` | multiplier on own processing time | 1.3 | a new version that is quietly slower (for Guard) |

A fault is applied when a service *starts* handling a request. Several faults can be active at
once: added latencies sum, multipliers multiply, and the highest error rate wins.

**What a fault looks like from the outside.** Measured on `shop` (2 min at 50 rps, seed 3; latency and
error faults at +60 s, averaged over +65 s to +115 s). Each row is checked by
`tests/sim/test_sim_propagation.py`:

| Planted fault | Root cause | Victims (error rate after onset) | Untouched |
|---|---|---|---|
| `latency` in payments-db | p50 40 -> 904 ms | cart 0.99, checkout 1.00, frontend 0.31; payments traffic drops 14.4 -> 0.14 rps (checkout fails before calling it) | auth, catalog, catalog-db |
| `error` 0.3 in payments-db | errors 0.31 | cart 0.30, payments 0.32, checkout 0.53 (expected 1 - 0.7² = 0.51), frontend 0.16 | auth, catalog, catalog-db |
| `saturation` in catalog-db (60 s to exhaustion, from +30 s) | utilization 0.30 -> 0.39 -> 0.62 -> 0.90 -> 1.00 over +30 s to +70 s; p50 6 -> 80 ms; then 100% errors from +90 s | catalog 1.00, frontend 1.00 | checkout path (never reached) |
| `regression` x1.3 in payments-db | p50 x1.30 | none: the highest error rate anywhere is 0.005, so only a baseline comparison reveals it | everything |
