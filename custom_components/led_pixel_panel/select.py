"""What the panel may show."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import PanelEntry
from .const import MODES
from .entity import PanelEntity


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([Mode(entry, "mode")])


class Mode(PanelEntity, SelectEntity, RestoreEntity):
    _attr_options = MODES

    @property
    def current_option(self) -> str:
        return self.pictures.mode

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in MODES:
            self.pictures.mode = last.state

    async def async_select_option(self, option: str) -> None:
        self.pictures.set_mode(option)
        self.async_write_ha_state()
