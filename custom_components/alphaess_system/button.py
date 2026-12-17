"""Three system controls, with no follower duplicates or duration presets."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from .actions import execute
from .entity import SystemEntity
from .model import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            Action(runtime, key, name)
            for key, name in (
                ("charge", "Start Charge"),
                ("discharge", "Start Discharge"),
                ("cancel", "Stop Charge or Discharge"),
            )
        ]
    )


class Action(SystemEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, runtime, key, name):
        super().__init__(runtime.portal if runtime.portal is not None else runtime.coordinator, key, name)
        self.runtime = runtime

    @property
    def available(self):
        return self.runtime.controller.can_stop if self.key == "cancel" else self.runtime.controller.can_start

    async def async_press(self):
        await execute(self.runtime, self.key)
