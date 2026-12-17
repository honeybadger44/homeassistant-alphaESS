"""Independent read-only portal coordinator; no writes or source switching."""

import logging
from datetime import timedelta

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .portal import PortalError, normalize_status, working_mode


class ReadOnlyController:
    """Compatibility surface which never instantiates the old schedule writer."""

    def __init__(self, record=None, invalid=False):
        self.record = record or {}
        unresolved = invalid or self.record.get("phase", "idle") != "idle"
        self.state = "legacy_action_needs_review" if unresolved else "read_only"
        self.error = (
            "Check schedules and operating mode in the AlphaESS app; the saved journal is untouched"
            if unresolved
            else None
        )

    async def close(self):
        pass


class PortalMonitor(DataUpdateCoordinator):
    def __init__(self, hass, entry, client):
        self.entry, self.client = entry, client
        self.site_id = None
        self.health, self.last_success = "connecting", None
        self.mode, self.settings_due, self.failures = None, 0, 0
        self._reauth_started = False
        self._notified_health = None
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
        try:
            if self.site_id is None:
                # Validate the pair even when a previous setup saved a site ID.
                self.site_id = await self.client.discover_site()
            result = normalize_status(await self.client.read_status(self.site_id))
            now = dt_util.utcnow()
            if now.timestamp() >= self.settings_due:
                # A settings failure is recorded, never silently treated as known mode.
                self.mode = working_mode(await self.client.read_settings(self.site_id))
                self.settings_due = now.timestamp() + 1800
            result["working_mode"] = self.mode
        except PortalError as err:
            self.health = "authentication_required" if err.auth else "unavailable"
            if err.auth and not self._reauth_started:
                self.entry.async_start_reauth(self.hass, data={"reauth_backend": "portal"})
                self._reauth_started = True
            self.failures += 1
            self.update_interval = timedelta(seconds=min(1800, 300 * 2 ** min(self.failures, 3)))
            raise UpdateFailed(str(err)) from None
        self.health, self.failures = "connected", 0
        self.last_success = now
        self.update_interval = timedelta(minutes=5)
        return result
