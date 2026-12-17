"""Hybrid monitoring milestone; legacy periodic control is never resumed."""

import hashlib
from dataclasses import dataclass

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import journal
from .actions import DEFAULTS, register
from .api import ApiClient
from .coordinator import Coordinator
from .model import DOMAIN
from .portal import PortalClient
from .portal_monitor import PortalMonitor, ReadOnlyController

PLATFORMS = ["sensor", "number", "button"]


@dataclass
class Runtime:
    coordinator: Coordinator
    controller: ReadOnlyController
    settings: dict
    unsubscribe: object = None
    portal: PortalMonitor | None = None


async def async_setup_entry(hass, entry):
    client = ApiClient(async_get_clientsession(hass), entry.data["app_id"], entry.data["app_secret"])
    coordinator = Coordinator(hass, entry, client)
    key = hashlib.sha256((entry.data["app_id"] + entry.data["master"]).encode()).hexdigest()
    filename = hass.config.path(".storage", DOMAIN + "_" + key + ".json")
    invalid = False
    try:
        record = await hass.async_add_executor_job(journal.load, filename)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        record, invalid = {}, True
    controller = ReadOnlyController(record, invalid)
    if controller.state == "legacy_action_needs_review":
        ir.async_create_issue(hass, DOMAIN, "legacy_action_" + entry.entry_id, is_fixable=False, severity=ir.IssueSeverity.WARNING, translation_key="legacy_action")
    coordinator.controller = controller
    # Read-only migration: no old writer, no timer, and no journal mutation.
    await coordinator.async_refresh()
    runtime = Runtime(coordinator, controller, {k: entry.options.get(k, v) for k, v in DEFAULTS.items()})
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    if entry.data.get("portal_username") and entry.data.get("portal_password"):
        async def persist_session(value):
            hass.config_entries.async_update_entry(entry, data={**entry.data, "portal_session": value})

        portal_client = PortalClient(async_get_clientsession(hass), entry.data["portal_username"], entry.data["portal_password"], entry.data["master"], entry.data["follower"], stored=entry.data.get("portal_session"), persist=persist_session)
        runtime.portal = PortalMonitor(hass, entry, portal_client)
    register(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if runtime.portal is not None:
        # Optional cloud discovery cannot delay the working OpenAPI entities.
        entry.async_create_background_task(hass, runtime.portal.async_refresh(), "AlphaESS portal initial refresh")
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime = hass.data[DOMAIN][entry.entry_id]
    if runtime.unsubscribe:
        runtime.unsubscribe()
    await runtime.controller.close()
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        for action in ("charge", "discharge", "cancel", "preview"):
            hass.services.async_remove(DOMAIN, action)
    return True
