"""Finding a panel, and choosing what it shows."""
from __future__ import annotations

from typing import Any

from bleak.exc import BleakError
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import BooleanSelector, EntitySelector, MediaSelector, NumberSelector, SelectSelector
import voluptuous as vol

from .const import (
    ANIMATION_LIVE, ANIMATION_STILL, ANIMATION_UPLOAD, CONF_ANIMATION, CONF_AUTO_CONTRAST, CONF_FIT, CONF_SCALING, CONF_FOLLOW, CONF_HEIGHT, CONF_IDLE,
    CONF_ART, CONF_ART_BRIGHTNESS, CONF_ART_MINUTES, CONF_ART_WHEN, CONF_BRIGHT_LUX, CONF_BRIGHTEST, CONF_DARKEST, CONF_LIGHT_SENSOR,
    CONF_ON_WHEN, CONF_ROTATION, CONF_TRANSITION, CONF_TRANSITION_SECONDS, CONF_WIDTH, DEFAULTS, DOMAIN, IDLE_DARK, IDLE_KEEP, IDLE_PROGRAM,
)
from .panel import Link, PanelError
from .picture import SCALINGS
from .transition import TRANSITIONS


def _choice(key: str, options: list[str]) -> SelectSelector:
    return SelectSelector({"options": options, "translation_key": key, "mode": "dropdown"})


def _number(low: float, high: float, unit: str, step: float = 1, mode: str = "slider") -> NumberSelector:
    return NumberSelector({"min": low, "max": high, "step": step, "unit_of_measurement": unit, "mode": mode})


# What can say when: anything that is on or off.
WHEN = EntitySelector({"domain": ["schedule", "binary_sensor", "input_boolean"]})

GROUPS = {
    "sources": {
        CONF_FOLLOW: EntitySelector({"domain": ["image", "media_player"], "multiple": True, "reorder": True}),
        CONF_IDLE: _choice(CONF_IDLE, [IDLE_DARK, IDLE_PROGRAM, IDLE_KEEP]),
    },
    "art": {
        CONF_ART: MediaSelector({"accept": ["image/*"], "multiple": True, "image_upload": True}),
        CONF_ART_MINUTES: _number(1, 1440, "min", mode="box"),
        CONF_ART_WHEN: WHEN,
        CONF_ART_BRIGHTNESS: _number(1, 100, "%"),
    },
    "hours": {
        CONF_ON_WHEN: WHEN,
    },
    "brightness": {
        CONF_LIGHT_SENSOR: EntitySelector({"domain": "sensor", "device_class": "illuminance"}),
        CONF_DARKEST: _number(0, 100, "%"),
        CONF_BRIGHTEST: _number(1, 100, "%"),
        CONF_BRIGHT_LUX: _number(1, 10000, "lx", mode="box"),
    },
    "look": {
        CONF_FIT: _choice(CONF_FIT, ["crop", "whole"]),
        CONF_SCALING: _choice(CONF_SCALING, SCALINGS),
        CONF_AUTO_CONTRAST: BooleanSelector(),
        CONF_ROTATION: _choice(CONF_ROTATION, ["0", "90", "180", "270"]),
        CONF_TRANSITION: _choice(CONF_TRANSITION, TRANSITIONS),
        CONF_TRANSITION_SECONDS: _number(0.3, 5, "s", 0.1),
        CONF_ANIMATION: _choice(CONF_ANIMATION, [ANIMATION_UPLOAD, ANIMATION_LIVE, ANIMATION_STILL]),
    },
}
OPEN = ("sources", "art")
LISTS = (CONF_FOLLOW, CONF_ART)
OPTIONAL = (*LISTS, CONF_ART_WHEN, CONF_ART_BRIGHTNESS, CONF_ON_WHEN, CONF_LIGHT_SENSOR)


class PanelFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, str] = {}
        self._panel: dict[str, Any] = {}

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
                self._panel = {CONF_ADDRESS: address, CONF_WIDTH: size[0], CONF_HEIGHT: size[1]}
                return await self.async_step_show()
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

    async def async_step_show(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """What to show, so a new panel does something right away. Both can stay empty."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"LED panel {self._panel[CONF_WIDTH]}x{self._panel[CONF_HEIGHT]}", data=self._panel, options=DEFAULTS | user_input,
            )
        players = [s.entity_id for s in self.hass.states.async_all("media_player") if "entity_picture" in s.attributes]
        schema = vol.Schema({vol.Optional(CONF_FOLLOW): GROUPS["sources"][CONF_FOLLOW], vol.Optional(CONF_ART): GROUPS["art"][CONF_ART]})
        return self.async_show_form(step_id="show", data_schema=self.add_suggested_values_to_schema(schema, {CONF_FOLLOW: players[:1]}))


class PanelOptions(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        now = DEFAULTS | self.config_entry.options
        if user_input is not None:
            now = {key: [] for key in LISTS}
            for group in user_input.values():
                now |= group
            if now[CONF_DARKEST] <= now[CONF_BRIGHTEST]:
                return self.async_create_entry(data=now)
            errors["base"] = "darkest_above_brightest"
        entities = er.async_entries_for_config_entry(er.async_get(self.hass), self.config_entry.entry_id)
        # A panel that follows its own preview would never be done.
        own = [e.entity_id for e in entities if e.domain == "image"]
        follow = EntitySelector(GROUPS["sources"][CONF_FOLLOW].config | {"exclude_entities": own})
        schema = {}
        for name, fields in GROUPS.items():
            group = vol.Schema({
                (vol.Optional(key) if key in OPTIONAL else vol.Required(key, default=now[key])):
                    follow if key == CONF_FOLLOW else selector
                for key, selector in fields.items()
            })
            schema[vol.Required(name)] = section(
                self.add_suggested_values_to_schema(group, now), {"collapsed": name not in OPEN}
            )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)
