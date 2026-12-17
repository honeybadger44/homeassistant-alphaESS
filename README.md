# AlphaESS System — immediate portal control 0.3.0

One HA device for your master/follower system. Essential readings remain on the
official OpenAPI. Charge, discharge and Stop use native portal one-off dispatch.
No recurring schedule editor, schedule writes, journal loader or legacy-status
warnings remain. Existing API/portal login, assignments and entity IDs are kept.

## Upgrade

1. Back up your configuration. Disable any old charge/discharge automations until
   you have tested the new actions. Check the AlphaESS app for enabled schedules
   from previous tests; this integration does not change or disable them.
2. Update through HACS from the branch/release you publish. Alternatively replace
   only `/config/custom_components/alphaess_system` with the component directory
   from `alphaess-system-0.3.0-manual-install.zip` while HA is stopped. Do not replace
   `/config` or `.storage`. Replacing the component folder removes unused old files.
3. Restart HA and verify **0.3.0**. Keep the existing integration entry. Portal login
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
| Charge/Discharge Power | Whole battery W; 1–5000 W software cap |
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

OpenAPI power remains on its nominal 60-second cycle, daily energy on 15 minutes,
with requests serialized at least 15 seconds apart. Existing aggregation selection
and history are preserved; known incorrect vendor solar data is not corrected.

Portal status polls every five minutes idle, every minute while dispatching or a
command is pending. A user action performs bounded preflight and confirmation
reads. Requests are serialized with a one-second minimum transport gap. Mode is
read on connection, action transitions and every 30 minutes; failed optional mode
reads back off. Rate limiting honours Retry-After; read failures back off. These
are conservative defaults, not claimed vendor quotas. No automatic source switching
is included yet.

Portal Monitor remains a diagnostic sensor with allowlisted site readings, backend
health and observation/retrieval times. Site values already include the pair and
are never summed again. Cached values during failures are not current readings.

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
