"""Where pictures come from: entities to follow, and files, media or addresses chosen by hand."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from pathlib import Path

import aiohttp
from homeassistant.components import image, media_player, media_source
from homeassistant.components.media_player import async_process_play_media_url
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event

from .const import IDLE_KEEP
from .panel import Panel
from .picture import Picture, prepare

_LOGGER = logging.getLogger(__name__)
MAX_FILE = 15 * 1024 * 1024
# A player has no picture for a moment between two songs.
GONE_AFTER = 4


def active(state: State | None) -> bool:
    """Whether this entity has a picture to show right now."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    if state.domain == media_player.DOMAIN:
        return state.state == media_player.MediaPlayerState.PLAYING and bool(state.attributes.get("entity_picture"))
    return True


def _look(state: State) -> tuple:
    """Changes whenever the picture may have."""
    # An image entity's state is the time its picture changed; its address also gets a new token now and then.
    return (state.entity_id, state.attributes.get("entity_picture") if state.domain == media_player.DOMAIN else state.state)


class Pictures:
    """Decides what the panel shows: what was chosen by hand, else the first followed entity with a picture."""

    def __init__(self, hass: HomeAssistant, panel: Panel, follow: list[str], crop: bool, rotation: int, idle: str) -> None:
        self._hass, self._panel, self._follow = hass, panel, follow
        self._crop, self._rotation, self._idle = crop, rotation, idle
        self.following = True
        self._look: tuple | None = None
        self._by_hand = False
        self._task: asyncio.Task | None = None
        self._timer: asyncio.TimerHandle | None = None

    @callback
    def start(self) -> Callable[[], None]:
        stop = async_track_state_change_event(self._hass, self._follow, self._state_changed) if self._follow else None
        self.update()

        @callback
        def done() -> None:
            if stop:
                stop()
            self._cancel()
            self._stop_timer()

        return done

    @callback
    def set_following(self, on: bool) -> None:
        self.following = on
        self._look = None
        self.update()

    @callback
    def _state_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.update()

    @callback
    def update(self) -> None:
        states = [self._hass.states.get(e) for e in self._follow] if self.following else []
        state = next((s for s in states if active(s)), None)
        if state is None:
            if self._look is not None or not self.following:
                self._look = None
                self._cancel()
                if not self._by_hand:
                    self._later(GONE_AFTER if self.following else 0, self._nothing)
            return
        if (look := _look(state)) == self._look:
            return
        self._look = look
        self._cancel()
        self._task = self._hass.async_create_background_task(self._async_follow(state.entity_id, look), f"led_pixel_panel {state.entity_id}")

    async def _async_follow(self, entity_id: str, look: tuple) -> None:
        try:
            picture = await self.async_prepare(await self._async_read(entity_id))
        except (HomeAssistantError, ValueError, aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("No picture from %s: %s", entity_id, err)
            return
        if look == self._look:
            self._by_hand = False
            self._stop_timer()
            self._panel.show(picture)

    async def _async_read(self, entity_id: str) -> bytes:
        if entity_id.startswith("image."):
            return (await image.async_get_image(self._hass, entity_id)).content
        component = self._hass.data.get(media_player.DOMAIN)
        player = component.get_entity(entity_id) if component else None
        data = (await player.async_get_media_image())[0] if player else None
        if data is None:
            raise HomeAssistantError("The player has no picture")
        return data

    async def async_prepare(self, data: bytes) -> Picture:
        return await self._hass.async_add_executor_job(
            lambda: prepare(data, self._panel.width, self._panel.height, crop=self._crop, rotation=self._rotation)
        )

    @callback
    def show(self, picture: Picture, seconds: float | None) -> None:
        """Chosen by hand: stays until the time is up, or the followed picture changes."""
        self._by_hand = True
        self._stop_timer()
        self._panel.show(picture)
        if seconds:
            self._later(seconds, self.clear)

    @callback
    def clear(self) -> None:
        """Back to what is followed."""
        self._by_hand = False
        self._look = None
        self._stop_timer()
        self._panel.show(None)
        self.update()

    @callback
    def _nothing(self) -> None:
        self._timer = None
        if self._idle != IDLE_KEEP and not self._by_hand:
            self._panel.show(None)

    @callback
    def _later(self, seconds: float, action: Callable[[], None]) -> None:
        self._stop_timer()
        self._timer = self._hass.loop.call_later(seconds, action)

    @callback
    def _stop_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None

    @callback
    def _cancel(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None


async def async_read_media(hass: HomeAssistant, content_id: str) -> bytes:
    """Reads what the user picked or uploaded in the media window, or an address."""
    if media_source.is_media_source_id(content_id):
        media = await media_source.async_resolve_media(hass, content_id, None)
        if media.path:
            return await hass.async_add_executor_job(_read_file, media.path)
        content_id = media.url
    url = async_process_play_media_url(hass, content_id)
    if not url.startswith(("http://", "https://")):
        raise HomeAssistantError("Use a picture from the media window, or an http(s) address")
    try:
        async with async_get_clientsession(hass).get(url, timeout=aiohttp.ClientTimeout(total=20)) as response:
            response.raise_for_status()
            data = await response.content.read(MAX_FILE + 1)
            while len(data) <= MAX_FILE and (more := await response.content.read(MAX_FILE + 1 - len(data))):
                data += more
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(f"The picture could not be loaded: {err or 'it took too long'}") from err
    if len(data) > MAX_FILE:
        raise HomeAssistantError("The picture is larger than 15 MB")
    return data


def _read_file(path: Path) -> bytes:
    if path.stat().st_size > MAX_FILE:
        raise HomeAssistantError("The picture is larger than 15 MB")
    return path.read_bytes()
