# How-to guides

Step-by-step answers to practical questions. Each guide assumes you know the basics from
[getting started](../getting-started/index.md); its examples run in CI, so their output is real.

## Get your data in

- [Convert OpenTelemetry traces and Prometheus metrics](convert-otel-prometheus.md): a complete script, from Collector and Prometheus exports to an incident folder.
- [Choose the recording window](choose-window.md): what to record so the baseline is normal.
- [Check an incident folder and fix format errors](check-a-folder.md): every common error message and its fix.

## Investigate incidents

- [Investigate an incident](investigate-incident.md): from the verdict to where to start, and what to do when the verdict is weak or no incident.
- [Use the report in scripts, jq and tickets](use-report-json.md): Python objects, the JSON file, jq one-liners, a ticket summary.
- [Tune detection](tune-detection.md): the threshold, metrics only, the baseline, and what each costs.

## Guard releases

- [Run Guard in GitHub Actions](guard-github-actions.md): a complete workflow that fails a pull request on a regression.
- [Record good baseline runs](baseline-runs.md): how many, under which conditions, and how to check them.
- [Investigate a Guard failure](investigate-guard-failure.md): what got worse, where, and whether to trust it.

## Test and measure

- [Test Tracehound on a model of your system](simulate-your-system.md): describe your services, plant faults, see what it finds.
- [Reproduce the benchmarks](reproduce-benchmarks.md): the commands behind every accuracy number.

Stuck? See [troubleshooting and FAQ](faq.md).

```{toctree}
:hidden:

convert-otel-prometheus
choose-window
check-a-folder
investigate-incident
use-report-json
tune-detection
guard-github-actions
baseline-runs
investigate-guard-failure
simulate-your-system
reproduce-benchmarks
faq
```
