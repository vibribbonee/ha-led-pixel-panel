"""What all entities of a panel share."""
from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import PanelEntry


class PanelEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PanelEntry, key: str) -> None:
        self.panel = entry.runtime_data.panel
        self.pictures = entry.runtime_data.pictures
        self._attr_unique_id = f"{self.panel.address}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, self.panel.address)}, name=entry.title,
            manufacturer="Heaton", model=f"iPixel Color panel {self.panel.width} x {self.panel.height}",
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.panel.listen(self._panel_changed))

    def _panel_changed(self) -> None:
        self.async_write_ha_state()
