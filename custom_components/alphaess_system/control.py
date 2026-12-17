"""Durable master-only temporary control; API acceptance is not execution."""

import asyncio
from datetime import datetime

from .api import ApiError
from .model import build_schedule, numeric


class Controller:
    def __init__(self, client, master, persist, record=None):
        self.client, self.master, self.persist = client, master, persist
        self.record = record or {}
        self.lock = asyncio.Lock()
        self.state = {
            "accepted": "scheduled",
            "idle": "idle",
            "start_rejected": "rejected",
            "external_change": "external_change",
        }.get(self.record.get("phase"), "unknown" if self.record else "idle")
        self.error = None

    async def _save(self, record):
        # Must reach durable storage before any side effect.
        await self.persist(record)
        self.record = record

    async def start(self, action, power, duration, soc, now):
        async with self.lock:
            if self.record.get("phase") in ("accepted", "start_attempted", "stop_attempted"):
                raise ValueError("Cancel the previous or uncertain action before starting another")
            window = build_schedule(self.master, action, power, duration, soc, now)
            record = {
                "phase": "start_attempted",
                "action": action,
                "target_soc": soc,
                "start": window["start"].isoformat(),
                "end": window["end"].isoformat(),
                "payload": window["payload"],
            }
            await self._save(record)
            self.state, self.error = "unknown", None
            try:
                await self.client.call("setTimeChargeBySn", record["payload"], not_after=window["start"].timestamp())
            except ApiError as err:
                self.error = str(err)
                if not err.unknown:
                    await self._save({**record, "phase": "start_rejected"})
                    self.state = "rejected"
                raise
            await self._save({**record, "phase": "accepted"})
            self.state = "scheduled"

    async def cancel(self):
        async with self.lock:
            await self._stop()

    async def _stop(self):
        if not self.record.get("payload") or self.record.get("phase") in ("idle", "start_rejected", "external_change"):
            return
        payload = {**self.record["payload"], "sysSn": self.master, "gridChargeCycle": 0, "ctrDisCycle": 0}
        await self._save({**self.record, "phase": "stop_attempted"})
        self.state = "unknown"
        try:
            current = (await self.client.call("getTimeChargeBySn", {"sysSn": self.master}))["data"]
            if not isinstance(current, dict):
                raise ApiError("Cleanup needs a readable current schedule; no disable was sent")
            keys = ("beginTime", "endTime", "chargePower", "chargeLimit")

            def periods(body, name):
                value = body.get(name)
                if not isinstance(value, list) or any(not isinstance(p, dict) for p in value):
                    return None
                return [{k: p.get(k) for k in keys} for p in value]

            if current.get("executeCycleType") != payload["executeCycleType"] or any(
                periods(current, name) != periods(payload, name) for name in ("chargeTimeList", "dischargeTimeList")
            ):
                await self._save({**self.record, "phase": "external_change"})
                self.state = "external_change"
                self.error = "Schedule changed outside this action; it was left untouched"
                raise ValueError(self.error)
            await self.client.call("setTimeChargeBySn", payload)
        except ApiError as err:
            self.error = str(err)
            raise
        await self._save({"phase": "idle"})
        self.state, self.error = "idle", None

    async def tick(self, now, soc=None):
        async with self.lock:
            phase = self.record.get("phase")
            if phase not in ("accepted", "start_attempted"):
                return
            start, end = (datetime.fromisoformat(self.record[k]) for k in ("start", "end"))
            if now >= end:
                await self._stop()
            elif phase == "accepted" and now >= start:
                self.state = "window_open_unverified"
                value = numeric(soc)
                if value is not None and 0 <= value <= 100:
                    target = self.record["target_soc"]
                    reached = value >= target if self.record["action"] == "charge" else value <= target
                    if reached:
                        await self._stop()
