"""Small system-level action surface; no arbitrary API calls."""

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .model import DOMAIN

DEFAULTS = {"duration": 15, "charge_power": 500, "discharge_power": 500, "charge_soc": 90, "discharge_soc": 10}


def resolve(hass, entry_id=None):
    runtimes = hass.data.get(DOMAIN, {})
    if entry_id in runtimes:
        return runtimes[entry_id]
    if entry_id is None and len(runtimes) == 1:
        return next(iter(runtimes.values()))
    raise HomeAssistantError("Choose a loaded AlphaESS System entry")


async def execute(runtime, action, values=None):
    raise HomeAssistantError("This hybrid milestone is read-only. Use the AlphaESS app for battery control.")


def register(hass):
    schema = vol.Schema(
        {
            vol.Optional("config_entry_id"): cv.string,
            vol.Optional("power"): vol.All(int, vol.Range(min=1, max=5000)),
            vol.Optional("duration"): vol.All(int, vol.Range(min=15, max=720)),
            vol.Optional("target_soc"): vol.All(vol.Coerce(float), vol.Range(min=10, max=100)),
        }
    )

    def handler(action):
        async def handle(call):
            runtime = resolve(hass, call.data.get("config_entry_id"))
            return await execute(runtime, action, call.data)

        return handle

    for action in ("charge", "discharge", "cancel"):
        if not hass.services.has_service(DOMAIN, action):
            hass.services.async_register(
                DOMAIN,
                action,
                handler(action),
                schema=schema if action != "cancel" else vol.Schema({vol.Optional("config_entry_id"): cv.string}),
                supports_response=SupportsResponse.OPTIONAL,
            )

    async def preview(call):
        runtime = resolve(hass, call.data.get("config_entry_id"))
        return {
            "state": runtime.controller.state,
            "execution_confirmed": False,
            "warning": "Read-only hybrid milestone; no control request will be sent.",
        }

    if not hass.services.has_service(DOMAIN, "preview"):
        hass.services.async_register(
            DOMAIN,
            "preview",
            preview,
            schema=schema.extend({vol.Required("action"): vol.In(("charge", "discharge"))}),
            supports_response=SupportsResponse.ONLY,
        )
