# Whole-home telemetry 0.3.1

Owner correction, 18 December 2026: use already aggregated site readings rather
than calculating power and SOC from separate inverter responses.

Live SOC and battery/grid/home/solar power now map directly from the validated
portal whole-home real-status response to the existing entities. Site data is
polled once per minute and shared by the entities and controller. There is no
power sum, power average, SOC average, reconstructed household load or silent
per-inverter fallback. Old site observations are unavailable as live entities.

Only configured installed capacity is added once. Official API daily counters
retain their previous master/default or explicit independent-sum selection and
poll every 15 minutes; their site scope is not newly established. Individual
getLastPowerData reads and their live aggregation were removed.

The owner's installation cannot observe all solar/household use. Negative Home
Power is unavailable and raw site data remains diagnostic evidence. Vendor zero
does not establish physical zero household consumption. Battery power is actual
net flow and cannot recover gross solar or household consumption independently.

The screenshots do not establish which raw OpenAPI inverter response was already
aggregated or how much polling-time variation contributed to their difference.
This change removes that ambiguous aggregation rather than applying a guessed
average or scale factor. It preserves entity IDs, counters and control behaviour.

## Owner-reported control observation

The owner reports an ongoing 15-minute 3 kW charge request worked: previously
approximately 1.5 kW excess solar charged the battery, and after the request
approximately 1.5 kW additionally came from grid. This is consistent with a
battery-side 3 kW charge setting, not an extra 3 kW grid-import request. Numbers
are approximate user observations, not a synchronized developer capture or a
universal hardware guarantee. Natural expiry and normal-mode continuation are
still pending confirmation; no additional live test was run by the developer.

82 offline tests pass, including direct mapping, missing/stale site data,
negative-load quality, retained daily counters and existing portal controls.
