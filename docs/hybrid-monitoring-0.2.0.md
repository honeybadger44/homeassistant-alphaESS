# Hybrid monitoring 0.2.0 — implementation record

18 December 2026. Branch: codex/alphaess-hybrid-monitoring. Base: 005cd1f.

## Scope and decisions

- Task 1 of the hybrid plan is implemented: persistent portal authentication,
  token reuse/refresh, pair-to-site matching and independent read-only monitoring.
- Official telemetry, aggregation selection and entity identities are preserved.
- The owner explicitly selected normal HA disk persistence of portal password
  and tokens. Setup discloses readable storage; no encryption claim is made.
- Local feature-branch development keeps the installable changes in the owner's
  existing checkout. No main-branch edit, remote publication or live test occurred.
- Source fallback, new immediate controls and physical acceptance remain future
  milestones. Existing action IDs remain but reject writes. The old schedule
  controller and timer are never instantiated. Legacy journals remain untouched.
- A fresh independent review found malformed-journal handling and missing portal
  reauthentication routing. Both have regression tests and fixes. Optional portal
  startup now runs after entity setup; health transitions notify independently.
- Session persistence uses HA's normal scheduled config-entry saves, not a new
  synchronous credential store. A sudden crash can lose the newest rotated token;
  normal saved-password login can recover rejected refresh tokens.

## Verification

73 offline tests passed using Python 3.13 and HA 2025.12.5 helpers; lint and compile
checks passed. The allowlisted manual-install ZIP includes both portal modules and
the reference client's MIT notice. Existing dependency deprecation warnings remain.
Tests use only synthetic accounts and mocked network boundaries.

No real portal login, cloud telemetry, battery command, server change or GitHub
push was performed. Successful operation against the owner's portal remains the
installation-feedback goal; static analysis and mocked tests do not establish it.

## Requested feedback

Follow README upgrade steps without deleting the existing HA entry. Confirm 0.2.0,
reconfigure portal login, inspect Portal Monitor attributes against the app, wait
for a five-minute refresh and restart HA once. Report missing/unknown mode fields,
SOC/power signs and whether persistent login succeeds. Download integration
diagnostics if needed; never send the config volume or credentials. No control
test is requested in this milestone.
