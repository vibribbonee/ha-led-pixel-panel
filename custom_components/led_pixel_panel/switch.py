"""Letting go of the panel for the phone app."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import PanelEntry
from .entity import PanelEntity


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([BluetoothSwitch(entry, "bluetooth")])


class BluetoothSwitch(PanelEntity, SwitchEntity, RestoreEntity):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return self.panel.allowed

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == "off":
            self.panel.set(allowed=False)

    async def async_turn_on(self, **kwargs) -> None:
        self.panel.set(allowed=True)

    async def async_turn_off(self, **kwargs) -> None:
        self.panel.set(allowed=False)
