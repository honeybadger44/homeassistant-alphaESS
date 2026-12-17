# Rolling decision sensors 0.4.0

Owner requested built-in directional grid power and 15-minute rolling means on
18 December 2026. Dispatch stays independent of the averaging window: current
commands already accept whole-minute durations; a seven-minute regression test
checks there is no snapping. Saved Duration values are not reset during upgrade.

Add two latest positive-direction grid sensors and three numeric rolling means:
net battery, grid import and grid export. Preserve existing entity IDs, power
signs, API polling, command behaviour and daily energy counters. No new cloud
requests or credentials are needed.

Rolling history uses actual vendor observation times, one newest distinct valid
sample per UTC minute, strictly within the preceding 900 seconds. Duplicate,
out-of-order, future and invalid observations do not add confidence. Missing
observations never become zero; measured zero remains valid. Split grid direction
before aggregation. Arithmetic sample means become available at 12 samples,
720-second span and newest age at most 120 seconds. Report count, sample coverage,
span, age and readiness. Minute-aligned sliding windows may intersect 16 buckets;
count/15 coverage caps at 100% and is not continuous-time coverage.

Keep history in memory and warm up after restart. A local state timer marks stale
means unavailable during network backoff without extra HTTP requests. No estimated
energy/billing counters are added. Foreign SolaX entity selection and calculated
house consumption are separate future configuration work, not silently inferred.

The user's SolaX AC generation can support a household balance with signed grid
and battery flows if measurement boundaries, all-PV coverage, timing and losses
are accounted for. Existing AlphaESS home/solar readings remain limited by metering.

Fresh independent review found no important calculation/integration issues; its
minute-boundary caveat is documented. 93 offline tests pass, including gaps,
duplicates, zeroes, per-metric missing data, direction splitting, stale expiry,
restart warm-up, local timer cleanup and whole-minute commands. No live requests,
battery actions, foreign integrations or remote settings were changed.
