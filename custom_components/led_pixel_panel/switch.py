"""Following pictures, and letting go of the panel for the phone app."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import PanelEntry
from .entity import PanelEntity


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([FollowSwitch(entry, "follow"), BluetoothSwitch(entry, "bluetooth")])


class _Switch(PanelEntity, SwitchEntity, RestoreEntity):
    def set(self, on: bool) -> None:
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state == "off":
            self.set(False)

    async def async_turn_on(self, **kwargs) -> None:
        self.set(True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self.set(False)
        self.async_write_ha_state()


class FollowSwitch(_Switch):
    @property
    def is_on(self) -> bool:
        return self.pictures.following

    def set(self, on: bool) -> None:
        self.pictures.set_following(on)


class BluetoothSwitch(_Switch):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return self.panel.allowed

    def set(self, on: bool) -> None:
        self.panel.set(allowed=on)
