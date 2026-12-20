"""One master read: net signed phase powers, then split directions downstream."""

import logging
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError
from .model import numeric
from .rolling import RollingPower


def phase_grid(raw):
    detail = raw.get("pgridDetail") if isinstance(raw, dict) else None
    if not isinstance(detail, dict):
        raise ValueError("Master phase-meter readings are missing")
    phases = [numeric(detail.get("pmeterL" + str(i))) for i in (1, 2, 3)]
    if any(value is None for value in phases):
        raise ValueError("All three valid phase readings are required")
    net = numeric(sum(phases))
    if net is None:
        raise ValueError("Invalid phase total")
    reported = numeric(raw.get("pgrid"))
    return {
        "grid_w": net,
        **{"phase_l" + str(i) + "_w": value for i, value in enumerate(phases, 1)},
        "reported_grid_w": reported,
        "reported_net_difference_w": net - reported if reported is not None else None,
    }


class GridCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        self.entry, self.client = entry, client
        self.rolling = RollingPower()
        self.last_success = None
        self.failures = 0
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name="AlphaESS Master Phase Meter",
            config_entry=entry,
            update_interval=timedelta(seconds=60),
        )

    async def _async_update_data(self):
        try:
            body = await self.client.call("getLastPowerData", {"sysSn": self.entry.data["master"]})
            data = phase_grid(body.get("data"))
        except ApiError:
            if self.client.blocked:
                raise ConfigEntryAuthFailed("Official API credentials need attention") from None
            self.failures += 1
            self.update_interval = timedelta(seconds=min(900, 60 * 2 ** min(self.failures, 4)))
            raise UpdateFailed("Master phase-meter read failed; no zero substituted") from None
        except ValueError as err:
            self.failures += 1
            self.update_interval = timedelta(seconds=min(900, 60 * 2 ** min(self.failures, 4)))
            raise UpdateFailed(str(err)) from None
        now = dt_util.utcnow()
        # Endpoint has no observation time. Label receipt time honestly and never
        # attach these grid samples to the portal's unrelated observation time.
        data.update(observed_at=now.isoformat(), timestamp_basis="retrieved_at")
        self.rolling.add(data, now=now.timestamp())
        self.last_success = now
        self.failures = 0
        self.update_interval = timedelta(seconds=60)
        return data
