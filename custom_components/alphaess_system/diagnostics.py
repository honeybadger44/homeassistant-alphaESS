"""Small explicit allowlist, never raw credentials, serials or request bodies."""

from .model import DOMAIN

PORTAL_FIELDS = ("status", "observed_at", "solar_w", "battery_w", "grid_w", "home_w", "soc", "dispatching", "dispatch_source", "dispatch_action", "dispatch_power_limit_kw", "grid_status", "working_mode")


def portal_diagnostics(portal):
    if portal is None:
        return {"health": "not_configured", "available": False}
    return {
        "health": portal.health,
        "available": portal.last_update_success,
        "retrieved_at": portal.last_success.isoformat() if portal.last_success else None,
        "mode_read_error": getattr(portal, "settings_error", None),
        **{key: (portal.data or {}).get(key) for key in PORTAL_FIELDS},
    }


async def async_get_config_entry_diagnostics(hass, entry):
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator, controller = runtime.coordinator, runtime.controller
    return {
        "telemetry_available": coordinator.last_update_success,
        "members": {
            role: {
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
            **{k: controller.record.get(k) for k in ("phase", "action", "start", "end", "target_soc", "power")},
        },
        "site_scope": entry.data.get("site_scope"),
        "execution_confirmed": getattr(controller, "execution_confirmed", False),
        "portal": portal_diagnostics(getattr(runtime, "portal", None)),
        "grid": {key:(runtime.grid.data or {}).get(key) for key in ("grid_w","phase_l1_w","phase_l2_w","phase_l3_w","reported_grid_w","reported_net_difference_w","observed_at","timestamp_basis")} if getattr(runtime,"grid",None) is not None else None,
    }
