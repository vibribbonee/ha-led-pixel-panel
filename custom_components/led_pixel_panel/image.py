"""What the panel shows, for dashboards."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PanelEntry
from .entity import PanelEntity
from .picture import Picture


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([Preview(hass, entry)])


class Preview(PanelEntity, ImageEntity):
    def __init__(self, hass: HomeAssistant, entry: PanelEntry) -> None:
        ImageEntity.__init__(self, hass)
        PanelEntity.__init__(self, entry, "preview")
        self._shown: Picture | None = None
        self._file: bytes | None = None

    def _panel_changed(self) -> None:
        if (shown := self.panel.picture if self.panel.on else None) is not self._shown:
            self._shown, self._file = shown, None
            self._attr_image_last_updated = dt_util.utcnow()
        super()._panel_changed()

    @property
    def available(self) -> bool:
        return self._shown is not None

    async def async_image(self) -> bytes | None:
        if (shown := self._shown) is None:
            return None
        if self._file is None:
            self._attr_content_type, self._file = await self.hass.async_add_executor_job(shown.preview)
        return self._file
