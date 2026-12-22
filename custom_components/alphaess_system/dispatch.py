"""Portal one-shot dispatch; no schedule rewriting or command replay."""

import asyncio
import math
import time
from datetime import datetime

from .portal import PortalError


def build_request(action, power, duration, target_soc):
    if action not in ("charge", "discharge"):
        raise ValueError("Choose charge or discharge")
    if type(power) is not int or not 1 <= power <= 10000:
        raise ValueError("Choose whole watts from 1 to 10000 (software cap)")
    if type(duration) is not int or not 1 <= duration <= 720:
        raise ValueError("Choose 1 to 720 whole minutes")
    if type(target_soc) not in (int, float) or not math.isfinite(target_soc) or not 10 <= target_soc <= 100:
        raise ValueError("Choose a target SOC from 10 to 100 percent")
    return {"strategy": action.title(), "power": power, "duration": duration, "targetSoc": target_soc}


class Controller:
    def __init__(self, monitor, persist, *, record=None, clock=time.time):
        self.monitor, self.persist, self.clock = monitor, persist, clock
        self.lock = asyncio.Lock()
        keys = ("phase", "action", "power", "duration", "target_soc", "start", "end", "mode_before", "stop_at")
        self.record = {key: record[key] for key in keys if key in record} if isinstance(record, dict) else {}
        try:
            if self.record:
                build_request(
                    self.record["action"], self.record["power"], self.record["duration"], self.record["target_soc"]
                )
                if any(
                    type(self.record.get(k)) not in (int, float) or not math.isfinite(self.record[k])
                    for k in ("start", "end")
                ):
                    self.record = {}
        except (ValueError, KeyError):
            self.record = {}
        self._state = "uncertain" if self.pending else "connecting"
        self.error, self.latest = None, None
        self.mode_verified = False

    @property
    def pending(self):
        return self.record.get("phase") in {"submitting", "awaiting_confirmation", "active", "stopping", "uncertain"}

    @property
    def state(self):
        if self.monitor is None:
            return "not_configured"
        if not self.monitor.last_update_success:
            return "uncertain" if self.pending else "unavailable"
        if self.latest is not None and not self._fresh(self.latest):
            return "uncertain" if self.pending else "unavailable"
        return self._state

    def _fresh(self, value):
        try:
            observed = datetime.fromisoformat(value["observed_at"])
            return observed.tzinfo is not None and -30 <= self.clock() - observed.timestamp() <= 180
        except (ValueError, TypeError, KeyError):
            return False

    @property
    def execution_confirmed(self):
        return self.state in ("charging", "discharging") and self._fresh(self.latest)

    @property
    def can_start(self):
        return (
            self.monitor is not None
            and self.monitor.last_update_success
            and not getattr(self.monitor.client, "blocked", False)
            and not self.lock.locked()
            and not self.pending
            and isinstance(self.monitor.data, dict)
            and self.monitor.data.get("dispatching") is False
        )

    @property
    def can_stop(self):
        data = self.monitor.data if self.monitor else None
        return (
            self.monitor is not None
            and not getattr(self.monitor.client, "blocked", False)
            and not self.lock.locked()
            and isinstance(data, dict)
            and (self._immediate(data) or self.pending)
        )

    @staticmethod
    def _immediate(value):
        return (
            value.get("dispatching") is True
            and value.get("dispatch_source") in {"IMMEDIATE_CHARGE", "IMMEDIATE_DISCHARGE"}
            and value.get("dispatch_action") in {"Charge", "Discharge"}
        )

    def _matches(self, value):
        return (
            self._immediate(value)
            and value.get("dispatch_action", "").lower() == self.record.get("action")
            and value.get("dispatch_power_limit_kw") == self.record.get("power", 0) / 1000
        )

    async def _save(self, **changes):
        self.record = {**self.record, **changes}
        try:
            await self.persist(dict(self.record))
        except Exception:
            raise PortalError("Command intent could not be saved; check status before trying again") from None

    async def _snapshot(self):
        if self.monitor is None:
            raise ValueError("Configure portal login first")
        value = await self.monitor.async_control_snapshot()
        if not self._fresh(value) or type(value.get("dispatching")) is not bool:
            raise ValueError("A fresh portal observation and dispatch state are required")
        self.latest = value
        return value

    async def start(self, action, power, duration, target_soc):
        request = build_request(action, power, duration, target_soc)
        if self.lock.locked():
            raise ValueError("Another portal action is in progress")
        async with self.lock:
            before = await self._snapshot()
            await self.observe(before)
            if before["dispatching"]:
                raise ValueError("An existing dispatch is active; stop it before starting another")
            if self.pending:
                raise ValueError("Previous command outcome is unresolved; refresh status or use Stop")
            soc = before.get("soc")
            if (
                soc is None
                or (action == "charge" and soc >= target_soc)
                or (action == "discharge" and soc <= target_soc)
            ):
                raise ValueError("SOC target is already reached or current SOC is unavailable")
            start = self.clock()
            self.record = {}
            self._state, self.error, self.mode_verified = "submitting", None, False
            await self._save(
                phase="submitting",
                action=action,
                power=power,
                duration=duration,
                target_soc=target_soc,
                start=start,
                end=start + duration * 60,
                mode_before=before.get("working_mode"),
            )
            try:
                await self.monitor.client.send_control(self.monitor.site_id, request)
            except PortalError as err:
                self._state = "uncertain" if err.unknown else "rejected"
                self.error = str(err)
                await self._save(phase=self._state)
                raise
            self._state = "awaiting_confirmation"
            await self._save(phase="awaiting_confirmation")
            try:
                await self.observe(await self._snapshot())
            except (PortalError, ValueError):
                self.error = "Request accepted; fresh dispatch confirmation is pending"

    async def stop(self):
        if self.lock.locked():
            raise ValueError("Another portal action is in progress")
        async with self.lock:
            before = await self._snapshot()
            if before["dispatching"] and not self._immediate(before):
                raise ValueError("Stop only releases an immediate charge/discharge, not another dispatch source")
            if not before["dispatching"] and not self.pending:
                await self.observe(before)
                return
            # Stop is an explicit owner action, including an immediate action from the app.
            if not self.pending:
                now = self.clock()
                self.record = {
                    "action": before["dispatch_action"].lower(),
                    "power": int((before.get("dispatch_power_limit_kw") or 0.5) * 1000),
                    "duration": 1,
                    "target_soc": 100 if before["dispatch_action"] == "Charge" else 10,
                    "start": now,
                    "end": now,
                    "mode_before": before.get("working_mode"),
                }
            self._state, self.error = "stopping", None
            await self._save(phase="stopping", stop_at=self.clock())
            try:
                await self.monitor.client.send_control(self.monitor.site_id, {"strategy": "Standby"})
            except PortalError as err:
                self._state, self.error = "uncertain", str(err)
                await self._save(phase="uncertain")
                raise
            try:
                await self.observe(await self._snapshot())
            except (PortalError, ValueError):
                self.error = "Stop sent; release is not yet confirmed"

    async def observe(self, value):
        if not self._fresh(value):
            return
        self.latest = value
        active = value.get("dispatching")
        if type(active) is not bool:
            self._state = "unknown"
            return
        # Observations older than submission cannot confirm a new command or release.
        observed = datetime.fromisoformat(value["observed_at"]).timestamp()
        if self.pending and observed < max(self.record.get("start", 0), self.record.get("stop_at", 0)):
            return
        if active:
            if self.record.get("phase") == "stopping":
                self._state = "stopping"
            elif self.pending and not self._matches(value):
                self._state = "external_dispatch"
            elif self._immediate(value):
                self._state = "charging" if value["dispatch_action"] == "Charge" else "discharging"
                if self.pending:
                    if self.clock() > self.record["end"] + 60:
                        self._state = "overdue"
                        self.error = "Dispatch continues beyond requested duration; use Stop or the AlphaESS app"
                    if self.record.get("phase") != "active":
                        await self._save(phase="active")
            else:
                self._state = "external_dispatch"
            return
        phase = self.record.get("phase")
        if (
            not self.record.get("stop_at")
            and phase in {"submitting", "awaiting_confirmation", "uncertain"}
            and self.clock() < self.record["start"] + 120
        ):
            self._state = "awaiting_confirmation" if phase != "uncertain" else "uncertain"
            return
        self._state = (
            "not_confirmed"
            if not self.record.get("stop_at") and phase in {"submitting", "awaiting_confirmation", "uncertain"}
            else "idle"
        )
        self.error = None
        before, after = self.record.get("mode_before"), value.get("working_mode")
        self.mode_verified = before is not None and after == before
        if phase and before is not None and after is not None and before != after:
            self._state = "mode_changed"
            self.error = "Dispatch is inactive but working mode differs; check the AlphaESS app"
        if self.pending:
            await self._save(phase="completed")

    async def close(self):
        # Unload cannot cancel/replay a battery action. Wait only for an in-flight request.
        async with self.lock:
            pass
