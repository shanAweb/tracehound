# Check an incident folder and fix format errors

Both `tracehound.load` and `tracehound explain` check every rule of the
[incident folder format](../reference/incident-format.md) before doing anything else. The first
problem stops them with the file, the line and the reason.

## Check a folder

From a shell, `tracehound explain FOLDER` prints the problem and stops. In Python:

```python
import shutil

import tracehound as th

shutil.copytree("incidents/payments_latency/", "incidents/broken/")
with open("incidents/broken/traces.jsonl", encoding="utf-8") as f:
    text = f.read()
with open("incidents/broken/traces.jsonl", "w", encoding="utf-8") as f:
    f.write(text.replace('"status": "ok"', '"status": "OK"', 1))

try:
    th.load("incidents/broken/")
except th.IncidentFormatError as problem:
    print(problem)
```

```{code-block} text
:caption: Output

incidents/broken/traces.jsonl:1: status must be 'ok' or 'error', got 'OK'
```

Fix the problem and load again: the next one, if any, is reported then.

## Common problems

Each message below is real output for the mistake on its left, after the folder path.

| Mistake | Message | Fix |
|---|---|---|
| metric times in seconds | `metrics.csv:2: timestamp_ms 1767225600 is outside the recording window in meta.json` | multiply by 1000: `timestamp_ms` is in milliseconds |
| span times in microseconds | `traces.jsonl:1: start_ns 1767225600023696 is outside the recording window in meta.json` | multiply by 1000: `start_ns` and `end_ns` are in nanoseconds |
| span times as text | `traces.jsonl:1: start_ns must be an integer, got '2026-01-01T00:00:00.023Z'` | convert to Unix nanoseconds |
| OpenTelemetry status names | `traces.jsonl:1: status must be 'ok' or 'error', got 'OK'` (or `'unset'`) | `"error"` for ERROR, `"ok"` for everything else |
| a span begun before the window | `traces.jsonl:1: start_ns 1767225599023696455 is outside the recording window in meta.json` | drop spans that start outside `[start_ns, end_ns)` |
| a span that ends before it starts | `traces.jsonl:1: end_ns (1767225600000000000) is before start_ns (1767225600023696455)` | check the clock source; drop the span |
| no span name | `traces.jsonl:1: missing required field 'name'` | write the operation name, or `""` |
| wrong CSV header | `metrics.csv:1: header must be 'timestamp_ms,service,metric,value', got 'time,service,metric,value'` | use exactly that header |
| the same sample twice | `metrics.csv:4: duplicate sample for auth error_rate (first on line 3)` | aggregate the query by service, or drop repeats |
| `NaN` for "no requests" | `metrics.csv:2: value must be finite, got nan` | leave the row out: no requests means no latency or error rate |
| an empty value | `metrics.csv:2: value must be a number, got ''` | leave the row out |
| missing setting | `meta.json: missing required field 'metric_interval_s'` | add it: seconds per metric point |
| number written as text | `meta.json: metric_interval_s must be a number, got '1'` | write `1`, not `"1"` |
| no traces file | `traces.jsonl: required file is missing` | create it; it may be empty |

## Things that load but limit the analysis

- **An empty `traces.jsonl`** loads, and Explain still flags anomalies, but without spans it has
  no call graph and cannot tell a cause from its victims. Record traces.
- **Services named differently** in metrics and traces (`payments-db` and `payments_db`) are two
  services to Tracehound. Use the same names.
- **Missing latency points** for intervals without requests are expected and fine.
