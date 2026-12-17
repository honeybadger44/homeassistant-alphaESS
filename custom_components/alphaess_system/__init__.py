"""Personal AlphaESS System integration."""

import hashlib
import logging
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import journal
from .actions import DEFAULTS, register
from .api import ApiClient, ApiError
from .control import Controller
from .coordinator import Coordinator
from .model import DOMAIN

PLATFORMS = ["sensor", "number", "button"]
_LOGGER = logging.getLogger(__name__)


@dataclass
class Runtime:
    coordinator: Coordinator
    controller: Controller
    settings: dict


async def async_setup_entry(hass, entry):
    client = ApiClient(async_get_clientsession(hass), entry.data["app_id"], entry.data["app_secret"])
    coordinator = Coordinator(hass, entry, client)
    key = hashlib.sha256((entry.data["app_id"] + entry.data["master"]).encode()).hexdigest()
    filename = hass.config.path(".storage", DOMAIN + "_" + key + ".json")
    try:
        record = await hass.async_add_executor_job(journal.load, filename)
    except (OSError, ValueError, KeyError, TypeError):
        raise ConfigEntryNotReady("Action journal needs inspection before control can resume") from None

    async def persist(value):
        await hass.async_add_executor_job(journal.save, filename, value)

    controller = Controller(client, entry.data["master"], persist, record)
    coordinator.controller = controller
    await coordinator.async_config_entry_first_refresh()
    runtime = Runtime(coordinator, controller, {k: entry.options.get(k, v) for k, v in DEFAULTS.items()})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    register(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def maintain(now):
        fresh = (
            coordinator.last_success
            and (dt_util.utcnow() - coordinator.last_success).total_seconds() < 180
            and coordinator.last_update_success
        )
        soc = (coordinator.data or {}).get("soc") if fresh else None
        try:
            await controller.tick(dt_util.now(), soc)
        except (ApiError, OSError, ValueError):
            controller.error = "Cleanup was not confirmed. Check the vendor app and use Cancel before another action."
            _LOGGER.error("AlphaESS temporary-action cleanup was not confirmed; manual attention required")
        coordinator.async_update_listeners()

    entry.async_on_unload(async_track_time_interval(hass, maintain, timedelta(seconds=30)))
    # Startup itself performs no writes. Recovery cleanup runs on the timer
    # only for a durable prior action, never for a new installation.
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        for action in ("charge", "discharge", "cancel", "preview"):
            hass.services.async_remove(DOMAIN, action)
    return True
