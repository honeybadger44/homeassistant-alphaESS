# Native portal control 0.3.0

Owner requested enabled portal control and removal of legacy status on 18 December
2026. Existing OpenAPI telemetry, assignments, credentials and entity IDs remain.

## Implemented

- Removed schedule controller, journal module/loader, periodic-window builder,
  OpenAPI schedule endpoints and their obsolete tests. Startup clears the old
  repair notice without reading/deleting journals or changing the battery.
- Native immediate Charge/Discharge sends strategy, power W, duration minutes and
  targetSoc. Stop sends Standby. The same validated home covers master/follower.
- Whole-minute inputs, five-minute new-install default, existing saved values
  retained. Local software guards: 1–5000 W, 1–720 minutes, SOC 10–100%.
- Control Status is driven by fresh portal observations. Dispatch metadata and
  observed battery W remain distinct evidence. HTTP acceptance alone is not
  confirmation. Old pre-command samples cannot confirm start or Stop.
- A single operation lock serializes commands. Ambiguous POSTs are not retried.
  Minimal new intent lives in HA config-entry data for observation after restart;
  no command is replayed and no settings/mode restoration calls are guessed.
- Poll every minute during pending/active dispatch, five minutes idle. A user
  action requests bounded preflight/verification reads within transport pacing
  and vendor cooldown. An overdue dispatch is reported, never falsely completed.
- Optional mode-read outages do not discard fresh dispatch status needed for
  explicit Stop. Authentication/rate-limit failures are still respected.
- Buttons and Control Status subscribe to portal updates independently of official
  API availability. Local input changes only update HA options.

## Review and verification

Fresh independent review identified the button subscription and optional-mode
failure issues. Regression tests reproduce them and pass after the fixes. The
suite contains 80 offline tests after removing obsolete schedule tests, including
payloads, empty responses, validation, stale data, timeouts, Stop, expiry reporting,
mode changes, restart observation, redaction and retained telemetry.

No real credentials, account requests, battery commands, network reconfiguration
or GitHub publication were used during development. Owner installation feedback
must establish actual duration/SOC termination and normal-mode behaviour. These
are native requests, not a guaranteed HA timer during cloud or host outages.

See README for upgrade and deliberately invoked small commissioning examples.
