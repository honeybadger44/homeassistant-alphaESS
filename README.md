# AlphaESS System — personal Home Assistant integration

One logical battery system for a SMILE-G3 master/follower pair. Personal fork of
[homeassistant-alphaESS](https://github.com/CharlesGillanders/homeassistant-alphaESS),
with upstream MIT licensing retained. New domain: **`alphaess_system`**.

**Prepared test integration. Physical control has not been commissioned. No live
battery commands were sent during development.**

## What appears in HA

- One **AlphaESS Battery System** device; no follower devices or controls.
- Weighted SOC, combined battery power, solar/home/grid power, installed capacity,
  six daily energy counters, Control Status and Last Successful Update.
- Five local inputs: Duration, Charge Power, Discharge Power, Charge Target SOC,
  Discharge Target SOC. Editing them sends nothing to the inverter.
- Start Charge, Start Discharge, Cancel Temporary Action buttons.
- `alphaess_system.charge`, `.discharge`, `.cancel` and read-only `.preview` actions.
- Individual-unit readings only in redacted diagnostics. No EV or vanity metrics.

## Install for local testing

1. Back up HA. **Disable the old AlphaESS integration and its control automations
   first**, to avoid competing polls/writes. Keep it installed for rollback; do
   not unbind either inverter.
2. Extract the manual-install ZIP into your HA configuration folder. Check that
   `custom_components/alphaess_system/manifest.json` exists, then restart HA.
3. Add **AlphaESS System** under Settings → Devices & services.
4. Enter your official developer **AppID/AppSecret**. They are stored readably in
   HA configuration and backups, as approved. Never use your portal password.
   No credentials are bundled in the repository or ZIP.
5. Select master and follower. **Every write targets the selected master.**
6. Confirm each unit's capacity. Defaults are 19.2 kWh per unit for this installation;
   these values weight SOC and calculate total installed capacity.
7. Shared site values use the master by default. Choose independent-unit summing
   only after establishing that grid, house, solar and daily energy readings do
   not overlap. Battery power assumes each unit reports its own battery power.
   Verify totals/signs against the vendor app before relying on them.

Fresh setup is read-only. Enter credentials once; old entity IDs/history/config
are not automatically migrated. Do not manually edit HA `.storage`.

### HACS

Repository: `https://github.com/honeybadger44/homeassistant-alphaESS`. These changes
must be published on its selected/default branch or a release before HACS serves
the new domain. Until then use the local ZIP. This development task does not push,
merge or change the remote default branch. The original `alphaess` integration
and `alphaess_system` are distinct identities.

## Temporary actions: behaviour and limits

The standard Open API has no verified native immediate battery command. This
uses **`setTimeChargeBySn`** with a daily periodic window:

- Start is the **next quarter hour**; duration 15–720 minutes in 15-minute steps.
  At 10:07 a 30-minute action is 10:15–10:45. Exactly 10:15 starts at 10:30.
  Preview shows exact dates/times. Ambiguous daylight-saving windows are refused.
- Power is positive whole W, with a **5000 W software test cap**, not an established
  hardware limit or proof of pair-wide scope. Measured flow can differ. Discharge
  power is battery output, **not net grid export**; house demand consumes it first.
- SOC is upper charge/lower discharge cutoff, 10–100%. HA also requests cleanup
  when fresh combined SOC reaches the target after the start time.
- Both lists are populated because the API requires them. The requested side is
  enabled. A real 15-minute opposite-side period follows it, explicitly **disabled**.
  No zero-length filler, overlap or zero power. This exact candidate behaviour
  requires vendor/device validation and has not been tested live here.
- The master periodic schedule is fully replaced. The owner has no recurring
  schedules to preserve. No recurring editor, legacy once-per-day fallback or
  private portal/mode-setting API is included.

The overall vendor working mode may determine whether schedules execute. HA
cannot authoritatively read/change that mode with these endpoints. If a stored
schedule does nothing in Self-Consumption, check the vendor app's timed mode.
**API success does not prove physical execution or a working-mode change.**

At expiry/cancel/observed SOC cutoff, HA reads the schedule, then disables both
flags if the periods still match this action. External period changes are left
untouched. There is no server-side conditional update: avoid concurrent writers.
Cancel does not restore overall working mode or delete the stored period lists.

### Recurrence, restart and uncertain outcomes

The underlying schedule recurs daily. **HA and the API must be available to disable
recurrence.** The inverter's current window ends at its configured end time; if
cleanup cannot run, the enabled window may recur the next day. This cannot be
presented as a guaranteed native one-shot command.

An atomic nonsecret `.storage/alphaess_system_<hash>.json` journal is saved before
each start/cleanup attempt. Restart monitoring recovers prior actions; an expired
prior action can trigger cleanup. Ambiguous writes are not automatically retried.
Read failures before a cleanup write are retried with 60–900 second backoff;
they do not count as an ambiguous write attempt. An offline/unbound follower does
not prevent cleanup requests to a still-accessible master.
Use Cancel explicitly and check the vendor app when outcome is uncertain.
**Cancel and verify before disabling/uninstalling this integration.**

Control Status `scheduled` means API acceptance. `window_open_unverified` only
means its time window is open. Neither confirms physical operation. `unknown`
requires attention. `external_change` means another schedule was left untouched.

## First commissioning check

Verify telemetry against the app, then run Developer Tools → Actions with a response:

```yaml
action: alphaess_system.preview
data:
  action: charge
  power: 500
  duration: 15
  target_soc: 90
```

Preview sends no request. Review its times, master serial and both period lists.
When deliberately ready to test, invoke `alphaess_system.charge` with those fields
(omit `action: charge` inside data), or set the local inputs and press Start Charge.
That **does write** the master schedule. This 15-minute minimum is different from
the earlier portal-only five-minute test. Check app active-period indication,
battery/grid flow, follower response and end-of-window cleanup. Test discharge
separately later. Never infer physical success from Control Status alone.

Automations can invoke the same actions. Overlapping starts are refused until
the prior action is canceled/cleaned up; no silent stacking of uncertain commands.

## Polling and privacy

Requests sharing this integration's AppID/session are serialized, at least **15
seconds after completion before the next request**. Power polls every 60 seconds
plus request time; daily energy every 15 minutes and local-date rollover. This is
cloud telemetry. Last Successful Update is retrieval time, not device observation
time. HTTP 429/6053 back off; credential/binding errors require attention. No
automatic write retries, EV/summary polling or LAN probing.

HTTPS verification stays enabled; redirects are disabled. AppSecret signs requests
and is not sent directly. Diagnostics use explicit field allowlists and omit
credentials, serials and request bodies. Errors are sanitized before display.

## Development

Python 3.13+, HA 2025.12.5+ declared minimum. Local tests use HA 2025.12.5 helpers on
Windows and fake network/config-entry boundaries. HA OS and physical expiry have
not been verified. Original upstream source remains in Git history.

```text
python -m pip install -r requirements_test.txt
python -m pytest
python -m ruff check custom_components/alphaess_system tests scripts
python scripts/build_release.py
```
