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
- [ ] Add failing tests for weighting, missing values, meter scope, dates, midnight
  schedule generation, documented-shape opposite periods and API errors/pacing.
- [ ] Implement model.py and api.py; run focused tests then suite.

### Task 2: Durable temporary action controller
- [ ] Add failing tests for master-only start, durable-before-send, ambiguity,
  cleanup, restart recovery, expiration and cutoff before start.
- [ ] Implement control.py and journal.py; run focused tests then suite.

### Task 3: HA interface and distribution
- [ ] Test one device/domain, credential roles, entity mappings and packaging.
- [ ] Replace old runtime with config_flow, coordinator, sensor, number, button,
  services, diagnostics and setup. Default UI contains no follower controls.
- [ ] Add HACS metadata, README, manual-install ZIP builder, appropriate CI.
- [ ] Run full suite, lint/compile and ZIP/source secret checks. Fresh review,
  fix important findings; keep work local and report physical-test limitations.
