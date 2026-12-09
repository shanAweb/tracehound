# Use the report in scripts, jq and tickets

Explain and Guard both write JSON with a stable, versioned layout: sorted keys, rounded numbers,
and the same bytes for the same input. Every field is described in the
[Explain report JSON](../reference/report-json.md) and [Guard result JSON](../reference/guard-json.md)
references.

## In Python, use the objects

Inside Python there is no need for the JSON: the `Report` holds the same facts.

```python
import tracehound as th

report = th.explain("incidents/payments_latency/")
print(report.verdict.status)
for cause in report.causes[:3]:
    print(cause.rank, cause.service, cause.role, round(cause.hypothesis.score, 2))
```

```{code-block} text
:caption: Output

incident
1 payments-db root cause 0.81
2 cart likely victim 0.06
3 checkout likely victim 0.06
```

## Read the JSON file

Write it once with `report.to_json(path)` or `tracehound explain FOLDER --json FILE`, then read
it anywhere:

```python
import json

report.to_json("report.json")
with open("report.json", encoding="utf-8") as f:
    data = json.load(f)

top = data["causes"][0]
print(data["verdict"]["summary"])
print(top["service"], top["onset"]["time"], len(top["anomalies"]), "anomalies")
for anomaly in top["anomalies"][:2]:
    print(f"  {anomaly['signal']}: {anomaly['baseline']} -> {anomaly['observed']}")
```

```{code-block} text
:caption: Output

payments-db is the most likely root cause (score 0.81)
payments-db 2026-01-01T00:03:59.185Z 6 anomalies
  self_time_ms: 39.7519 -> 881.3198
  latency_p95_ms: 57.4823 -> 1249.9899
```

## With jq

```bash
jq -r '.verdict.status' report.json
jq -r '.causes[] | select(.role == "root cause") | .service' report.json
jq -r '.causes[:3][] | "\(.rank) \(.service) \(.score) \(.role)"' report.json
```

```{code-block} text
:caption: Output (from the report above)

incident
payments-db
1 payments-db 0.8091 root cause
2 cart 0.0644 likely victim
3 checkout 0.059 likely victim
```

For a Guard result:

```bash
jq '.ok' guard.json
jq -r '.suspects[0].service' guard.json
jq -r '.checks[] | select(.regressed) | "\(.service) \(.signal) \(.change)"' guard.json
```

`change` is relative for latency, self time and throughput (`0.2593` = 26% worse) and absolute
for error rate and utilization (`0.01` = one percentage point).

## Write a ticket or a chat message

A short summary for an incident ticket, from the JSON:

```python
def summary(data: dict) -> str:
    lines = [f"Tracehound: {data['verdict']['summary']}"]
    for cause in data["causes"][:3]:
        lines.append(
            f"- {cause['service']}: {cause['role']}, score {cause['score']:.2f}, "
            f"from {cause['onset']['time']}"
        )
    return "\n".join(lines)


print(summary(data))
```

```{code-block} text
:caption: Output

Tracehound: payments-db is the most likely root cause (score 0.81)
- payments-db: root cause, score 0.81, from 2026-01-01T00:03:59.185Z
- cart: likely victim, score 0.06, from 2026-01-01T00:04:00.000Z
- checkout: likely victim, score 0.06, from 2026-01-01T00:04:00.000Z
```

Attach the full text report (`report.to_text()`) or the JSON file for the evidence. Check the
verdict before acting on causes: with `weak` evidence the causes are leads, not findings
([investigate an incident](investigate-incident.md)).

## Keep reports comparable

The layout carries `"format"` and `"version"`. A script that stores reports should check them,
so a future layout change is noticed rather than misread:

```python
assert data["format"] == "tracehound.report" and data["version"] == 1
```
