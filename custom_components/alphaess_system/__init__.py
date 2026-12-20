"""OpenAPI telemetry with native portal one-shot controls."""

from dataclasses import dataclass

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .actions import DEFAULTS, register
from .api import ApiClient
from .coordinator import Coordinator
from .dispatch import Controller
from .grid import GridCoordinator
from .model import DOMAIN
from .portal import PortalClient
from .portal_monitor import PortalMonitor

PLATFORMS = ["sensor", "number", "button"]


@dataclass
class Runtime:
    coordinator: Coordinator
    controller: Controller
    settings: dict
    portal: PortalMonitor | None = None
    grid: GridCoordinator | None = None


async def async_setup_entry(hass, entry):
    # Remove the obsolete repair only. Never load, execute or delete old journals.
    ir.async_delete_issue(hass, DOMAIN, "legacy_action_" + entry.entry_id)
    client = ApiClient(async_get_clientsession(hass), entry.data["app_id"], entry.data["app_secret"])
    coordinator = Coordinator(hass, entry, client)
    await coordinator.async_refresh()
    grid = GridCoordinator(hass, entry, client)
    portal = None
    if entry.data.get("portal_username") and entry.data.get("portal_password"):

        async def persist_session(value):
            hass.config_entries.async_update_entry(entry, data={**entry.data, "portal_session": value})

        portal_client = PortalClient(
            async_get_clientsession(hass),
            entry.data["portal_username"],
            entry.data["portal_password"],
            entry.data["master"],
            entry.data["follower"],
            stored=entry.data.get("portal_session"),
            persist=persist_session,
        )
        portal = PortalMonitor(hass, entry, portal_client)

    async def persist_action(value):
        hass.config_entries.async_update_entry(entry, data={**entry.data, "portal_action": value})

    controller = Controller(portal, persist_action, record=entry.data.get("portal_action"))
    if portal is not None:
        portal.controller = controller
    runtime = Runtime(coordinator, controller, {k: entry.options.get(k, v) for k, v in DEFAULTS.items()}, portal, grid)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    register(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if portal is not None:
        entry.async_create_background_task(hass, portal.async_refresh(), "AlphaESS portal initial refresh")
    entry.async_create_background_task(hass, grid.async_refresh(), "AlphaESS phase meter initial refresh")
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime = hass.data[DOMAIN][entry.entry_id]
    await runtime.controller.close()
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        for action in ("charge", "discharge", "stop", "cancel", "preview"):
            hass.services.async_remove(DOMAIN, action)
    return True
