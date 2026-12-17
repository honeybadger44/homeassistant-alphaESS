# AlphaESS System Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. Owner said Proceed; no additional execution approval needed.

**Goal:** A separate HACS-installable personal integration with one system device,
essential telemetry and master-only temporary schedule actions.
**Architecture:** Pure aggregation/window functions; paced signed transport;
durable action controller; thin HA coordinator/config flow/entities/services.
**Tech Stack:** Python, aiohttp, Home Assistant, pytest, ruff.
**Spec:** ../specs/2026-12-17-alphaess-system-design.md

## Global constraints
- Domain alphaess_system, one device, writes only master, no live writes.
- >=15 seconds/request; power 60 seconds, energy 900 seconds.
- Credentials only HA config, never source/artifacts/diagnostics.
- No preservation of old schedules promised. Explicit cleanup and uncertainty.

## Review focus
- Reboot between journal write and network response: no blind write retry.
- Missing follower readings: no partial battery total or fabricated zero.
- Midnight windows, stale daily counters and target cutoff before start.
- Disabled opposite list, working modes, and API acceptance versus operation.
- Setup/unload/reload timers, concurrent starts/cancel and credential redaction.

### Task 1: Pure model and transport
- [x] Add failing tests for weighting, missing values, meter scope, dates, midnight
  schedule generation, documented-shape opposite periods and API errors/pacing.
- [x] Implement model.py and api.py; run focused tests then suite.

### Task 2: Durable temporary action controller
- [x] Add failing tests for master-only start, durable-before-send, ambiguity,
  cleanup, restart recovery, expiration and cutoff before start.
- [x] Implement control.py and journal.py; run focused tests then suite.

### Task 3: HA interface and distribution
- [x] Test one device/domain, credential roles, entity mappings and packaging.
- [x] Replace old runtime with config_flow, coordinator, sensor, number, button,
  services, diagnostics and setup. Default UI contains no follower controls.
- [x] Add HACS metadata, README, manual-install ZIP builder, appropriate CI.
- [x] Run full suite, lint/compile and ZIP/source secret checks. Fresh review,
  fix important findings; keep work local and report physical-test limitations.

## Execution and review ledger

- Tasks 1–3: b27047e prepared new domain and removed old runtime/editor/EV paths.
  Test-first cycles: initial model 9, controller/transport 18, HA/package 32 tests.
- Final review: independent read-only reviewer found recovery/read/unload/freshness/
  midnight/serial-scoping and ZIP extraction issues. Reproduced failures before
  fixes. Final full suite: 41 passed, 2 third-party deprecation warnings; ruff and
  compile checks pass. No live battery commands or API credential use.
- Final: fixed read-pending cleanup versus ambiguous POST — failed read/restart
  and disable-timeout tests RED→GREEN. Setup recovery and unload-drain tests green.
- Final: fixed malformed-read classification, pre-start SOC cutoff, midnight
  energy rollover, SN-local binding errors, and ZIP root entries — RED→GREEN.
- Final: Ruling: physical execution/meter scope/working-mode and inactive-period
  firmware interpretation remain commissioning checks, not claimed verified —
  cost if wrong: inaccurate aggregation or ineffective control/cleanup.
- Final: Ruling: HACS publication and HA OS deployment are not performed — cost:
  local ZIP installation and an on-device commissioning step remain necessary.
- Final: minor (deferred): an empty active-period list in a corrupt journal can
  raise IndexError instead of the tailored setup message. No malformed write is sent.
- Final: minor (deferred): package builder skips absent allowlisted files instead
  of refusing; final artifact is separately checked for complete current files.
