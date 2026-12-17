# AlphaESS Hybrid Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Retain one working system in HA while adding persistent portal monitoring and verified immediate controls.

**Architecture:** Keep OpenAPI telemetry and existing entity identities. Introduce a separate authenticated portal client, normalize source snapshots centrally, and replace periodic schedule writes with a stateful immediate-dispatch controller.

**Tech Stack:** Existing Python HA custom integration, aiohttp, HA config entries, pytest and mocked transports.

**Spec:** ../specs/2026-12-17-alphaess-hybrid-design.md

Status: implementation requested on 18 December 2026. Task 1 is prepared as the installable 0.2.0 milestone for owner feedback. Tasks 2–4 remain future work. Physical writes are not authorised by this document.

## Global constraints

- Keep the alphaess_system domain, entity unique IDs, configuration and OpenAPI credentials.
- Owner approves persisting the portal password and tokens in normal readable HA config-entry data; never put real secrets in source or diagnostics.
- No recurring schedule editor or automatic schedule-write fallback.
- Setup and migration perform no device-control writes.
- Use conservative serialized polling, honour server cooldowns and do not retry ambiguous commands.
- No live testing or publication as part of implementing offline stages.

## Review focus

- Portal session failure must not take working OpenAPI telemetry down.
- Missing timestamps and differently scoped readings must not create misleading fallback values.
- Accepted, timed-out or interrupted writes must not be misreported as active or replayed.
- Restart and upgrade must not reactivate legacy schedule-control timers.
- Daily counters must not jump when live power changes source.

## Task 1: Persistent portal session and read-only monitoring

Files: create custom_components/alphaess_system/portal.py and tests/test_portal.py; modify config_flow.py, __init__.py, diagnostics.py, strings.json and translations/en.json under that integration, plus tests/test_ha.py.

- [x] Add mocked tests for login, refresh, rotated-token persistence, restart reuse, authentication rejection, 429 cooldown, concurrent refresh and credential redaction. Assert OpenAPI still loads when portal fails.
- [x] Implement a bounded portal client using normal session login/refresh. Persist secrets only in config-entry data, never options or the journal. Reconfigure adds portal credentials without replacing the existing entry.
- [x] Match site discovery to both configured serials, including nested followers. Reject mismatches and ambiguous results without writes. Add tests for one home containing two nested devices.
- [x] Add real-status/settings reads and backend-health diagnostics. Tests assert setup makes no control calls. Gate old controls in this staged build and communicate that in release notes.
- [x] Run python -m pytest tests/test_portal.py tests/test_ha.py -q from the repository; inspect the release inputs for secrets before committing this stage.

## Task 2: Normalized live readings and fallback

Files: create sources.py and tests/test_sources.py; modify coordinator.py, model.py, sensor.py and diagnostics.py under the integration; extend tests/test_model.py.

- [ ] Establish sanitized fixtures documenting W/kW conversion, battery/grid signs, SOC, site scope and observed timestamps. Pin source contracts before coding fallback.
- [ ] Add deterministic clock tests for freshness, missing timestamps, one failed poll, sustained outage, recovery hysteresis, absent fields, no double counting and source changes across midnight. Daily counters retain their original source.
- [ ] Implement source selection in one place, preserving entity identities. Expose source/sample-time diagnostics. Establish explicit tested freshness thresholds from observed cloud cadence before enabling fallback.
- [ ] Test shared portal scheduling: five-minute idle and one-minute active/fallback budgets, coalescing and Retry-After. Document these as provisional conservative settings unless vendor limits are established.
- [ ] Run python -m pytest tests/test_sources.py tests/test_model.py tests/test_portal.py tests/test_ha.py -q; review diff and commit this stage.

## Task 3: Immediate controller, offline only

Files: replace the control.py implementation; modify actions.py, journal.py, button.py, number.py, sensor.py and __init__.py under the integration; update tests/test_control.py, tests/test_journal.py and tests/test_ha.py.

- [ ] Pin request schema and input limits from recovered serializers and documentation. Add mocked assertions that only the selected site is controlled and no setTimeChargeBySn call occurs.
- [ ] Test start confirmation, explicit Stop, absent dispatch, unrelated dispatch, mode changes, stale status, rate limiting, timeouts, concurrent actions and restart. Assert success is never inferred solely from HTTP acceptance.
- [ ] Replace schedule lifecycle with immediate dispatch state. Preserve service names and journal only non-secret intent/uncertainty. Poll to reconcile ambiguous outcomes rather than replaying writes.
- [ ] Test migration with every legacy journal phase. Old timers must never run after upgrade; unresolved cases expose repair guidance and block new actions until reconciled.
- [ ] Keep ordinary controls gated until physical acceptance. Run python -m pytest -q, then the repository's established lint/package checks; review and commit this stage.

## Task 4: Owner acceptance and release

Files: modify README.md, manifest.json, service descriptions/translations and packaging tests as required; create a short sanitized acceptance record under docs/.

- [ ] Provide Docker-volume, readable-credential and backup guidance; document HA MFA, Cloudflare Tunnel versus Access, and source limitations without claiming the actual deployment was audited.
- [ ] Prepare a small explicit test proposal: requested power, SOC, duration, observed mode before/after, Stop and natural-expiry observations. Wait for separate owner authorisation before any live command.
- [ ] Record accepted start, Stop and expiry outcomes independently. Leave controls gated if mode/termination semantics remain uncertain; do not compensate using guessed settings writes.
- [ ] Verify upgrade preserves entries/entities and rollback instructions cover portal-token persistence and any unresolved dispatch. Run the full tests and package checks, inspect archive contents and provide a versioned artifact. Publish only when instructed.

## Design review outcome

Credential persistence and the hybrid direction are approved. The first implementation milestone deliberately stops at read-only portal monitoring so deployment feedback can establish the source contract before fallback or immediate controls are added. No live functionality was tested during development.
