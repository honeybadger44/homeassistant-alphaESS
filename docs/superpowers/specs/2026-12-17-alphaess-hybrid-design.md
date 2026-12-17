# AlphaESS hybrid integration design

Status: hybrid direction and credential persistence approved in chat; implementation requested on 18 December 2026. Version 0.2.0 implements delivery stage 1 only. Later stages remain planned; live battery tests require separate authorisation.

## Owner outcome

Evolve the existing alphaess_system integration in this fork. Preserve its single system device, existing entity identities, master/follower assignments, capacities and OpenAPI login. Keep essential readings and temporary charge/discharge actions. No recurring schedule editor or follower control entities.

## Credential decision

The owner initially chose memory-only, then corrected this to persistent disk storage and explicitly selected saving the portal password for automatic login. Use normal HA config-entry data for portal login details and tokens, with masked entry fields. Explain before saving that these are readable in the HA configuration volume and backups unless separately protected. Never claim encryption. Do not implement custom encryption or an unlock-on-restart workflow.

Credentials, session tokens, request signatures and authentication headers must not appear in logs, action responses, diagnostics, journals, fixtures, repository files or release archives. Never copy the real credentials supplied in chat into source. Use normal reauthentication if login or refresh is rejected; do not loop on authentication failures. Persist rotated tokens before relying on them after restart. Single-flight login/refresh prevents concurrent session races.

## Sources and user interface

- OpenAPI remains the normal telemetry source, retaining existing validated aggregation choices.
- Add private portal site discovery and read-only status/settings access. Match the selected site to the configured master and nested follower serials; never assume a home is a single inverter.
- Portal real-status is already site-level. Do not add master/follower values to it again.
- Show backend health, active source, sample time, selected mode and dispatch state as diagnostics/status, without duplicating normal measurement entities.
- Before enabling automatic fallback, establish each metric's unit, sign, scope and timestamp semantics using sanitized examples. A cloud fetch time is not proof that the measurement is fresh.
- Switch the live power/SOC snapshot coherently between sources. Use portal fallback only for established equivalent measurements; unavailable or stale values stay unavailable.
- Keep daily counters on their original source initially. Switching cumulative sources can create false energy statistics.
- One transient OpenAPI failure must not cause rapid source switching. Use explicit freshness/health thresholds and recovery hysteresis, covered by deterministic clock tests.
- Do not conceal known questionable solar data or treat agreement between cloud routes as independent physical validation.

## Immediate actions

Replace the periodic schedule controller with the portal's site charge-control endpoint. Preserve charge/discharge/cancel service identities where their semantics remain compatible; preview must describe immediate dispatch, not a quarter-hour schedule. No automatic fallback to schedule writes.

The input remains battery power in W, duration in minutes and target SOC. Discharge is battery output, not a promised grid export amount. Validate supported ranges and units from recovered serializers/documentation before changing existing bounds. Do not infer undocumented power limits from installed capacity.

Use explicit states: idle, submitting, awaiting confirmation, active, stopping, completed, uncertain and external dispatch. HTTP success alone is never confirmation. Check fresh portal dispatch metadata and actual power as separate evidence; household changes mean measured power need not exactly equal the request.

Read the current strategy and dispatch before submitting. Refuse to replace an unrelated dispatch automatically. Serialize actions. Do not replay ambiguous POSTs after timeouts, auth failures or restart. Preserve sanitized local intent for reconciliation, not command replay. Stop must be read back, and normal mode must be observed after Stop/expiry. Never invent settings writes to restore a mode.

Native server-side expiry and target-SOC termination are desired safeguards, but remain unverified on this installation. HA monitoring is additional observation, not a guarantee during cloud/HA outages. The first explicitly authorised physical test must establish start, Stop, natural expiry and operating-mode behaviour before ordinary control is enabled.

## Polling and rate budget

Retain OpenAPI's existing >=15-second serialized request gate, nominal 60-second power cycle and 15-minute daily energy cycle. These are current conservative implementation settings, not a newly verified universal vendor quota.

Provisional portal budgets: one real-status read per five minutes while idle, one per minute during dispatch or telemetry fallback. Fetch settings on setup/reconnect and relevant action transitions, not every telemetry tick. Setup/discovery must be bounded. Verification reads share the same scheduler and cooldown; no parallel polling storms. Check documented limits before finalising these defaults. Honour 429/Retry-After and exponential backoff, coalesce refreshes, and never bypass a cooldown for verification.

## Upgrade and recovery

Upgrade the existing entry in place; no delete/re-add requirement. Portal setup is an optional reconfigure step and never blocks official telemetry when unauthenticated. Preserve entity unique IDs and avoid reassigning the master/follower automatically.

Treat any legacy action journal as unresolved migration state: show a repair notice and reconcile read-only. Do not silently discard it, resume its periodic cleanup timer, disable schedules, restore settings, or replay commands on upgrade. Explain any manual resolution in the vendor app. The user reports their preferred mode is already restored, but this does not establish every installed journal's state.

## Deployment context and limits

User runs HA Container on a laptop server, reached through a Cloudflare Tunnel. A tunnel avoids direct public inbound ports; a public hostname can still expose HA login. Cloudflare Access is a separate optional identity gate. We have not inspected the actual deployment.

HA credentials are not served as public files merely because login is internet-accessible. Host/config-volume access, privileged HA access and malicious integration code remain relevant. Docker does not encrypt the mounted configuration. Recommend HA MFA, current HA/host/cloudflared versions, narrowly configured trusted proxies, restricted config-volume access and protected backups. Container bind-mount copies are not automatically encrypted HA backups. No network, Docker, Cloudflare or server changes are part of this integration implementation.

## Delivery stages

1. Portal authentication, persistence, site matching and read-only monitoring; preserve working official readings and disable unverified controls in the new build.
2. Validated source normalization and conservative telemetry fallback with source/freshness diagnostics.
3. Immediate-dispatch controller and offline tests; controls remain explicitly gated pending physical acceptance.
4. Owner-authorised small physical tests, then package and provide upgrade/rollback instructions. No unattended live commands or GitHub publication without the relevant instruction.

## Evidence

- Local investigation: ../../../../.research/portal-viability-20261217.md (private workspace evidence; not included in releases).
- Portal client: https://github.com/funkmaster-dan/ha-alphaess-portal
- HA credential guidance: https://contributors.home-assistant.io/security/guides/integrations/
- Cloudflare Access: https://developers.cloudflare.com/cloudflare-one/access-controls/applications/choose-application-type/
- Docker bind mounts: https://docs.docker.com/engine/storage/bind-mounts/

## 18 December control implementation update

Owner reports portal monitoring works and explicitly requests removing legacy
status/journal machinery and enabling portal control for installation feedback.
This supersedes the legacy-journal repair and control-gating requirements above.
Remove old schedule code and its API write capability; clear its repair notice
without touching battery settings or loading/deleting old on-disk journals.
Implement explicit one-off Charge/Discharge/Standby requests with whole-minute
duration (1–720 min software guard), 1–5000 W software cap, SOC 10–100.
Keep API measurement entities; Control Status follows current portal dispatch.
Persist only minimal new command intent in config-entry data for read-only
restart reconciliation; never replay a command after restart or an ambiguous
response. Monitor each minute while an action is pending/active; otherwise five
minutes. A timeout requires status reconciliation, not command retry. A matching
dispatch that outlives its requested duration is reported overdue, never falsely
completed. No guessed strategy/settings/schedule restoration calls.
The owner must validate actual server expiry/SOC termination on installation;
no physical commands are sent by the developer as part of this implementation.
