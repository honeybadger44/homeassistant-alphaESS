"""Small system-level action surface; no arbitrary API calls."""

import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .api import ApiError
from .model import DOMAIN, build_schedule

DEFAULTS = {"duration": 15, "charge_power": 500, "discharge_power": 500, "charge_soc": 90, "discharge_soc": 10}


def resolve(hass, entry_id=None):
    runtimes = hass.data.get(DOMAIN, {})
    if entry_id in runtimes:
        return runtimes[entry_id]
    if entry_id is None and len(runtimes) == 1:
        return next(iter(runtimes.values()))
    raise HomeAssistantError("Choose a loaded AlphaESS System entry")


async def execute(runtime, action, values=None):
    values = values or {}
    try:
        if action == "cancel":
            await runtime.controller.cancel()
        else:
            power = values.get("power", runtime.settings[action + "_power"])
            duration = values.get("duration", runtime.settings["duration"])
            soc = values.get("target_soc", runtime.settings[action + "_soc"])
            await runtime.controller.start(action, power, duration, soc, dt_util.now())
    except (ApiError, ValueError) as err:
        raise HomeAssistantError(str(err)) from None
    except OSError:
        raise HomeAssistantError(
            "Action journal could not be saved; check Control Status before another command"
        ) from None
    finally:
        runtime.coordinator.async_update_listeners()
    return {"state": runtime.controller.state, "execution_confirmed": False}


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
        action = call.data["action"]
        try:
            window = build_schedule(
                runtime.controller.master,
                action,
                call.data.get("power", runtime.settings[action + "_power"]),
                call.data.get("duration", runtime.settings["duration"]),
                call.data.get("target_soc", runtime.settings[action + "_soc"]),
                dt_util.now(),
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from None
        return {
            "starts_at": window["start"].isoformat(),
            "ends_at": window["end"].isoformat(),
            "request": window["payload"],
            "warning": "Replaces master periodic schedule. Opposite-side period is disabled. Physical execution and working mode are unverified. Cleanup requires HA and API availability.",
        }

    if not hass.services.has_service(DOMAIN, "preview"):
        hass.services.async_register(
            DOMAIN,
            "preview",
            preview,
            schema=schema.extend({vol.Required("action"): vol.In(("charge", "discharge"))}),
            supports_response=SupportsResponse.ONLY,
        )
