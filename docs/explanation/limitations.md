# Known limitations

Each item below was measured and none was tuned away, except one design trade-off, marked as
such. Each links to the full analysis.

## Explain

- **Small regressions under queueing.** When requests wait in queues, the wait sits inside the
  spans and widens the spread of self time, so a +30% slowdown of a service's own work can stay
  under the detection threshold. With every realism effect on, 4 of 160 test incidents were never
  flagged: all were +30% regressions, hidden by queue noise or by an untraced service
  ([accuracy per realism setting](realism.md)).
- **Untraced services blur regressions.** A service without spans shows its own regression only
  in metrics, and an untraced callee's time hides inside its caller's self time
  ([signals from traces](traces.md#untraced-services)).
- **Larger clock skew, for a service that calls several others one after another.** Each callee's
  clock offset is estimated on its own, so with clocks 30 or 100 ms apart the remaining misses on
  dev runs are regressions in such a service ([clock skew](traces.md#clock-skew)).
- **Healthy runs under queueing are sometimes called an incident.** 4 of 900 healthy test runs:
  a burst just over the verdict's limit, and slight tail-latency rises lasting 44 and 47 s
  ([Is it an incident at all?](verdict.md)).
- **Design trade-off, not measured: a long, mild change elsewhere can outrank a short real
  outage** in the ranking, because a suspect's strength grows with how long it was anomalous
  ([how a root cause is ranked](ranking.md)). The report lists each episode separately, so both
  stay visible.

## Guard

- **Clock skew between load tests.** When every run has its own clock offsets, a service that
  calls several others in turn shows run-to-run noise in its self time: recall 0.91 [0.86, 0.94]
  against the 0.90 target, and 3 false positives in 200 ([how Guard decides](guard-statistics.md)).
  A fix (aligning each call with its sibling calls) is planned.
- **Untraced services cost 7 of 200 regressions**: a 30% slowdown inside an untraced callee's
  caller can show as only 7% to 10%.
- **The every-effect test run is pending**: Guard's numbers with every realism effect on come from
  dev runs only.

## In general

- **Measured on a simulator.** The same author wrote the simulator, its realism effects and the
  engine, and chose every method on this simulator's dev runs. The numbers show robustness to
  these effects; real incident data remains the harder test ([how quality is
  measured](accuracy.md)).
- **Input must be in the incident folder format.** There is no built-in importer yet; a
  conversion script for OpenTelemetry traces and Prometheus metrics is in the
  [how-to guides](../how-to/convert-otel-prometheus.md).
- **Traces are needed for the ranking.** Without spans there is no call graph, and a victim can
  be ranked above the cause ([check a folder](../how-to/check-a-folder.md#things-that-load-but-limit-the-analysis)).
