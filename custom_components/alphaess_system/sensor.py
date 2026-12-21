"""Essential measurements and explicit command uncertainty."""

from datetime import UTC, datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval

from .diagnostics import portal_diagnostics
from .entity import SystemEntity
from .model import DOMAIN, ENERGY, numeric
from .rolling import directional

LIVE_FIELDS = {
    "soc": "soc",
    "battery_power": "battery_w",
    "grid_power": "grid_w",
    "home_power": "home_w",
    "solar_power": "solar_w",
    "grid_import_power": "grid_w",
    "grid_export_power": "grid_w",
}
GRID_FIELDS = {"grid_power", "grid_import_power", "grid_export_power"}

METRICS = {
    "soc": ("Battery SOC", "%", SensorDeviceClass.BATTERY),
    "battery_power": ("Net Battery Power (Latest)", "W", SensorDeviceClass.POWER),
    "grid_power": ("Net Grid Power (Latest)", "W", SensorDeviceClass.POWER),
    "grid_import_power": ("Grid Import Power (Latest)", "W", SensorDeviceClass.POWER),
    "grid_export_power": ("Grid Export Power (Latest)", "W", SensorDeviceClass.POWER),
    "home_power": ("AlphaESS-reported Home Power", "W", SensorDeviceClass.POWER),
    "solar_power": ("AlphaESS-reported Solar Power", "W", SensorDeviceClass.POWER),
    "capacity": ("Installed Capacity", "kWh", SensorDeviceClass.ENERGY_STORAGE),
    "daily_solar": ("Daily Solar Generation", "kWh", SensorDeviceClass.ENERGY),
    "daily_import": ("Daily Grid Import", "kWh", SensorDeviceClass.ENERGY),
    "daily_export": ("Daily Grid Export", "kWh", SensorDeviceClass.ENERGY),
    "daily_charge": ("Daily Battery Charge", "kWh", SensorDeviceClass.ENERGY),
    "daily_discharge": ("Daily Battery Discharge", "kWh", SensorDeviceClass.ENERGY),
    "daily_grid_charge": ("Daily Battery Charge from Grid", "kWh", SensorDeviceClass.ENERGY),
}


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator
    async_add_entities(
        [Reading(runtime, key) for key in METRICS]
        + [
            RollingReading(runtime, key, name)
            for key, name in (
                ("battery", "Net Battery Power"),
                ("grid_import", "Grid Import Power"),
                ("grid_export", "Grid Export Power"),
            )
        ]
        + [
            Status(runtime),
            LastUpdate(runtime.portal if runtime.portal is not None else coordinator),
            PortalStatus(runtime),
        ]
    )


class PortalStatus(SystemEntity, SensorEntity):
    """One diagnostic sensor, independently updated, with allowlisted site data."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime):
        super().__init__(
            runtime.portal if runtime.portal is not None else runtime.coordinator, "portal_monitor", "Portal Monitor"
        )
        self.portal = runtime.portal

    @property
    def available(self):
        return True  # Keep disconnected/unconfigured state visible.

    @property
    def native_value(self):
        return self.portal.health if self.portal is not None else "not_configured"

    @property
    def extra_state_attributes(self):
        return portal_diagnostics(self.portal)


class Reading(SystemEntity, SensorEntity):
    def __init__(self, runtime, key):
        name, unit, device_class = METRICS[key]
        self.source = getattr(runtime, "grid", None) if key in GRID_FIELDS else runtime.portal
        coordinator = self.source if key in LIVE_FIELDS and self.source is not None else runtime.coordinator
        super().__init__(coordinator, key, name)
        self.runtime = runtime
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        if key in {"home_power", "solar_power"}:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_enabled_default = False
        self._attr_state_class = (
            SensorStateClass.TOTAL_INCREASING
            if key in ENERGY
            else SensorStateClass.MEASUREMENT
            if key != "capacity"
            else None
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.key in LIVE_FIELDS:
            # Re-evaluate freshness even if polling stalls or backs off.
            self.async_on_remove(
                async_track_time_interval(self.hass, self._async_update_freshness, timedelta(seconds=30))
            )

    @callback
    def _async_update_freshness(self, now: datetime) -> None:
        """Expire old latest readings locally, without requesting cloud data."""
        self.async_write_ha_state()

    @property
    def native_value(self):
        if self.key in LIVE_FIELDS:
            if self.source is None:
                return None
            value = numeric((self.source.data or {}).get(LIVE_FIELDS[self.key]))
            if self.key in ("grid_import_power", "grid_export_power"):
                return directional(value)[0 if self.key == "grid_import_power" else 1]
            return None if self.key == "home_power" and value is not None and value < 0 else value
        if self.key == "capacity":
            data = self.runtime.coordinator.entry.data
            caps = [numeric(data.get(role + "_capacity")) for role in ("master", "follower")]
            return sum(caps) if all(v is not None and v > 0 for v in caps) else None
        return (self.coordinator.data or {}).get(self.key)

    @property
    def available(self):
        if self.key == "capacity":
            return self.native_value is not None
        if self.key in LIVE_FIELDS and self.source is None:
            return False
        if self.key in LIVE_FIELDS:
            try:
                observed = datetime.fromisoformat((self.coordinator.data or {}).get("observed_at", ""))
                if observed.tzinfo is None or not -30 <= (datetime.now(UTC) - observed).total_seconds() <= 180:
                    return False
            except (TypeError, ValueError):
                return False
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self):
        if self.key in LIVE_FIELDS:
            return {
                "measurement_source": "official_master_phase_sum" if self.key in GRID_FIELDS else "portal_whole_home",
                **(
                    {
                        key: (self.coordinator.data or {}).get(key)
                        for key in (
                            "phase_l1_w",
                            "phase_l2_w",
                            "phase_l3_w",
                            "reported_grid_w",
                            "reported_net_difference_w",
                            "timestamp_basis",
                        )
                    }
                    if self.key in GRID_FIELDS
                    else {}
                ),
                "observed_at": (self.coordinator.data or {}).get("observed_at"),
                **(
                    {"measurement_note": "AlphaESS does not meter the separate SolaX solar; not a complete household reading"}
                    if self.key in {"home_power", "solar_power"}
                    else {}
                ),
            }
        return {
            "measurement_source": "configured_capacities" if self.key == "capacity" else "official_api_daily_counters"
        }


class RollingReading(SystemEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = "W"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, runtime, key, name):
        source = getattr(runtime, "grid", None) if key in {"grid_import", "grid_export"} else runtime.portal
        super().__init__(
            source if source is not None else runtime.coordinator,
            key + "_power_15m",
            name + " (15 min Rolling Average)",
        )
        self.portal = source
        self.metric = key

    def _summary(self):
        return (
            self.portal.rolling.summary(self.metric)
            if self.portal is not None
            else {"mean": None, "quality": "not_configured", "sample_count": 0}
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        # Expire historical windows even while network polling is backing off.
        # This only updates local entity state; it never requests cloud data.
        self.async_on_remove(
            async_track_time_interval(self.hass, self._async_update_window, timedelta(seconds=30))
        )

    @callback
    def _async_update_window(self, now: datetime) -> None:
        """Refresh local window state on HA's event loop, never its executor."""
        self.async_write_ha_state()

    @property
    def native_value(self):
        return self._summary()["mean"]

    @property
    def available(self):
        return self.native_value is not None

    @property
    def extra_state_attributes(self):
        return {
            **{key: value for key, value in self._summary().items() if key != "mean"},
            "measurement_source": "official_master_phase_sum"
            if self.metric in {"grid_import", "grid_export"}
            else "portal_whole_home",
            "timestamp_basis": "retrieved_at" if self.metric in {"grid_import", "grid_export"} else "observed_at",
        }


class Status(SystemEntity, SensorEntity):
    def __init__(self, runtime):
        super().__init__(
            runtime.portal if runtime.portal is not None else runtime.coordinator, "control_status", "Control Status"
        )
        self.runtime = runtime

    @property
    def available(self):
        return True  # Keep uncertainty visible even if telemetry is unavailable.

    @property
    def native_value(self):
        return self.runtime.controller.state

    @property
    def extra_state_attributes(self):
        controller = self.runtime.controller
        record = controller.record
        return {
            "last_request_action": record.get("action"),
            "last_request_at_epoch": record.get("start"),
            "last_request_end_epoch": record.get("end"),
            "last_request_target_soc": record.get("target_soc"),
            "last_request_power_w": record.get("power"),
            "last_request_phase": record.get("phase"),
            "last_error": controller.error,
            "execution_confirmed": controller.execution_confirmed,
            "normal_mode_verified": controller.mode_verified,
            "observed_at": (controller.latest or {}).get("observed_at"),
            "dispatching": (controller.latest or {}).get("dispatching"),
            "dispatch_action": (controller.latest or {}).get("dispatch_action"),
            "working_mode": (controller.latest or {}).get("working_mode"),
            "battery_power_w": (controller.latest or {}).get("battery_w"),
        }


class LastUpdate(SystemEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator):
        super().__init__(coordinator, "last_update", "Last Successful Update")

    @property
    def native_value(self):
        return self.coordinator.last_success
