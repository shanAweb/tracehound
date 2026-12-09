# Roadmap

Tracehound is built in small, tested steps. This is what exists today and what comes next.

| Step | What | Done when | Status |
|---|---|---|---|
| 1 | Project skeleton, tooling, CI, format spec | Installs; lint, types and tests pass | ✅ done |
| 2a | Simulator: healthy traffic | Same seed -> byte-identical folder, also across processes | ✅ done |
| 2b | Simulator: fault injection | 4 fault types; faults spread to callers; ground truth written | ✅ done |
| 3a | Ingest | Simulator output round-trips exactly; every format rule rejects bad input with file and line | ✅ done |
| 3b | Detect | Detector recall, false-alarm rate and onset error measured against ground truth | ✅ done |
| 4a | Graph + trace signals | Call graph recovered exactly; self time detected with no extra false alarms; failure origin traced | ✅ done |
| 4b | Correlate + Localize | Top-1/Top-3/MRR with intervals on held-out seeds; baselines and ablations on dev seeds | ✅ done |
| 4c | Simulator realism | Clock skew, parallel calls, untraced services, caller queueing, unrelated anomalies; accuracy per knob | ✅ done |
| 4d | Engine hardening | Fixes chosen on dev seeds for skew, transients, untraced causes and queueing; accuracy per knob re-measured on held-out seeds | ✅ done |
| 5 | Explain report | Golden-file tests; identical bytes across processes | ✅ done |
| 6 | Guard | Recall >= 0.90 and FPR <= 0.05 on held-out seeds | ✅ done |
| 7 | Benchmark + scoreboard | `results.json` generates every number in these docs | ⏳ next |
| v1 | Watch mode | Lead time reported alongside false-alarm rate | later |

## Out of scope for v0

Left out on purpose, so the core ships first:

- **Watch mode**: live alerting needs careful false-alarm work. It comes in v1, once the core is proven.
- **Log parsing**: metrics and traces are enough to prove the approach.
- **Live agents, collectors and storage backends**: Tracehound stays offline, working on recorded data.
- **A UI**: the text and JSON report is the interface.
