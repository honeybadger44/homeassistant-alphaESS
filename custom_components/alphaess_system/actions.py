"""System-level immediate actions and a side-effect-free payload preview."""

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .dispatch import build_request
from .model import DOMAIN
from .portal import PortalError

DEFAULTS = {"duration": 5, "charge_power": 500, "discharge_power": 500, "charge_soc": 90, "discharge_soc": 10}


def resolve(hass, entry_id=None):
    runtimes = hass.data.get(DOMAIN, {})
    if entry_id in runtimes:
        return runtimes[entry_id]
    if entry_id is None and len(runtimes) == 1:
        return next(iter(runtimes.values()))
    raise HomeAssistantError("Choose a loaded AlphaESS System entry")


def inputs(runtime, action, values):
    return (
        values.get("power", runtime.settings[action + "_power"]),
        values.get("duration", runtime.settings["duration"]),
        values.get("target_soc", runtime.settings[action + "_soc"]),
    )


async def execute(runtime, action, values=None):
    try:
        if action in ("stop", "cancel"):
            await runtime.controller.stop()
        else:
            await runtime.controller.start(action, *inputs(runtime, action, values or {}))
    except (PortalError, ValueError) as err:
        raise HomeAssistantError(str(err)) from None
    finally:
        if runtime.portal is not None:
            runtime.portal.async_command_finished()
    latest = runtime.controller.latest or {}
    return {
        "state": runtime.controller.state,
        "execution_confirmed": runtime.controller.execution_confirmed,
        "battery_power_w": latest.get("battery_w"),
        "working_mode": latest.get("working_mode"),
    }


def register(hass):
    schema = vol.Schema(
        {
            vol.Optional("config_entry_id"): cv.string,
            vol.Optional("power"): vol.All(int, vol.Range(min=1, max=10000)),
            vol.Optional("duration"): vol.All(int, vol.Range(min=1, max=720)),
            vol.Optional("target_soc"): vol.All(vol.Coerce(float), vol.Range(min=10, max=100)),
        }
    )

    def handler(action):
        async def handle(call):
            return await execute(resolve(hass, call.data.get("config_entry_id")), action, call.data)

        return handle

    for action in ("charge", "discharge", "stop", "cancel"):
        if not hass.services.has_service(DOMAIN, action):
            hass.services.async_register(
                DOMAIN,
                action,
                handler(action),
                schema=schema
                if action in ("charge", "discharge")
                else vol.Schema({vol.Optional("config_entry_id"): cv.string}),
                supports_response=SupportsResponse.OPTIONAL,
            )

    async def preview(call):
        runtime = resolve(hass, call.data.get("config_entry_id"))
        try:
            request = build_request(call.data["action"], *inputs(runtime, call.data["action"], call.data))
        except ValueError as err:
            raise HomeAssistantError(str(err)) from None
        return {
            "request": request,
            "starts": "immediately",
            "warning": "Preview only. No command sent. Duration and SOC termination require commissioning on this installation.",
        }

    if not hass.services.has_service(DOMAIN, "preview"):
        hass.services.async_register(
            DOMAIN,
            "preview",
            preview,
            schema=schema.extend({vol.Required("action"): vol.In(("charge", "discharge"))}),
            supports_response=SupportsResponse.ONLY,
        )
