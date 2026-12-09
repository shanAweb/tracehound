# Convert OpenTelemetry traces and Prometheus metrics

Tracehound reads one input format, the [incident folder](../reference/incident-format.md). This
guide turns the two most common sources into one: traces exported by an OpenTelemetry Collector,
and metrics queried from Prometheus. It uses one script,
{download}`otel_to_incident.py <otel_to_incident.py>`, which needs only Python and Tracehound.

:::{dropdown} The script: otel_to_incident.py
```{literalinclude} otel_to_incident.py
:language: python
```
:::

You need:
- the **traces** of the incident window as OTLP JSON;
- the **metrics** of the same window, as Prometheus range-query responses;
- the **window** itself: start and end times, with the incident starting after the first third
  ([choose the recording window](choose-window.md)).

## 1. Export the traces as OTLP JSON

The Collector's `file` exporter (in the contrib distribution) writes every batch of spans as one
line of OTLP JSON. Add it to the traces pipeline next to your usual exporter:

```yaml
exporters:
  file:
    path: /var/lib/otel/traces.jsonl
    format: json

service:
  pipelines:
    traces:
      receivers: [otlp]
      exporters: [file]
```

Spans outside the window are dropped during conversion, so a file that covers more time is fine.
Each span's service is its resource's `service.name`. Spans with status code `ERROR` count as
failed; `OK` and `UNSET` count as succeeded.

## 2. Query the metrics from Prometheus

Save one range query per Tracehound metric, each named after the metric
(`latency_p95_ms.json`, ...) and aggregated by the label that names the service. The queries
below assume the OpenTelemetry HTTP server metric `http.server.request.duration`, which
Prometheus stores as `http_server_request_duration_seconds`, with the service in the `job`
label; change the names to match yours.

| File | Query | Unit |
|---|---|---|
| `latency_p50_ms.json` | `1000 * histogram_quantile(0.5, sum by (job, le) (rate(http_server_request_duration_seconds_bucket[1m])))` | ms |
| `latency_p95_ms.json` | the same with `0.95` | ms |
| `latency_p99_ms.json` | the same with `0.99` | ms |
| `throughput_rps.json` | `sum by (job) (rate(http_server_request_duration_seconds_count[1m]))` | requests / s |
| `error_rate.json` | see below | fraction 0-1 |
| `utilization.json` | optional: any fraction 0-1 of capacity in use, such as busy workers / pool size | fraction 0-1 |

The error rate needs a zero, not a missing value, for a service without errors:

```text
(
  sum by (job) (rate(http_server_request_duration_seconds_count{http_response_status_code=~"5.."}[1m]))
  or
  0 * sum by (job) (rate(http_server_request_duration_seconds_count[1m]))
)
/ sum by (job) (rate(http_server_request_duration_seconds_count[1m]))
```

Any other file in the folder, such as `db_connections.json`, becomes a metric of that name and
is checked for changes in both directions. Save the queries with `curl`, for a 30-minute window
and a 15-second step:

```bash
mkdir -p prometheus
PROM=http://localhost:9090
START=2026-01-01T00:00:00Z
END=2026-01-01T00:30:00Z
query() {
  curl -s "$PROM/api/v1/query_range" \
    --data-urlencode "query=$2" \
    --data-urlencode "start=$START" \
    --data-urlencode "end=$END" \
    --data-urlencode "step=15s" > "prometheus/$1.json"
}
query throughput_rps 'sum by (job) (rate(http_server_request_duration_seconds_count[1m]))'
query latency_p95_ms '1000 * histogram_quantile(0.95, sum by (job, le) (rate(http_server_request_duration_seconds_bucket[1m])))'
```

and so on for each file in the table.

**Choosing the step.** The step becomes the metric interval: a 15 s step gives one point every
15 s. Prometheus stamps each value with the end of its window, so the script moves it to the
start of the step, as the format requires. A rate over `[1m]` averages the last minute, which
smooths short changes and makes a metric's onset up to a minute late; the onsets from traces are
not affected. Detect flags nearly the same faults with 1 s and 15 s metrics, but dates them
less precisely at 15 s ([detection](../explanation/detection.md)).

## 3. Convert

From a shell:

```bash
python otel_to_incident.py --traces traces.jsonl --metrics prometheus/ \
  --start 2026-01-01T00:00:00Z --end 2026-01-01T00:30:00Z --step 15 \
  --out incidents/checkout_outage/
```

or from Python, with the script next to your code. Here it converts exports of the simulated
incident used throughout these docs, so the output can be checked:

```python
from otel_to_incident import convert

incident = convert(
    "exports/traces.jsonl",
    "exports/prometheus/",
    "incidents/from_otel/",
    start="2026-01-01T00:00:00Z",
    end="2026-01-01T00:10:00Z",
    step=1,
    sample_rate=0.1,
)
print(incident)
```

```{code-block} text
:caption: Output

Incident(path='incidents/from_otel', services=8, duration_s=600, series=48, spans=14764, planted_faults=none)
```

The script ends by loading the folder with `tracehound.load`, which checks every rule of the
format; a problem stops it with the file, line and reason
([fix format errors](check-a-folder.md)). Options:

| Option | Meaning |
|---|---|
| `--label` | the Prometheus label that names the service (default `job`) |
| `--sample-rate` | the share of requests traced, recorded in `meta.json` (optional) |

## 4. Explain it

```python
import tracehound as th

report = th.explain("incidents/from_otel/")
print(report.top(1))
```

```{code-block} text
:caption: Output

INCIDENT  incidents/from_otel
...
VERDICT   incident: payments-db is the most likely root cause (score 0.81)
...
#1 payments-db  score 0.81  <- ROOT CAUSE
...
```

The report is the same as for the original folder: these exports hold the same spans and
values, and the script writes them back byte for byte.

## Good to know

- **Traces drive the ranking.** The call graph comes from spans whose parent is in another
  service. Without traces, Tracehound cannot tell a cause from its victims: on the incident above
  with its spans removed, it ranks cart first instead of payments-db.
- **Client and server spans.** A call from cart to payments-db usually makes a client span in
  cart and a server span in payments-db; Tracehound sees the call as cart -> payments-db. A
  database without its own instrumentation has only cart's client span, so it does not appear
  as a service in the traces, only as part of cart's time.
- **Service names must match** between traces (`service.name`) and metrics (the `--label`
  value), or one service appears as two.
