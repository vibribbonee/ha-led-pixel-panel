"""Finding a panel, and choosing what it shows."""
from __future__ import annotations

from typing import Any

from bleak.exc import BleakError
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import EntitySelector, MediaSelector, NumberSelector, SelectSelector
import voluptuous as vol

from .const import (
    ANIMATION_LIVE, ANIMATION_STILL, ANIMATION_UPLOAD, CONF_ANIMATION, CONF_FIT, CONF_FOLLOW, CONF_HEIGHT, CONF_IDLE,
    CONF_ART, CONF_ART_BRIGHTNESS, CONF_ART_MINUTES, CONF_ART_WHEN, CONF_ROTATION, CONF_TRANSITION, CONF_TRANSITION_SECONDS, CONF_WIDTH, DEFAULTS, DOMAIN, IDLE_DARK, IDLE_KEEP, IDLE_PROGRAM,
)
from .panel import Link, PanelError
from .transition import TRANSITIONS


def _choice(key: str, options: list[str]) -> SelectSelector:
    return SelectSelector({"options": options, "translation_key": key, "mode": "dropdown"})


OPTIONS = {
    CONF_FOLLOW: EntitySelector({"domain": ["image", "media_player"], "multiple": True, "reorder": True}),
    CONF_ART: MediaSelector({"accept": ["image/*"], "multiple": True, "image_upload": True}),
    CONF_ART_MINUTES: NumberSelector({"min": 1, "max": 1440, "mode": "box", "unit_of_measurement": "min"}),
    CONF_ART_WHEN: EntitySelector({"domain": ["schedule", "binary_sensor", "input_boolean"]}),
    CONF_ART_BRIGHTNESS: NumberSelector({"min": 1, "max": 100, "unit_of_measurement": "%"}),
    CONF_FIT: _choice(CONF_FIT, ["crop", "whole"]),
    CONF_ROTATION: _choice(CONF_ROTATION, ["0", "90", "180", "270"]),
    CONF_TRANSITION: _choice(CONF_TRANSITION, TRANSITIONS),
    CONF_TRANSITION_SECONDS: NumberSelector({"min": 0.3, "max": 5, "step": 0.1, "unit_of_measurement": "s"}),
    CONF_ANIMATION: _choice(CONF_ANIMATION, [ANIMATION_UPLOAD, ANIMATION_LIVE, ANIMATION_STILL]),
    CONF_IDLE: _choice(CONF_IDLE, [IDLE_DARK, IDLE_PROGRAM, IDLE_KEEP]),
}

LISTS = (CONF_FOLLOW, CONF_ART)
OPTIONAL = (*LISTS, CONF_ART_WHEN, CONF_ART_BRIGHTNESS)


class PanelFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PanelOptions:
        return PanelOptions()

    async def async_step_bluetooth(self, discovery_info: bluetooth.BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._found = {discovery_info.address: discovery_info.name}
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            try:
                link = await Link.open(self.hass, address, self._found.get(address, address), lambda: None)
                try:
                    size = await link.hello()
                finally:
                    await link.close()
            except (BleakError, TimeoutError, EOFError, PanelError):
                errors["base"] = "cannot_connect"
            else:
                if size is None:
                    return self.async_abort(reason="unknown_size")
                return self.async_create_entry(
                    title=f"LED panel {size[0]}x{size[1]}", data={CONF_ADDRESS: address, CONF_WIDTH: size[0], CONF_HEIGHT: size[1]}, options=dict(DEFAULTS),
                )
        known = self._async_current_ids(include_ignore=False)
        if self.source != "bluetooth":
            self._found |= {
                i.address: i.name for i in bluetooth.async_discovered_service_info(self.hass, connectable=True)
                if i.name.startswith("LED_BLE_") and i.address not in known
            }
        if not self._found:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS, default=next(iter(self._found))): vol.In(self._found)}),
        )


class PanelOptions(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={key: [] for key in LISTS} | user_input)
        now = DEFAULTS | self.config_entry.options
        entities = er.async_entries_for_config_entry(er.async_get(self.hass), self.config_entry.entry_id)
        # A panel that follows its own preview would never be done.
        own = [e.entity_id for e in entities if e.domain == "image"]
        selectors = OPTIONS | {CONF_FOLLOW: EntitySelector(OPTIONS[CONF_FOLLOW].config | {"exclude_entities": own})}
        schema = vol.Schema({
            (vol.Optional(key) if key in OPTIONAL else vol.Required(key, default=now[key])): selector
            for key, selector in selectors.items()
        })
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema, now))
