# Guard result JSON

`result.to_json()` (or `tracehound guard ... --json FILE`) writes every check Guard made, not only
the failed ones. Keys are sorted and numbers rounded, as for the
[Explain report](report-json.md). The layout is versioned: `"format": "tracehound.guard"`,
`"version": 1`.

## Top level

| Key | Type | What it holds |
|---|---|---|
| `format`, `version` | string, integer | `"tracehound.guard"` and `1` |
| `ok` | boolean | `true` when no check regressed: the candidate may ship |
| `candidate` | string | the candidate run's folder |
| `baseline` | list | the baseline runs' folders |
| `settings` | object | `alpha` (the chance a run no worse than its baseline fails), and `min_change`: for each signal, `["relative", 0.05]` or `["absolute", 0.01]` ([settings](settings.md#guard)) |
| `suspects` | list | services with a regression, most likely cause first: `service`, `share` of the blame, and `regressions` as `"service signal"` strings |
| `checks` | list | every check, by service and signal ([below](#checks)) |

## `checks`

| Key | Meaning |
|---|---|
| `service`, `signal` | what was compared, e.g. `"cart"`, `"latency_p50_ms"` |
| `worse_when` | `"up"` or `"down"` (throughput) |
| `baseline` | the value in each baseline run (a median over the run) |
| `candidate` | the candidate's value |
| `change` | how much worse: relative (`0.26` = 26%) for latency, self time and throughput; absolute (`0.01` = one percentage point) for error rate and utilization. Negative is better; `null` if unbounded |
| `t`, `df` | the moderated t statistic and its degrees of freedom (`null` if unbounded) |
| `p`, `p_holm` | one-sided p-value, and corrected for the number of checks |
| `material` | the change is at least the minimum change |
| `regressed` | material **and** `p_holm <= alpha` |

## Example

A failed run, with one of its 56 checks (cart's median latency, 26% worse):

```json
{
  "baseline": ["runs/main/run1", "runs/main/run2", "runs/main/run3"],
  "candidate": "runs/pr_241",
  "checks": [
    {
      "baseline": [46.1489, 46.4231, 46.1913],
      "candidate": 58.2485,
      "change": 0.2593,
      "df": 3.29,
      "material": true,
      "p": 9.63e-07,
      "p_holm": 4.34e-05,
      "regressed": true,
      "service": "cart",
      "signal": "latency_p50_ms",
      "t": 75.58,
      "worse_when": "up"
    }
  ],
  "format": "tracehound.guard",
  "ok": false,
  "suspects": [
    {
      "regressions": ["payments-db self_time_ms", "payments-db latency_p99_ms", "..."],
      "service": "payments-db",
      "share": 0.8365
    }
  ],
  "version": 1
}
```

(Shortened: the real file lists every check and every suspect, and the `settings`.)
