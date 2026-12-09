# Input format: the incident folder

Every mode reads the same folder format. The simulator writes it, and Guard's load-test runs use
it too.

```text
my_incident/
  meta.json          required  - time range and sampling information
  metrics.csv        required  - one row per (time, service, metric) sample
  traces.jsonl       required  - one span per line
  ground_truth.json  optional  - the planted cause (simulator output only)
```

**`meta.json`**: `format_version` (must be `1`), `start_ns`, `end_ns` (after `start_ns`) and
`metric_interval_s` (> 0) are required. `trace_sample_rate` (in (0, 1]) and `source` are optional.

```json
{
  "format_version": 1,
  "start_ns": 1767225600000000000,
  "end_ns": 1767226200000000000,
  "metric_interval_s": 1.0,
  "trace_sample_rate": 0.1,
  "source": "tracehound.sim"
}
```

**`metrics.csv`** has long-format rows sorted by `service`, `metric`, `timestamp_ms`:

```text
timestamp_ms,service,metric,value
1767225600000,payments-db,latency_p95_ms,41.2
1767225601000,payments-db,latency_p95_ms,39.8
```

| Standard metric | Unit | Bad direction |
|---|---|---|
| `latency_p50_ms`, `latency_p95_ms`, `latency_p99_ms` | milliseconds | up |
| `error_rate` | fraction 0-1 | up |
| `throughput_rps` | requests / second | down |
| `utilization` | fraction 0-1 of capacity in use | up |
| anything else (e.g. `db_connections`) | as named | either (two-sided) |

Rules for `metrics.csv`:
- `timestamp_ms` is the **start** of the interval. A request counts in the interval in which it started.
- An interval with no requests has only `throughput_rps = 0` and `utilization`. Latency and error
  rate are left out, because they are undefined for zero requests and are never invented.
- Values are rounded to 4 decimals, with trailing zeros dropped (`3`, `41.2`, `0.0012`).

**`traces.jsonl`** has one span per line, sorted by `start_ns`, then `span_id`:

```json
{"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7", "parent_span_id": null, "service": "checkout", "name": "POST /checkout", "start_ns": 1767225600123000000, "end_ns": 1767225600187000000, "status": "ok"}
```

`status` is `"ok"` or `"error"`. All times are integer Unix epochs whose unit is in the field name
(`_ns` = nanoseconds, `_ms` = milliseconds). A root span has `parent_span_id` set to `null` or `""`,
or leaves it out. Extra fields, such as OpenTelemetry `attributes`, are allowed and ignored.

**`ground_truth.json`** (simulator only) records the seed and every planted fault, sorted by onset.
A healthy run has `"faults": []`.

```json
{
  "faults": [
    {
      "end_ns": 1767226200000000000,
      "kind": "latency",
      "params": {"added_ms": 850.0},
      "service": "payments-db",
      "start_ns": 1767225840000000000
    }
  ],
  "seed": 7
}
```

`params` holds one entry named after the kind: `added_ms` (latency), `error_rate` (error),
`time_to_exhaustion_s` (saturation) or `latency_factor` (regression).

**What `load()` checks.** It stops at the first problem and reports it as `file:line: reason`.

| File | Checks |
|---|---|
| all | the three required files exist; text is valid UTF-8; JSON is valid and has no `NaN` or `Infinity` |
| `meta.json` | required fields present; integers are real integers (`true` and `"12"` are rejected) and fit in 64 bits; `end_ns > start_ns`; `format_version` is supported |
| `metrics.csv` | exact header; 4 fields per row; `timestamp_ms` is a plain integer inside the recording window `[start_ns, end_ns)`; `value` is a finite number; no duplicate `(service, metric, timestamp_ms)` |
| `traces.jsonl` | one JSON object per line (blank lines skipped); required fields and types; `start_ns` inside the recording window; `end_ns >= start_ns`; `status` is `ok` or `error`; no duplicate `span_id` within a trace |
| `ground_truth.json` | `faults` is a list; every fault has `kind`, `service`, `start_ns < end_ns` and numeric `params` |

Rows and spans may appear in any order. `load()` sorts them, so the result does not depend on it.

**From OpenTelemetry and Prometheus:** a complete conversion script is in
[convert OpenTelemetry traces and Prometheus metrics](../how-to/convert-otel-prometheus.md). A
built-in adapter is planned.
