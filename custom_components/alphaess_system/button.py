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
                ("cancel", "Cancel Temporary Action"),
            )
        ]
    )


class Action(SystemEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, runtime, key, name):
        super().__init__(runtime.coordinator, key, name)
        self.runtime = runtime

    @property
    def available(self):
        if self.key == "cancel":
            return self.runtime.controller.record.get("phase") in (
                "accepted",
                "start_attempted",
                "stop_pending",
                "stop_attempted",
            )
        return (
            super().available
            and not self.runtime.controller.client.blocked
            and self.runtime.controller.record.get("phase")
            not in ("accepted", "start_attempted", "stop_pending", "stop_attempted")
        )

    async def async_press(self):
        await execute(self.runtime, self.key)
