"""One logical system device; individual members exist only inside diagnostics."""

import hashlib

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .model import DOMAIN


class SystemEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, name):
        super().__init__(coordinator)
        self.key = key
        self._attr_name = name
        data = coordinator.entry.data
        identity = hashlib.sha256((data["master"] + ":" + data["follower"]).encode()).hexdigest()[:24]
        self._attr_unique_id = identity + "_" + key
        self._attr_device_info = {
            "identifiers": {(DOMAIN, identity)},
            "name": "AlphaESS Battery System",
            "manufacturer": "AlphaESS",
            "model": "SMILE-G3 master/follower system",
        }
