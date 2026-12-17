"""Whether the panel is connected right now."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PanelEntry
from .entity import PanelEntity


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([Connected(entry, "connected")])


class Connected(PanelEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return self.panel.connected
