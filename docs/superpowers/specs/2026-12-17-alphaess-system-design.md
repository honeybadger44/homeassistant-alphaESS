# AlphaESS System — owner-approved scope

The owner approved a new integration identity built in their upstream fork. One
HA device represents the master/follower pair; all writes target the master.
Use official Open API AppID/AppSecret, stored in HA configuration as explicitly
approved. No portal password, portal fallback, EV entities or vanity metrics.

Essential readings: capacity-weighted SOC, combined battery power, solar, home,
grid, daily energy, system status and update time. Keep per-member data inside
redacted diagnostics. Shared grid/load/solar/energy scope is not established:
default to the master for site readings, offer explicit independent-unit summing
only as a setup choice. Battery power and SOC aggregation assume independent
unit battery readings; document and expose the source.

Temporary charge/discharge accepts positive whole-W power, duration in 15-minute
steps and SOC target 10–100%. No preset buttons or recurring schedule editor.
The user's discharge intent is battery output, not a net-grid-export target.
Use daily periodic API schedules, not legacy writes limited to once/24h.
Existing schedules need not be restored (owner says none). Setup never writes.

Implementation decisions: start at next quarter hour and show exact start/end;
duration 15–720 minutes. The periodic API requires two nonempty lists. Create a
real positive-length disabled opposite-side period immediately after the active
window; send both enable flags explicitly. This is a documented-shape candidate
requiring physical testing, not a verified vendor contract for this installation.
Never use zero-length fillers, overlap or zero power. UI/README disclose the
inactive period and recurring API nature. Disable both flags at end/cancel/SOC
threshold, with a durable journal written before each start/cleanup attempt.
Restart recovery may perform a previously unsent cleanup; ambiguous writes are
not automatically retried. HA downtime can allow recurrence until cleanup resumes;
no native one-shot guarantee. Never claim physical activation from HTTP success.

The API gate serializes all requests at >=15s, honors throttling and sanitizes
errors. Poll power every 60s, daily counters every 15min. No live commands,
publication, credentials in source or GitHub, or old-integration migration.

Approaches: updating alphaess preserves setup but conflicts with new identity;
new alphaess_system with one-time credential entry is owner-selected. Reuse the
audited official-API transport patterns and upstream mappings, retaining licensing,
while removing upstream per-inverter UI/editor machinery.
