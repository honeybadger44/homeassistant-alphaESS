# Phase-net grid source 0.5.0 — 20 December 2026

Owner requests summing all phases, then using positive/negative thresholds for
grid import/export. This is net grid exchange, not independent household use.

The live master API samples showed phase sums exactly matching pgrid: -3759 +
359 + 3410 = 10 W import; -3746 + 346 + 3392 = -8 W export. Follower meter values
were all zero. No arithmetic can turn those particular samples into kilowatts
of whole-site net export. Per-phase export is a different measurement.

Implementation adds a read-only master GridCoordinator, using getLastPowerData
every nominal minute through the existing >=15-second serialized API gate.
All three valid phase values are required; their signed sum feeds the existing
latest net/import/export entities and both grid rolling sensors. No follower
addition, sign guess, missing-value zero, or portal source fallback. Per-phase
values and reported-pgrid difference are sensor attributes and diagnostics.

The endpoint has no observation time, so grid samples are labelled retrieval-time
poll snapshots. Backend cache duplication cannot be detected; stable repeated
values must not be discarded by value. Failures add no samples. Portal battery
rolling history continues using its own observation timestamps, independently.
Daily counters and native dispatch remain unchanged. Existing IDs are preserved.

A household balance additionally needs independently measured SolaX generation
and compatible battery flow. Raw preal inverter AC values and battery DC values
need not agree exactly because of measurement boundaries and losses. Do not use
the invalid AlphaESS load residual to infer the same missing grid flow.

102 offline tests pass, including the actual phase examples, invalid/missing
phases, master-only requests, correct sensor/rolling routing, independent portal
readings and source-labelled retrieval times. A fresh review found no important
defects. No additional live requests or control commands were sent during this
implementation. The earlier authorised read-only samples motivated the tests.
