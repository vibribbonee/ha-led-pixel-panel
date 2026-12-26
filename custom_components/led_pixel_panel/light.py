"""The panel itself: on or off, brightness, and the actions that show a picture."""
from __future__ import annotations

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.selector import MediaSelector
import voluptuous as vol

from . import PanelEntry
from .entity import PanelEntity
from .sources import async_read_media

SHOW = {
    vol.Optional("media"): MediaSelector({"accept": ["image/*"], "image_upload": True}),
    vol.Optional("url"): cv.string,
    vol.Optional("seconds"): vol.All(vol.Coerce(float), vol.Range(min=1, max=86400)),
}


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PanelLight(entry)])
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service("show_image", SHOW, "async_show_image")
    platform.async_register_entity_service("clear_image", None, "async_clear_image")


class PanelLight(PanelEntity, LightEntity, RestoreEntity):
    _attr_name = None
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_assumed_state = True

    def __init__(self, entry: PanelEntry) -> None:
        super().__init__(entry, "panel")
        self.auto = entry.runtime_data.auto

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is None:
            return
        # Only remembered here: the panel is left alone until there is something to show.
        self.panel.on = last.state != "off"
        if level := last.attributes.get(ATTR_BRIGHTNESS):  # 0 was for a dark room, which it may not be now
            self.panel.brightness = _percent(level)

    @property
    def is_on(self) -> bool:
        return self.panel.on

    @property
    def brightness(self) -> int | None:
        return None if self.panel.brightness is None else round(self.panel.brightness * 255 / 100)

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return {"problem": self.panel.error}

    async def async_turn_on(self, **kwargs) -> None:
        level = kwargs.get(ATTR_BRIGHTNESS)
        self.panel.turn_on()
        if level is not None:
            self.auto.choose(_percent(level))

    async def async_turn_off(self, **kwargs) -> None:
        self.panel.set(on=False)

    async def async_show_image(self, media: dict | None = None, url: str | None = None, seconds: float | None = None) -> None:
        if (media is None) == (url is None):
            raise ServiceValidationError("Choose a picture, or give an address")
        data = await async_read_media(self.hass, media["media_content_id"] if media else url.strip())
        try:
            picture = await self.pictures.async_prepare(data)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        self.pictures.show(picture, seconds)
        if not self.panel.on:
            self.panel.set(on=True)

    async def async_clear_image(self) -> None:
        self.pictures.clear()


def _percent(level: int) -> int:
    return max(1, round(level * 100 / 255))
