# Rolling averages simplified — 0.4.1

The owner clarified the intended rule: average any valid readings from the past
15 minutes. The earlier 12-sample/12-minute requirements and two-minute freshness
availability gate were unnecessary and could hide useful averages indefinitely
when the cloud updates slowly or repeats cached snapshots.

All distinct valid observation timestamps within the trailing 900 seconds now
contribute. One reading is enough, including zero. Missing/invalid readings are
excluded, cached duplicates count once, and gaps are never filled. Minute buckets,
minimum spans, warm-up delays and coverage percentages have been removed. Valid
out-of-order readings count. A 30-second clock-skew tolerance is consistent with
the latest-reading sensors. Old samples expire normally; only an empty window
makes a configured rolling entity unavailable.

Sample count, span, age and oldest/newest observation timestamps remain available
for the owner's automation to decide whether its data requirements are met.
The local expiry timer still works without cloud requests. Restart clears history
and the first subsequent valid observation immediately produces a mean.

95 offline tests pass, including one-reading means, real zero, duplicates,
out-of-order observations, small clock skew, gaps and samples older than two
minutes that still belong to the window. No live account requests, battery actions
or GitHub publication were performed. The original installed sensor attributes
were not supplied, so its precise failure condition is not independently captured.
