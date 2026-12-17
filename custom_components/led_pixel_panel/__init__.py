"""Bluetooth LED panels that normally use the iPixel Color app."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.start import async_at_started

from .const import (
    CONF_ANIMATION, CONF_FIT, CONF_FOLLOW, CONF_HEIGHT, CONF_IDLE, CONF_ROTATION, CONF_WIDTH, DEFAULTS,
)
from .panel import Panel
from .sources import Pictures

PLATFORMS = [Platform.BINARY_SENSOR, Platform.IMAGE, Platform.LIGHT, Platform.SWITCH]


@dataclass
class Data:
    panel: Panel
    pictures: Pictures


type PanelEntry = ConfigEntry[Data]


async def async_setup_entry(hass: HomeAssistant, entry: PanelEntry) -> bool:
    o = DEFAULTS | entry.options
    panel = Panel(
        hass, entry.data[CONF_ADDRESS], entry.title, entry.data[CONF_WIDTH], entry.data[CONF_HEIGHT], o[CONF_ANIMATION], o[CONF_IDLE],
    )
    pictures = Pictures(hass, panel, o[CONF_FOLLOW], o[CONF_FIT] == "crop", int(o[CONF_ROTATION]), o[CONF_IDLE])
    entry.runtime_data = Data(panel, pictures)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, panel.run(), f"led_pixel_panel {entry.title}")

    async def started(_hass: HomeAssistant) -> None:
        entry.async_on_unload(pictures.start())  # only now do the followed entities exist

    entry.async_on_unload(async_at_started(hass, started))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PanelEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
