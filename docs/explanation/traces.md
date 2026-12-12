# Signals from traces

Traces add what metrics cannot: each service's own time, and where each failure began. They
also bring problems metrics do not have: clocks that disagree, and services that send no spans.

## Self time and where failures begin

Spans are linked to their parents (same trace, matching span ID), which gives three facts per
span, in `tracehound.graph`:

| Fact | Definition | Why it matters |
|---|---|---|
| **Self time** | the span's duration minus the time covered by its child spans (children moved onto the span's clock, see [clock skew](#clock-skew); clipped to the span; parallel children counted once) | it rises only in the service that got slower, never in its callers |
| **Why it failed** | `CALLEE_ERROR` if a child span failed; else `CALLEE_TIMEOUT` if a child was still running when it ended (it gave up waiting); else `OWN` | a failure that began here vs. one passed up from a callee |
| **Culprit** | for the first two, the child span responsible | which callee to follow |

**Self time is a detected signal.** Each service's spans form one series, one point per span.
A span is one request, so its noise follows the shape of the latency distribution, which is
often skewed or bimodal (cache hits and misses). Median/MAD z-scores of such data do not average
to zero, and on simulated noise they raised false alarms in up to 24% of bimodal series. So each
span's self time becomes a **normal score**: its rank among the baseline spans, mapped to a
normal quantile. Under no change these scores are standard normal *whatever the shape*. In
4,000 noise series each of Gaussian, heavy-tailed (Student t, 3 degrees of freedom), bimodal and
discrete data, at 150 to 10,000 points, none raised an alarm. The scan and the threshold of 7
then apply unchanged. Once a shift passes, its start and end are re-estimated by maximum
likelihood (the stretch with the largest `sum(z) / sqrt(L)`), because the threshold's baseline
term makes a very long shift look densest in its middle. On dev seeds this moved the median
saturation onset from +118 s to +79 s and the 90th percentile of the regression onset error from
7.8 s to 3.7 s, with the same detections. Because the scores are ranks, a trace anomaly's `shift`
tops out near 3 sigma; compare `observed` with `baseline` instead.

**Failures are attributed, not detected.** Error rates are already detected in metrics, which
count every request. Scanning per-span errors was tried and rejected. Errors are 0/1 events, and
a chance cluster of four errors among five spans passed the threshold in 1.1% of noise series at
a 3% background error rate. Grouping errors 10 spans at a time still gave 0.5%. Traces instead say
*where* errors began, which Localize reports as evidence. For example, in the latency fault of
[the pipeline walkthrough](../user-guide/pipeline-in-python.md), 475 of cart's 478 failures were `CALLEE_TIMEOUT` with payments-db as the culprit.

## Messy traces: clock skew and untraced services

### Clock skew

Each service stamps its spans with its own host's clock. When clocks disagree, a child span seems
to start before its parent or end after it, and self time clips the part outside, padding the
parent's self time. In one dev run, cart's normal self time read 33.9 ms instead of 6.0 ms, which
hid a 30% slowdown. For each pair of caller and callee services, every call bounds the callee's
clock offset: a callee cannot start before its caller, and a caller that succeeded waited for
its callee to finish (a caller that failed may have given up, so it sets no bound). If an offset
of 0 fits every call, nothing moves. Otherwise children are compared with their parents after
moving them by the smallest offset that fits (`SpanTree.clock_shift_ns`); if no single offset
fits, the pair is left as recorded.

That is enough for a caller with one kind of callee: anywhere inside its parent, one child covers
the same time. A caller of several services also needs its calls placed right against each
other, or they overlap on its clock and pad its self time. Skew moves every span of a callee by
the same amount, so it cancels out of any relation between two sibling calls that is steady from
call to call: for calls made one after another, the gap from one call's end to the next call's
start; for calls made at the same time, the difference between their starts. If one of these is
clearly the steadiest (it varies at most half as much as the next, over at least 10 parent
spans), it constrains the two offsets: calls made in turn must not overlap, and calls made
together start together. Offsets that break a constraint are moved as little as possible. Calls
made in a varying order give no constraint, and each callee keeps the offset fitted to it alone.

Measured on 10 dev seeds against the same runs without skew: spans whose self time is off by more
than 0.01 ms, out of about 165,000 per setting.

| Clocks apart (sd) | Calls in turn: callees fitted alone → with siblings | Calls in parallel: alone → with siblings |
|---|---|---|
| 10 ms | 32,599 → 2 | 10,669 → 74 |
| 30 ms | 35,559 → 3 | 7,564 → 74 |
| 100 ms | 35,556 → 10 | 7,574 → 84 |

checkout calls cart, then payments: its median self-time error at 30 ms fell from 24.4 ms to 0.
The spans still off are calls at the very end of the recording, which fall outside it in one run
only, and callers that failed early: a failed caller sets no bound, so its calls can still be
placed a little off together. Where failures began is right too. In one incident with skew,
parallel calls, queueing and an untraced cause, 238 and 75 of 315 failed requests began at the
two top suspects without skew. With callees fitted alone, skew moved 4 of them (234 and 79);
with siblings, none.

### Untraced services

A service that reports metrics but no spans has no edges in a call graph built from traces, so
the walk could never reach it, and its callers, whose spans now include its time, kept the
blame. Its **callees** are known: spans that name a parent span that was never recorded
(*orphans*; at least 10, because a trace cut at the start of the recording leaves a few). Its
**callers** are not. Timing cannot place them, because with parallel calls other calls of the
same request overlap it. Metrics cannot either: on dev seeds a true caller's self time
correlated with the untraced service's latency (median rank correlation 0.15) no better than
unrelated services' did (95th percentile 0.16 to 0.21). So every traced service that it does
not itself call (directly or through others) may be a caller, and the walk follows such an edge
only for the time both were anomalous. Leaving its own callees out matters: letting them "call"
it let blame circle back from them, and with every realism knob on, dev Top-1 fell from 148 to
135 of 160.


> **Vocabulary.** Tracehound uses *caller*, *callee*, *victim* and *root cause*. It avoids
> "upstream" and "downstream", which mean opposite things in call order and in fault order:
> payments-db is *downstream* of cart in call order (cart calls it) but *upstream* in fault
> order (its failure flows to cart).
