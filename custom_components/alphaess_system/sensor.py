"""Essential measurements and explicit command uncertainty."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory

from .diagnostics import portal_diagnostics
from .entity import SystemEntity
from .model import DOMAIN, ENERGY

METRICS = {
    "soc": ("Battery SOC", "%", SensorDeviceClass.BATTERY),
    "battery_power": ("Battery Power", "W", SensorDeviceClass.POWER),
    "grid_power": ("Grid Power", "W", SensorDeviceClass.POWER),
    "home_power": ("Home Power", "W", SensorDeviceClass.POWER),
    "solar_power": ("Solar Power", "W", SensorDeviceClass.POWER),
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
    async_add_entities([Reading(coordinator, key) for key in METRICS] + [Status(coordinator), LastUpdate(coordinator), PortalStatus(runtime)])


class PortalStatus(SystemEntity, SensorEntity):
    """One diagnostic sensor, independently updated, with allowlisted site data."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime):
        super().__init__(runtime.portal if runtime.portal is not None else runtime.coordinator, "portal_monitor", "Portal Monitor")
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
    def __init__(self, coordinator, key):
        name, unit, device_class = METRICS[key]
        super().__init__(coordinator, key, name)
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = (
            SensorStateClass.TOTAL_INCREASING
            if key in ENERGY
            else SensorStateClass.MEASUREMENT
            if key != "capacity"
            else None
        )

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self.key)

    @property
    def available(self):
        return super().available and self.native_value is not None


class Status(SystemEntity, SensorEntity):
    def __init__(self, coordinator):
        super().__init__(coordinator, "control_status", "Control Status")

    @property
    def available(self):
        return True  # Keep uncertainty visible even if telemetry is unavailable.

    @property
    def native_value(self):
        return self.coordinator.controller.state

    @property
    def extra_state_attributes(self):
        controller = self.coordinator.controller
        record = controller.record
        return {
            "action": record.get("action"),
            "starts_at": record.get("start"),
            "ends_at": record.get("end"),
            "target_soc": record.get("target_soc"),
            "requested_power_w": record.get("payload", {})
            .get("chargeTimeList" if record.get("action") == "charge" else "dischargeTimeList", [{}])[0]
            .get("chargePower"),
            "last_error": controller.error,
            "execution_confirmed": False,
            "telemetry_available": self.coordinator.last_update_success,
            "site_readings_source": self.coordinator.entry.data["site_scope"],
        }


class LastUpdate(SystemEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator):
        super().__init__(coordinator, "last_update", "Last Successful Update")

    @property
    def native_value(self):
        return self.coordinator.last_success
