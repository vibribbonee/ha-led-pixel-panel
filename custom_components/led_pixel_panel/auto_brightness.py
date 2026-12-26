"""Brightness that follows a light sensor."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from math import isfinite

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .const import CONF_BRIGHT_LUX, CONF_BRIGHTEST, CONF_DARKEST, CONF_LIGHT_SENSOR
from .panel import Panel

# Sensors can report many times a second. The last value in this time counts.
SETTLE = 3
# The adjustment, in percent of what the sensor asks for: a tenth to five times as bright.
LEAST, MOST = -90, 400


class AutoBrightness:
    """Choosing a brightness by hand moves the adjustment, so that it still follows the room.

    The adjustment is relative, as eyes see brightness: the same step looks alike in a dark and a bright room.
    """

    def __init__(self, hass: HomeAssistant, panel: Panel, options: dict) -> None:
        self._hass, self._panel = hass, panel
        self.sensor: str | None = options.get(CONF_LIGHT_SENSOR)
        self._darkest, self._brightest = options[CONF_DARKEST], options[CONF_BRIGHTEST]
        self._bright_lux = options[CONF_BRIGHT_LUX]
        self.offset = 0
        self._measured: float | None = None  # percent, before the offset
        self._timer: asyncio.TimerHandle | None = None
        panel.automatic = self.sensor is not None

    @callback
    def start(self) -> Callable[[], None]:
        if self.sensor is None:
            return lambda: None
        stop = async_track_state_change_event(self._hass, [self.sensor], self._changed)
        self._read()

        @callback
        def done() -> None:
            stop()
            if self._timer:
                self._timer.cancel()

        return done

    @callback
    def _changed(self, _event: Event[EventStateChangedData]) -> None:
        if self._measured is None:
            self._read()
        elif self._timer is None:
            self._timer = self._hass.loop.call_later(SETTLE, self._read)

    @callback
    def _read(self) -> None:
        """Without a usable value, the last brightness stays."""
        self._timer = None
        state = self._hass.states.get(self.sensor)
        try:
            lux = float(state.state) if state else None
        except ValueError:
            return
        if lux is None or not isfinite(lux):
            return
        self._measured = min(self._brightest, max(self._darkest, lux / self._bright_lux * self._brightest))
        self._apply()

    @callback
    def set_offset(self, offset: float) -> None:
        self.offset = max(LEAST, min(MOST, round(offset)))
        self._apply()

    @callback
    def choose(self, percent: int) -> None:
        """Someone moved the brightness slider."""
        if self._measured is None or (self._darkest == 0 and self._measured < 1):
            # No adjustment lifts nothing. In a dark room this lasts until the light changes.
            self._panel.set(brightness=percent)
        else:
            self.set_offset((percent / self._measured - 1) * 100)

    @callback
    def _apply(self) -> None:
        if self._measured is not None:
            exact = self._measured * (1 + self.offset / 100)
            level = max(1, min(100, round(exact)))
            # Lights up again a little later than it goes dark, so that it does not go back and forth.
            if self._darkest == 0 and exact < (1 if self._panel.brightness == 0 else 0.5):
                level = 0
            if level != self._panel.brightness:
                self._panel.set(brightness=level)
            else:
                self._panel.notify()
