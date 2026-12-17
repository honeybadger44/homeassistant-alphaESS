"""Independent read-only portal coordinator; no writes or source switching."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .portal import PortalError, normalize_status, working_mode


class PortalMonitor(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        self.entry, self.client = entry, client
        self.site_id = None
        self.health, self.last_success = "connecting", None
        self.mode, self.settings_due, self.failures = None, 0, 0
        self._reauth_started = False
        self._notified_health = None
        self.controller = None
        self.settings_error = None
        self.io_lock = asyncio.Lock()
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name="AlphaESS Portal Monitor",
            config_entry=entry,
            update_interval=timedelta(minutes=5),
        )

    def _async_refresh_finished(self):
        if self.health != self._notified_health:
            self._notified_health = self.health
            self.async_update_listeners()

    async def _async_update_data(self):
        async with self.io_lock:
            result = await self._read_snapshot()
        if self.controller is not None and not self.controller.lock.locked():
            await self.controller.observe(result)
        return result

    async def async_control_snapshot(self):
        async with self.io_lock:
            result = await self._read_snapshot(settings=True)
        self.async_set_updated_data(result)
        return result

    def async_command_finished(self):
        if self.last_update_success:
            self.update_interval = timedelta(
                seconds=60 if self.controller.pending or (self.data or {}).get("dispatching") else 300
            )
            # Reschedule with the faster interval without inventing new samples.
            self.async_set_updated_data(self.data)
        else:
            self.async_update_listeners()

    async def _read_snapshot(self, settings=False):
        try:
            if self.site_id is None:
                # Validate the pair even when a previous setup saved a site ID.
                self.site_id = await self.client.discover_site()
            result = normalize_status(await self.client.read_status(self.site_id))
            now = dt_util.utcnow()
            if (settings and self.settings_error is None) or now.timestamp() >= self.settings_due:
                try:
                    self.mode = working_mode(await self.client.read_settings(self.site_id))
                    self.settings_error = None
                except PortalError as err:
                    if err.auth:
                        raise
                    # Observational mode data must not prevent an explicit Stop.
                    self.mode, self.settings_error = None, str(err)
                self.settings_due = now.timestamp() + 1800
            result["working_mode"] = self.mode
        except PortalError as err:
            self.health = "authentication_required" if err.auth else "unavailable"
            if err.auth and not self._reauth_started:
                self.entry.async_start_reauth(self.hass, data={"reauth_backend": "portal"})
                self._reauth_started = True
            self.failures += 1
            self.update_interval = timedelta(seconds=min(1800, 300 * 2 ** min(self.failures, 3)))
            if settings:
                self.last_update_success = False
                self.async_update_listeners()
                raise
            raise UpdateFailed(str(err)) from None
        self.health, self.failures = "connected", 0
        self.last_success = now
        self.update_interval = timedelta(
            seconds=60
            if result.get("dispatching") or (self.controller is not None and self.controller.pending)
            else 300
        )
        return result
