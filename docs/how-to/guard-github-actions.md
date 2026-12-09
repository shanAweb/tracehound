# Run Guard in GitHub Actions

Fail a pull request when it makes the service measurably slower or less reliable, and name the
service to look at. This guide sets up one job that records baseline runs of the target branch
and a candidate run of the pull request on the same machine, then runs `tracehound guard`.

## What you provide: a script that records one run

Guard compares [incident folders](../reference/incident-format.md), one per load-test run.
Write a script that starts your system, sends it a fixed load, and saves the run's telemetry as
a folder. A sketch, `perf/record.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
out="$1"
docker compose up -d --wait
start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
k6 run --duration 10m --vus 20 perf/load.js
end=$(date -u +%Y-%m-%dT%H:%M:%SZ)
perf/export.sh "$start" "$end" exports/
python perf/otel_to_incident.py --traces exports/traces.jsonl --metrics exports/prometheus/ \
  --start "$start" --end "$end" --step 15 --out "$out"
docker compose down
```

Any load tool works. `perf/export.sh` stands for however you collect the run's traces and
metrics; [Convert OpenTelemetry traces and Prometheus metrics](convert-otel-prometheus.md) shows
one way, with the `otel_to_incident.py` script. Keep every run identical: the same load, length,
data and machine type ([record good baseline runs](baseline-runs.md)).

## The workflow

`.github/workflows/performance.yml`:

```yaml
name: Performance

on:
  pull_request:

permissions:
  contents: read

jobs:
  guard:
    runs-on: ubuntu-latest
    timeout-minutes: 90
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0

      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"

      - run: pip install --pre tracehound

      - name: Record 3 baseline runs of the target branch
        run: |
          git checkout ${{ github.event.pull_request.base.sha }}
          for i in 1 2 3; do perf/record.sh "runs/baseline/run$i"; done

      - name: Record the pull request
        run: |
          git checkout ${{ github.event.pull_request.head.sha }}
          perf/record.sh runs/candidate

      - name: Guard
        run: |
          set +e
          tracehound guard runs/candidate runs/baseline --json guard.json > guard.txt
          status=$?
          cat guard.txt
          { echo '```text'; cat guard.txt; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
          exit $status

      - uses: actions/upload-artifact@v7
        if: always()
        with:
          name: guard
          path: |
            guard.txt
            guard.json
            runs/
```

How it behaves:
- **Exit status** of `tracehound guard`: 0 when no service is measurably worse, 1 on a
  regression, 2 when there are fewer than 3 baseline runs. Anything but 0 fails the job.
- **The job summary** shows the text result on the run's page, so nobody needs to open the
  logs; `guard.json` and the run folders are kept as an artifact for a closer look
  ([investigate a Guard failure](investigate-guard-failure.md)).
- **Both sides run in the same job**, on the same machine, minutes apart. Runs from different
  machines or days differ by more than a small regression, which would fail clean pull requests.
  The cost is four load tests per pull request; with 10-minute runs, about 45 minutes.

## Accept a regression on purpose

Some changes are worth being slower. Skip the job with a label:

```yaml
jobs:
  guard:
    if: ${{ !contains(github.event.pull_request.labels.*.name, 'performance-accepted') }}
```

Once the change is merged, the target branch is the new baseline, so later pull requests are
compared with it.

## Save time

- **Run it where it matters**: add `paths:` to `on.pull_request` to skip changes to docs or
  tests.
- **Shorter runs** save time but give each median fewer points. All of Guard's accuracy numbers
  come from 10-minute runs; shorter ones were not measured.
- **Five baseline runs** instead of three cost two more load tests and removed the remaining
  false positives on the benchmark ([baseline runs](baseline-runs.md)).
