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
    unsubscribe: object = None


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
    # Keep the recovery/cancel surface available even if a follower is offline.
    # Ordinary refresh marks telemetry unavailable and starts reauth as needed;
    # failing setup here would prevent an earlier action's expiry cleanup.
    await coordinator.async_refresh()
    runtime = Runtime(coordinator, controller, {k: entry.options.get(k, v) for k, v in DEFAULTS.items()})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    register(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def maintain(now):
        soc = coordinator.fresh_soc(dt_util.utcnow(), controller.record.get("start"))
        try:
            await controller.tick(dt_util.now(), soc)
        except (ApiError, OSError, ValueError):
            controller.error = (
                "Schedule read unavailable; cleanup read will retry with backoff."
                if controller.record.get("phase") == "stop_pending"
                else "Cleanup was not confirmed. Check the vendor app and use Cancel before another action."
            )
            _LOGGER.error("AlphaESS temporary-action cleanup was not confirmed; manual attention required")
        coordinator.async_update_listeners()

    runtime.unsubscribe = async_track_time_interval(hass, maintain, timedelta(seconds=30))
    entry.async_on_unload(runtime.unsubscribe)
    # Startup itself performs no writes. Recovery cleanup runs on the timer
    # only for a durable prior action, never for a new installation.
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime = hass.data[DOMAIN][entry.entry_id]
    runtime.unsubscribe()
    await runtime.controller.close()
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        for action in ("charge", "discharge", "cancel", "preview"):
            hass.services.async_remove(DOMAIN, action)
    return True
