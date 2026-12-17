"""Local action inputs; edits do not send battery commands."""

import math

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .entity import SystemEntity
from .model import DOMAIN

INPUTS = {
    "duration": ("Duration", "min", 15, 720, 15),
    "charge_power": ("Charge Power", "W", 1, 5000, 1),
    "discharge_power": ("Discharge Power", "W", 1, 5000, 1),
    "charge_soc": ("Charge Target SOC", "%", 10, 100, 1),
    "discharge_soc": ("Discharge Target SOC", "%", 10, 100, 1),
}


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([Input(runtime, key) for key in INPUTS])


class Input(SystemEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, runtime, key):
        name, unit, minimum, maximum, step = INPUTS[key]
        super().__init__(runtime.coordinator, key, name)
        self.runtime = runtime
        self._attr_native_unit_of_measurement = unit
        self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = minimum, maximum, step

    @property
    def available(self):
        return False  # Retained for upgrade identity; controls return in a later milestone.

    @property
    def native_value(self):
        return self.runtime.settings[self.key]

    async def async_set_native_value(self, value):
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value != int(value)
            or not self.native_min_value <= value <= self.native_max_value
            or (self.key == "duration" and value % 15)
        ):
            raise HomeAssistantError("Choose a whole value within the input limits; duration uses 15-minute steps")
        self.runtime.settings[self.key] = int(value)
        self.hass.config_entries.async_update_entry(self.coordinator.entry, options=dict(self.runtime.settings))
        self.async_write_ha_state()
