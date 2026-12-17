"""Power every minute, energy every fifteen minutes; no configuration polling."""

import logging
import time
from datetime import datetime, timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError
from .model import ROLES, aggregate


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        self.entry, self.client = entry, client
        self.units, self.energy_due = {}, {}
        self.energy_denied = set()
        self.failures = 0
        self.last_success = None
        self.power_sample_at = {}
        self.controller = None
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name="AlphaESS System",
            config_entry=entry,
            update_interval=timedelta(seconds=60),
        )

    async def _async_update_data(self):
        today = dt_util.now().date().isoformat()
        units = {}
        power_sample_at = {}
        try:
            for role in ROLES:
                power_sample_at[role] = dt_util.utcnow()
                power = (await self.client.call("getLastPowerData", {"sysSn": self.entry.data[role]}))["data"]
                if not isinstance(power, dict):
                    raise ApiError("Missing power response")
                previous = self.units.get(role, {})
                units[role] = {"power": power, "energy": previous.get("energy", {}), "day": previous.get("day")}
            # Power first: do not put slow daily reads between master/follower.
            for role in ROLES:
                today = dt_util.now().date().isoformat()
                if role in self.energy_denied:
                    continue
                if self.energy_due.get(role, 0) <= time.time() or units[role].get("day") != today:
                    try:
                        energy = (
                            await self.client.call(
                                "getOneDateEnergyBySn", {"sysSn": self.entry.data[role], "queryDate": today}
                            )
                        )["data"]
                        units[role].update(energy=energy if isinstance(energy, dict) else {}, day=today)
                        self.energy_due[role] = time.time() + 900
                    except ApiError as err:
                        if err.code != 6017:
                            raise
                        self.energy_denied.add(role)
                        units[role].update(energy={}, day=today)
        except ApiError:
            if self.client.blocked:
                raise ConfigEntryAuthFailed("API credentials or binding need attention") from None
            self.failures += 1
            self.update_interval = timedelta(seconds=min(900, 60 * 2 ** min(self.failures, 4)))
            raise UpdateFailed("Telemetry read failed; polling backed off") from None
        self.units = units
        self.power_sample_at = power_sample_at
        self.failures = 0
        self.update_interval = timedelta(seconds=60)
        self.last_success = dt_util.utcnow()
        return aggregate(
            units,
            {r: self.entry.data[r + "_capacity"] for r in ROLES},
            self.entry.data["site_scope"],
            dt_util.now().date().isoformat(),
        )

    def fresh_soc(self, now, start):
        if not self.last_update_success or not start or len(self.power_sample_at) != 2:
            return None
        oldest = min(self.power_sample_at.values())
        if oldest < datetime.fromisoformat(start) or not 0 <= (now - oldest).total_seconds() < 180:
            return None
        return (self.data or {}).get("soc")
