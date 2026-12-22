# AlphaESS System - phase-net grid telemetry 0.5.2

0.5.2 includes the rolling-average timer fix from 0.5.1 and adds local expiry
updates for latest readings. Home/solar readings are labelled AlphaESS-reported,
classified as diagnostics and disabled by default for new installations; existing
enabled entities stay enabled. Historical control attributes now use `last_request_*`.

0.5.1 fixed the rolling-average timer running state updates in a worker thread,
which caused repeated thread-safety warnings and exceptions. Timer updates now
run on HA's event loop. Polling rates and rolling-average calculations are unchanged.

One HA device for your master/follower system. Grid power comes from the master's
three official-API phase measurements, algebraically summed before splitting
import/export. Battery/SOC remain on the portal API; daily counters use OpenAPI.
Charge, discharge and Stop remain native portal one-off actions. Existing login,
assignments, entity IDs and history are preserved.

## Upgrade

1. Back up your configuration. Disable any old charge/discharge automations until
   you have tested the new actions. Check the AlphaESS app for enabled schedules
   from previous tests; this integration does not change or disable them.
2. Update through HACS from the branch/release you publish. Alternatively replace
   only `/config/custom_components/alphaess_system` with the component directory
   from `alphaess-system-0.5.2-manual-install.zip` while HA is stopped. Do not replace
   `/config` or `.storage`. Replacing the component folder removes unused old files.
3. Restart HA and verify **0.5.2**. Keep the existing integration entry. Portal login
   already configured in 0.2.x carries forward; otherwise use its three-dot menu →
   **Reconfigure** to add your portal email/password.
4. The obsolete repair notice is cleared automatically. Old journal files are not
   read, replayed or needed; they have no effect. No battery command runs on upgrade.

For a new installation, add **AlphaESS System**, enter developer AppID/AppSecret,
select master/follower and capacities, then add portal login using Reconfigure.
Each portal connection validates the home containing both configured serials,
including followers nested under the master. No separate follower controls exist.

## Controls

Set the local inputs and use **Start Charge**, **Start Discharge**, or
**Stop Charge or Discharge**. Changing an input never sends a command.

| Input | Meaning |
| --- | --- |
| Charge/Discharge Power | Whole battery W; 1–10000 W pair-level portal command range |
| Duration | 1–720 whole minutes from now; no 15-minute snapping |
| Charge Target SOC | Upper charge cutoff, 10–100% |
| Discharge Target SOC | Lower discharge cutoff, 10–100% |

Limits above are local software guards, not verified hardware/vendor maxima.
The old saved input values carry over; check Duration before your first action.
Discharge power is battery output, not a promised net-grid-export amount.

Developer Tools → Actions supports:

```yaml
action: alphaess_system.charge
data:
  power: 500
  duration: 5
  target_soc: 100
```

This is a real immediate action when you invoke it. Discharge uses
`alphaess_system.discharge` with the same fields and a lower target SOC.
`alphaess_system.stop` takes no power, duration or SOC. `alphaess_system.cancel`
is an alias for Stop, retaining existing automation compatibility. If you have
multiple entries, specify `config_entry_id`.

`alphaess_system.preview` accepts the same inputs plus `action: charge` or
`action: discharge` and returns the exact request without sending it.

Charge/Discharge POST only `strategy`, `power`, `duration`, `targetSoc` to the
matched site's `charge-control`. Stop POSTs only `strategy: Standby`. No working
mode, schedules or follower-specific configuration is written. An existing
dispatch must be stopped before a new start. Stop refuses VPP/other dispatch
sources; it can stop an immediate action you started in the vendor app too.

## Latest and rolling power sensors

Latest cloud snapshots are labelled Latest, rather than instantaneous. Added:

- Grid Import Power (Latest) and Grid Export Power (Latest), each positive W.
- Net Battery Power (15 min Rolling Average).
- Grid Import Power (15 min Rolling Average).
- Grid Export Power (15 min Rolling Average).

Grid direction is split before averaging so import/export do not cancel. These
are power means in W, not energy totals or billing counters. The rule is simple:
average all valid distinct observations in the past 15 minutes. One reading is
enough. Cached copies of the same observation count once. Missing/invalid readings
are excluded, measured zeroes count, and gaps are not filled. There is no minimum
count, warm-up delay, required time span or two-minute freshness gate. A small
30-second clock-skew tolerance matches the latest-reading sensors.

The sensor is unavailable only when it has no valid observations in the window
(or portal monitoring is not configured). Attributes show sample_count, span,
age and observation times so your automation can apply its own requirements.
A local 30-second timer expires old observations without extra cloud requests.
Latest readings also re-check their existing three-minute freshness limit locally
every 30 seconds, so they become unavailable even while polling stalls or backs off.
Grid measurements use retrieval time because OpenAPI supplies no observation time;
this cannot detect an old snapshot served successfully by the vendor.

AlphaESS-reported Home Power and Solar Power are incomplete for this installation's
separate SolaX solar. They are optional diagnostics, not independent whole-house
measurements. Their existing unique IDs and entity IDs are preserved.
History is memory-only; after restart the first valid reading produces a mean.

Dispatch remains independent: 1-720 whole minutes, no 15-minute snapping. A saved
Duration of 15 is just an input value; change it to 5, 7 or any valid whole minute.

For a household balance using SolaX, the AC-side relation is approximately:

`house = solar + grid import - grid export + battery discharge - battery charge`

This requires matching site boundaries, coverage of all solar, aligned readings
and allowance for conversion losses. Do not substitute AlphaESS's blind home or
solar fields. No foreign entity is selected automatically in this release.
See [rolling sensor details](docs/rolling-power-0.5.0.md).

## What Control Status means

- `idle`: a fresh portal observation reports no dispatch.
- `charging` / `discharging`: fresh immediate-dispatch metadata reports that action.
  Check actual battery W too; metadata is not proof of exact physical power.
- `awaiting_confirmation`: accepted request, not yet observed in fresh dispatch data.
- `stopping`: Stop sent, release has not been confirmed.
- `uncertain` / `unavailable`: stale data, connection loss or an ambiguous outcome.
- `external_dispatch`: another source/action is reported; no automatic takeover.
- `not_confirmed`: no activation was observed within the confirmation interval.
- `overdue`: your dispatch is still reported beyond its duration plus one minute.
  Use Stop or the app; the integration never falsely reports expiry as completion.
- `mode_changed`: dispatch is inactive but observed working mode differs from the
  pre-action mode. Check the app; no guessed restoration request is sent.

HTTP success alone does not set execution confirmation. The entity exposes
observed battery W, working mode, requested limits, verification and safe errors.
Historical request details use `last_request_action`, `last_request_at_epoch`,
`last_request_end_epoch`, `last_request_target_soc`, `last_request_power_w` and
`last_request_phase`. They may remain populated while idle. These replace the old
`action`, `requested_at_epoch`, `requested_end_epoch`, `target_soc` and
`requested_power_w` attributes; update any templates using those attribute names.
`dispatching`, `dispatch_action` and `observed_at` describe the latest observation;
`execution_confirmed` refers to current execution, not historical success.
Mode reads are observational; a non-auth settings outage leaves mode unknown
without preventing Stop based on fresh dispatch data.

Duration and target SOC are sent to AlphaESS for server-side termination. Actual
expiry/SOC behaviour on this installation still needs your validation. HA does not
provide a guaranteed timer during cloud outages and does not silently issue Stop
or mode changes on your behalf. Stop remains an explicit action. Minimal nonsecret
new command intent is kept in the config entry to reconcile after restart; no
command is replayed. A timed-out POST is never automatically repeated.

## First feedback test

When deliberately ready, choose a small five-minute charge with 500 W and a target
above current SOC. Observe dispatch, battery W and grid import in HA and the app.
Test Stop explicitly, then separately allow a short action to expire and check
that dispatch clears and your normal mode remains. Test discharge separately with
SOC above its target. Report Control Status, app behaviour and sanitized integration
diagnostics. Do not send passwords, tokens, `.storage` or raw account responses.
No physical tests or commands were run during development.

## Readings and polling

Grid source is one official getLastPowerData read for the master every nominal
60 seconds. The three pgridDetail.pmeterL1/L2/L3 values are combined as:

```
net_grid = L1 + L2 + L3
import = max(net_grid, 0)
export = max(-net_grid, 0)
```

Import/export splitting happens AFTER netting phases. We do not sum positive
phase exports separately and call that net export. For example, -3746 + 346 +
3392 = -8 W: 8 W net export, not 3746 W. Latest grid sensors and their rolling
averages use this same master-phase source, with no follower grid addition or
portal fallback. Missing/invalid phases make the latest grid unavailable rather
than fabricated zero. Attributes include each phase, the API's pgrid and its
difference from our sum. Existing grid entity IDs remain unchanged.

The official endpoint supplies no observation timestamp. Grid samples explicitly
use successful retrieval timestamps (timestamp_basis: retrieved_at). Identical
values on successive successful polls count because stable zero/power is valid;
we cannot distinguish cached backend values without a vendor timestamp. Grid
rolling means keep valid poll samples from the last 15 minutes, ignoring failures.
They do not reuse the portal's unrelated battery observation time.

Net grid power is NOT household consumption. A household estimate also needs
SolaX AC generation and compatible battery AC flow: house approximately equals
solar + net battery discharge + net grid import, with signed values and losses
accounted for. AlphaESS-reported home/solar remain limited by metering; no new
household estimate is invented. Per-phase power can flow opposite ways while
whole-site net power is almost zero. Netting phases is distinct from netting
import/export across time. Utility-meter agreement is not newly established.

Portal battery/SOC/home/solar still poll every minute. Installed capacity adds
configured capacities once. Official daily energy counters poll every 15 minutes,
using master by default or the existing explicit independent-unit sum selection.
The new master phase read shares the existing >=15-second API request gate with
those counters; there is no follower live-power poll. Errors honour Retry-After
and backoff. Phase data is read-only and no settings/controls are changed.

## Credentials and deployment

As explicitly approved, API credentials, portal password and session tokens are
stored readably in normal HA config-entry data for restart/automatic login. The
integration does not encrypt the configuration volume. Protect the Docker host,
volume and backups. HA schedules disk saves; sudden power loss can lose the newest
token, with saved-password login available if refresh is rejected.

No real credentials are bundled. Diagnostics and logs omit credentials, email,
serials, authentication headers and raw responses. Portal sign-in recovery is
separate from OpenAPI secret renewal. HTTPS validation remains enabled, redirects
are refused and regional hosts validated. The private portal API can change.
Cloudflare Tunnel and Docker do not encrypt stored configuration.

## Push, install and development

Branch: `codex/alphaess-hybrid-monitoring`.

```text
git push -u origin codex/alphaess-hybrid-monitoring
```

Merge into the branch HACS uses before updating there, or use the manual ZIP.
Python 3.13+, declared HA minimum 2025.12.5. Tests mock the network; developer
verification does not establish physical activation or expiry.

```text
python -m pip install -r requirements_test.txt
python -m pytest
python -m ruff check custom_components/alphaess_system tests scripts
python scripts/build_release.py
```

Upstream homeassistant-alphaESS MIT licensing is retained. Portal framing references
funkmaster-dan/ha-alphaess-portal; its MIT notice is included as PORTAL_LICENSE.
