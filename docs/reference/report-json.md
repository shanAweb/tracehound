# Explain report JSON

`report.to_json()` (or `tracehound explain FOLDER --json FILE`) writes everything the text report
summarizes. Keys are sorted, numbers are rounded (4 decimals; evidence and shift 2), and the file
ends with a newline, so the same input always gives the same bytes. The layout is versioned:
`"format": "tracehound.report"`, `"version": 1`.

## Top level

| Key | Type | What it holds |
|---|---|---|
| `format`, `version` | string, integer | `"tracehound.report"` and `1` |
| `incident` | object | what was recorded ([below](#incident)) |
| `verdict` | object | whether there is an incident at all ([below](#verdict)) |
| `episodes` | list | groups of overlapping anomalies, in time order ([below](#episodes)) |
| `causes` | list | every hypothesis, best first ([below](#causes)) |
| `graph` | object | `edges`: recorded calls as `[caller, callee, calls]`; `untraced_edges`: `[caller, callee]` pairs assumed for services without spans |
| `detection` | object | `baseline_end` (a time), `signals_checked`, `skipped` (`[service, signal]` pairs with too little baseline), and `config` (the [detector settings](settings.md#detection)) |

Every time is an object `{"time": "2026-01-01T00:03:59.185Z", "s": 239.185}`: ISO 8601 UTC with
milliseconds, and seconds since the recording began.

## `incident`

| Key | Meaning |
|---|---|
| `path` | the incident folder, as given (`null` for an incident built in memory) |
| `start`, `end` | the recording window |
| `metric_interval_s` | seconds per metric point |
| `services` | every service seen in metrics or traces |
| `metric_series`, `spans` | how many of each were read |
| `untraced` | services with metrics but no spans |

## `verdict`

| Key | Meaning |
|---|---|
| `status` | `"incident"`, `"weak"` (only what chance often produces) or `"none"` (nothing to blame) |
| `summary` | one sentence, as in the text report |
| `reasons` | the facts behind it, one string each |

See [Is it an incident at all?](../explanation/verdict.md) for the rule.

## `episodes`

| Key | Meaning |
|---|---|
| `index` | 0-based; causes refer to it in `episode` |
| `start`, `end` | the episode's window |
| `share` | the episode's share of all the blame (shares sum to 1) |
| `services` | every service with an anomaly in it, traffic drops included |
| `suspects` | the services that can be blamed, in rank order |
| `anomalies` | how many anomalies it holds |
| `could_be_chance` | brief and borderline: what a healthy system shows now and then |

## `causes`

One entry per hypothesis, in rank order.

| Key | Meaning |
|---|---|
| `rank`, `service`, `score` | position, service, and its share of the blame (all scores sum to 1) |
| `role` | `"root cause"`, `"likely victim"` or `"suspect"` |
| `victim_of` | higher-ranked services in the same episode that explain this one |
| `episode` | the episode's `index` |
| `traced` | `false` for a service without spans |
| `onset`, `earliest_in_episode` | when its first anomaly began, and whether that was the episode's first |
| `victims`, `other_suspects` | the anomalous callers it explains, out of how many other suspects in its episode |
| `starved` | services whose traffic dropped because of it |
| `failed_requests` | `began_here` and `in_episode`: failed requests in the recorded traces, by where the failure began |
| `anomalies` | its anomalies, strongest first ([below](#anomalies)) |

## `anomalies`

| Key | Meaning |
|---|---|
| `signal`, `direction` | e.g. `"latency_p95_ms"`, `"up"` |
| `source` | `"metrics"` or `"traces"` (self time) |
| `traffic_drop` | `true` for a drop in throughput: a sign of starvation, never blamed on the service itself |
| `onset`, `end`, `resolution_s` | when it began and ended, and how precisely the start is known |
| `baseline`, `observed` | the normal level, and the median during the anomaly, in the signal's unit |
| `shift_sigma` | how far it moved, in noise units |
| `evidence` | the scan statistic that passed the threshold of 7 |

## Example

The first cause of the incident in [Explain an incident](../user-guide/explain.md), with one of
its five anomalies:

```json
{
  "anomalies": [
    {
      "baseline": 39.7519,
      "direction": "up",
      "end": {"s": 600.0, "time": "2026-01-01T00:10:00.000Z"},
      "evidence": 44.22,
      "observed": 881.3198,
      "onset": {"s": 239.185, "time": "2026-01-01T00:03:59.185Z"},
      "resolution_s": 2.024,
      "shift_sigma": 3.12,
      "signal": "self_time_ms",
      "source": "traces",
      "traffic_drop": false
    }
  ],
  "earliest_in_episode": true,
  "episode": 0,
  "failed_requests": {"began_here": 479, "in_episode": 486},
  "onset": {"s": 239.185, "time": "2026-01-01T00:03:59.185Z"},
  "other_suspects": 4,
  "rank": 1,
  "role": "root cause",
  "score": 0.8091,
  "service": "payments-db",
  "starved": [],
  "traced": true,
  "victim_of": [],
  "victims": ["cart", "checkout", "frontend", "payments"]
}
```

(The real file puts each value on its own line; it is shortened here.)

## Same input, same bytes

Five incidents (a clean cascade, two episodes, messy telemetry with an untraced root cause, a
chance burst, a quiet run) are kept as golden text and JSON files and compared byte for byte in
CI, on Linux and macOS with Python 3.12 to 3.14. Three processes with different hash seeds write
identical bytes. Times are computed with integers and numbers are rounded before they are
written, never formatted from raw floats.
