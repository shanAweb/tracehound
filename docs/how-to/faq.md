# Troubleshooting and FAQ

## Installing and running

**pip cannot find Tracehound, or installs nothing new.** Tracehound is a pre-release, so ask for
it explicitly: `pip install --pre tracehound`. It needs Python 3.12 or newer; on an older Python,
pip finds no version it can install.

**`tracehound: command not found`.** The command is installed into the environment's `bin`
folder. Activate the virtual environment, or run `python -m tracehound`, which is the same
command.

**`IncidentFormatError`.** The folder breaks a rule of the format; the message names the file,
line and reason. See [check an incident folder](check-a-folder.md) for the common ones and their
fixes.

## The results

**The verdict is "no incident", but something broke.** Most often the recording starts after
the trouble began, so the baseline already contains it. See
[no incident](investigate-incident.md#no-incident-but-you-know-something-broke).

**The top cause looks wrong.** Check for untraced services, mismatched service names, and a
cause outside the recorded services ([the top cause looks
wrong](investigate-incident.md#the-top-cause-looks-wrong)).

**What does the score mean?** Each cause's share of the blame; all scores in a report sum to 1.
It is not a probability: 0.81 means "most of the evidence points here", not "81% likely".

**Will I get the same result twice?** Yes. The same folder gives a byte-identical report; CI
checks this on Linux and macOS with Python 3.12 to 3.14.

**Why is the cause sometimes not the earliest service?** Onsets are only as precise as the
data (the metric interval, or the gap between two spans), so a cause can appear to start with
or just after a victim. Explain ranks by evidence, duration and position in the call graph, not
by time alone ([how a root cause is
ranked](../explanation/ranking.md)).

## Data

**Do I need traces?** Yes, for the ranking. The call graph comes from spans; without them,
Tracehound sees anomalies but cannot tell a cause from its victims. On the incident in these
docs with its spans removed, it ranks cart first instead of payments-db. With traces and no
metrics at all, it still ranks payments-db first.

**Which metrics do I need?** None is required. The standard ones (latency percentiles, error
rate, throughput, utilization) have a known bad direction; any other metric is checked for
changes either way ([format](../reference/incident-format.md)).

**How much tracing?** The benchmarks keep 10% of requests. Less leaves fewer spans per second to
measure each service's own time and fewer failed requests to trace back.

**Are logs used?** No. Metrics and traces only.

**How large an incident can it handle?** An incident with 16,000 spans and 48 metric series
loads in about 0.2 s and is explained in under 0.1 s on a laptop. Much larger inputs have not
been measured; the memory needed grows with the number of spans.

**Does it send data anywhere?** No. Tracehound runs in your Python process, offline, with no
model download, no API key and no network access. Its only dependencies are numpy, scipy and
networkx.

## Guard

**`tracehound guard` exits with status 2.** There are fewer than 3 baseline runs. Pass a folder
whose subfolders are the runs, or the run folders themselves.

**Clean pull requests fail.** The baseline and candidate were probably recorded under different
conditions: another machine, another time, other data. Record them in the same job
([record good baseline runs](baseline-runs.md)).

**Can I make Guard more or less strict?** `th.guard(candidate, baseline, alpha=0.01)` lowers the
chance of failing a run that is no worse than its baseline. The minimum changes (+5% latency,
+1 point error rate, ...) are fixed in this version.

## The project

**Is it ready for production use?** It is a pre-release (0.1.0 alpha). Both modes are measured,
on a simulator; read the [known limitations](../explanation/limitations.md) before relying on
it.

**Can it alert on live data?** Not yet. A watch mode for live telemetry is planned for a later
version ([roadmap](../release-notes/roadmap.md)).

**Where do I report a problem?** On [GitHub issues](https://github.com/shanAweb/tracehound/issues).
Include the Tracehound version (`tracehound --version`) and, if you can share it, the incident
folder or the JSON report.
