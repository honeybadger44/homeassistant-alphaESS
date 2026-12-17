# AlphaESS System — hybrid monitoring 0.2.0

One Home Assistant device for your AlphaESS master/follower system. This personal
fork retains the working OpenAPI readings and adds optional portal monitoring.

**This milestone is read-only. Charge, discharge and cancel are disabled, including
service calls. It does not alter schedules or working mode. Use the AlphaESS app
for control. Immediate portal actions and automatic telemetry fallback come later.**

## Upgrade your existing installation

1. In the AlphaESS app, confirm your preferred operating mode and resolve any
   enabled schedules left by earlier tests. This build never cleans them up.
2. Back up your HA configuration. Disable old control automations and competing
   AlphaESS integrations. Keep the existing **AlphaESS System** entry: do not delete
   and re-add it. Its developer credentials, master/follower, capacities, entity
   IDs and local action inputs are preserved.
3. Install this version through HACS after publishing it to the branch/release HACS
   uses, or extract `alphaess-system-0.2.0-manual-install.zip` into the host folder
   mounted as `/config` inside your HA container. The resulting file must be
   `/config/custom_components/alphaess_system/manifest.json` inside the container.
   Keep your existing `.storage` directory. Do not copy a development checkout over
   the entire HA configuration folder.
4. Restart the HA container using your normal Docker/Compose management method.
   Confirm AlphaESS System reports version **0.2.0**.
5. Open **Settings → Devices & services → AlphaESS System**, then the existing
   entry's **three-dot menu → Reconfigure**. Enter your normal AlphaESS portal
   email and password. This is separate from the developer AppID/AppSecret.
6. The integration signs in and finds the one home containing both configured
   inverter serials, including a follower nested under its master. It refuses a
   missing pair or multiple matching homes. Existing API configuration is retained.
7. Open the system device's diagnostic **Portal Monitor** entity. It should report
   `connected`. Its attributes contain site-level SOC, battery/solar/grid/home W,
   dispatch state, operating mode when recognized, observation time and retrieval
   time. These are comparison readings; they do not replace your main sensors yet.

For a fresh installation, add **AlphaESS System**, supply developer credentials,
choose master/follower and capacities, then use Reconfigure to add the portal.
Shared grid/house/solar/energy readings retain the existing master-versus-sum
selection. Portal readings already represent the site and are never summed again.
Known incorrect vendor solar readings are not corrected or hidden.

## What to expect

- Existing essential OpenAPI sensors and their history remain attached to one
  device. No separate follower buttons.
- Portal Monitor is independent of OpenAPI availability. Without portal setup it
  shows `not_configured`; a failed login shows `authentication_required`, and
  connection problems show `unavailable`.
- Cached portal attributes may remain visible during failures. Check `available`,
  `observed_at` and `retrieved_at` before treating them as current. Retrieval time
  is not the same as the inverter's observation time.
- Mode is read from the residential settings strategy. Unrecognized/missing values
  remain unknown; the integration does not guess from a schedule flag.
- Existing action buttons and inputs retain their IDs but are unavailable. All
  charge/discharge/cancel services reject calls with a read-only message. Preview
  returns this limitation without a proposed schedule payload.
- A saved unfinished/unreadable legacy action raises a repair notice and
  `legacy_action_needs_review`. The journal remains untouched. Check the app;
  this version does not disable a previous schedule or restore a mode.

## Credentials, Docker and remote access

The portal password and access/refresh tokens are deliberately persisted in normal
HA config-entry data to support restarts and automatic login. **They are readable
in the configuration volume and unencrypted copies of that volume.** Masked input
fields and portal login protocol encryption do not encrypt disk storage.
HA schedules its normal config-entry saves; abrupt power loss immediately after
token rotation can lose the latest token. Saved-password login can recover a
rejected refresh token when AlphaESS permits it.

Developer credentials remain in the same HA entry. No real credentials are bundled
in this repo or ZIP. Logs, diagnostic downloads and entity attributes exclude
passwords, tokens, emails, member serials and raw response bodies. Authentication
failures do not trigger a repeated password-login loop. HA prompts for portal
sign-in separately from OpenAPI secret renewal; Reconfigure is also available.

Restrict access to the laptop and `/config` host folder, use HA MFA and current
software, and protect backups. A Docker volume backup made by copying files is
not automatically encrypted. A Cloudflare Tunnel avoids direct inbound ports;
Cloudflare Access is a separate optional login gate. Neither Docker nor the tunnel
encrypts the HA configuration. No server or Cloudflare settings are changed here.

## Polling

- Existing OpenAPI power: nominal 60-second cycle plus request time; daily energy:
  15 minutes and date rollover. Shared requests remain serialized at least 15
  seconds apart.
- Portal real-status: every **5 minutes**, plus bounded startup checks. Settings:
  on initial connection and every **30 minutes**. Site discovery is bounded to 10
  homes and reruns on integration reload to validate the configured pair.
- Portal requests are serialized with a one-second minimum gap during setup.
  Normal polling is much slower. HTTP 429 honours `Retry-After`; failures back off
  to at most a 30-minute polling interval. No automatic control retries exist.

These are conservative test defaults, not a claimed vendor quota. Both transports
use HTTPS certificate verification, reject redirects and validate portal region
hosts before forwarding credentials. The portal interface is private and can change.

## Feedback to send

After installation, compare OpenAPI sensors and Portal Monitor with the official
app. Report the HA version, integration version, Portal Monitor state, whether the
home/pair matched, SOC/power signs, dispatch and working mode. Wait at least five
minutes for a normal refresh, then restart HA once to check persisted login.

Use **Download diagnostics** on the integration entry for sanitized measurements
and health. Do not send `.storage`, your config volume, credentials or raw portal
responses. Unknown mode or missing fields are useful feedback, not an invitation
to change battery settings. No battery-control test is requested by this release.

## Push and HACS

Development branch: `codex/alphaess-hybrid-monitoring`.

```text
git push -u origin codex/alphaess-hybrid-monitoring
```

That publishes the branch; it does not change your default branch. If HACS is
using your existing `codex/alphaess-system` branch, merge this branch into that
branch and push it, then download the update in HACS. If HACS uses the default
branch, merge it there through GitHub before updating. Verify the installed
manifest version is 0.2.0. The local ZIP is available without any GitHub changes.
Do not enable both the original `alphaess` integration and this one for controls.

## Development and licensing

Python 3.13+, HA 2025.12.5+ declared minimum. Tests mock cloud/config-entry boundaries;
actual portal login on this installation has not been tested during development.
The crypto library is provided by Home Assistant itself; no extra service is needed.

```text
python -m pip install -r requirements_test.txt
python -m pytest
python -m ruff check custom_components/alphaess_system tests scripts
python scripts/build_release.py
```

Upstream [homeassistant-alphaESS](https://github.com/CharlesGillanders/homeassistant-alphaESS)
MIT licensing is retained. Portal request framing was checked against
[ha-alphaess-portal](https://github.com/funkmaster-dan/ha-alphaess-portal); its MIT
notice is included as `PORTAL_LICENSE`. Prior schedule code remains for offline
regression tests but is not instantiated by this monitoring milestone.
