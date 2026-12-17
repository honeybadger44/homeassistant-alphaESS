"""Small explicit allowlist, never raw credentials, serials or request bodies."""

from .model import DOMAIN


async def async_get_config_entry_diagnostics(hass, entry):
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator, controller = runtime.coordinator, runtime.controller
    return {
        "telemetry_available": coordinator.last_update_success,
        "members": {
            role: {
                "power": {k: value.get("power", {}).get(k) for k in ("soc", "pbat", "ppv", "pgrid", "pload")},
                "energy": {
                    k: value.get("energy", {}).get(k)
                    for k in ("epv", "eInput", "eOutput", "eCharge", "eDischarge", "eGridCharge")
                },
                "energy_day": value.get("day"),
            }
            for role, value in coordinator.units.items()
        },
        "control": {
            "state": controller.state,
            **{k: controller.record.get(k) for k in ("phase", "action", "start", "end", "target_soc")},
        },
        "site_scope": entry.data.get("site_scope"),
        "execution_confirmed": False,
    }
