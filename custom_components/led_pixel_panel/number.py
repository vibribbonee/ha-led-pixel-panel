"""Lighter or darker than the light sensor asks for, in percent of it."""
from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PanelEntry
from .auto_brightness import LEAST, MOST
from .entity import PanelEntity


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    if entry.runtime_data.auto.sensor:
        async_add_entities([Offset(entry, "brightness_offset")])


class Offset(PanelEntity, RestoreNumber):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = LEAST
    _attr_native_max_value = MOST
    _attr_native_step = 5
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, entry: PanelEntry, key: str) -> None:
        super().__init__(entry, key)
        self.auto = entry.runtime_data.auto

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) is not None and last.native_value is not None:
            self.auto.set_offset(last.native_value)

    @property
    def native_value(self) -> int:
        return self.auto.offset

    async def async_set_native_value(self, value: float) -> None:
        self.auto.set_offset(value)
