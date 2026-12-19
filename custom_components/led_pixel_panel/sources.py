"""Where pictures come from: entities to follow, and files, media or addresses chosen by hand."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
import logging
from pathlib import Path

import aiohttp
from homeassistant.components import image, media_player, media_source
from homeassistant.components.media_player import async_process_play_media_url
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_ART, CONF_ART_BRIGHTNESS, CONF_ART_MINUTES, CONF_ART_WHEN, CONF_AUTO_CONTRAST, CONF_FIT, CONF_SCALING, CONF_FOLLOW, CONF_IDLE, CONF_ROTATION,
    IDLE_KEEP, MODE_ART, MODE_AUTO, MODE_FOLLOW,
)
from .panel import Panel
from .picture import Picture, prepare

_LOGGER = logging.getLogger(__name__)
MAX_FILE = 15 * 1024 * 1024
# A player has no picture for a moment between two songs.
GONE_AFTER = 4
READ_AGAIN = (2, 5, 15)


def active(state: State | None) -> bool:
    """Whether this entity has a picture to show right now."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False
    if state.domain == media_player.DOMAIN:
        return state.state == media_player.MediaPlayerState.PLAYING and bool(state.attributes.get("entity_picture"))
    # Some image entities keep their last picture after the music stops, and say so.
    return state.attributes.get("is_active") is not False


def _look(state: State) -> tuple:
    """Changes whenever the picture may have."""
    # An image entity's state is the time its picture changed; its address also gets a new token now and then.
    return (state.entity_id, state.attributes.get("entity_picture") if state.domain == media_player.DOMAIN else state.state)


class Pictures:
    """Decides what the panel shows: what was chosen by hand, else the first followed entity with a picture, else art."""

    def __init__(self, hass: HomeAssistant, panel: Panel, options: dict) -> None:
        self._hass, self._panel = hass, panel
        self._follow: list[str] = options[CONF_FOLLOW]
        self._crop, self._rotation = options[CONF_FIT] == "crop", int(options[CONF_ROTATION])
        self._scaling, self._auto_contrast = options[CONF_SCALING], options[CONF_AUTO_CONTRAST]
        self._idle = options[CONF_IDLE]
        self._art = [item["media_content_id"] for item in options[CONF_ART]]
        self._art_seconds = options[CONF_ART_MINUTES] * 60
        self._art_when: str | None = options.get(CONF_ART_WHEN)
        self._art_brightness: int | None = options.get(CONF_ART_BRIGHTNESS)
        self._art_at = 0
        self.mode = MODE_AUTO
        self._source: tuple | None = None  # what is shown, or being fetched
        self._by_hand = False
        self._task: asyncio.Task | None = None
        self._timer: asyncio.TimerHandle | None = None

    @callback
    def start(self) -> Callable[[], None]:
        """Entities that do not exist yet are followed as soon as they do."""
        watched = [*self._follow, *([self._art_when] if self._art_when else [])]
        stop = async_track_state_change_event(self._hass, watched, self._state_changed) if watched else None
        self.update()

        @callback
        def done() -> None:
            if stop:
                stop()
            self._cancel()
            self._stop_timer()

        return done

    @callback
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._by_hand = False
        self._source = None
        self._stop_timer()
        self.update()

    @callback
    def _state_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.update()

    def _art_wanted(self) -> bool:
        if not self._art or self.mode == MODE_FOLLOW:
            return False
        # Choosing art by hand shows it at any time.
        return self.mode == MODE_ART or not self._art_when or self._hass.states.is_state(self._art_when, STATE_ON)

    @callback
    def update(self) -> None:
        states = [self._hass.states.get(e) for e in self._follow] if self.mode != MODE_ART else []
        state = next((s for s in states if active(s)), None)
        if state is not None:
            if (look := _look(state)) != self._source:
                self._fetch(look, self._async_follow(state.entity_id, look))
            return
        source = ("art",) if self._art_wanted() else None
        if source == self._source:
            return
        followed = self._source not in (None, ("art",))
        self._source = source
        self._cancel()
        if not self._by_hand:
            self._later(GONE_AFTER if followed else 0, self._rest)

    @callback
    def _rest(self) -> None:
        """Nothing to follow: art, or nothing."""
        self._timer = None
        if self._source == ("art",):
            self._fetch(("art",), self._async_show_art())
        elif self._idle != IDLE_KEEP:
            self._panel.show(None)

    @callback
    def _fetch(self, source: tuple, work: Coroutine) -> None:
        self._source = source
        self._cancel()
        self._task = self._hass.async_create_background_task(work, "led_pixel_panel picture")

    async def _async_follow(self, entity_id: str, look: tuple) -> None:
        for wait in (*READ_AGAIN, None):
            try:
                picture = await self.async_prepare(await self._async_read(entity_id))
            except (HomeAssistantError, ValueError, aiohttp.ClientError, TimeoutError) as err:
                if wait is None:
                    _LOGGER.warning("No picture from %s: %s", entity_id, err)
                    return
                await asyncio.sleep(wait)
            else:
                break
        self._by_hand = False
        self._stop_timer()
        self._panel.show(picture)

    async def _async_show_art(self) -> None:
        """One after the other, for as long as nothing else is shown."""
        failed = 0
        while True:
            item = self._art[self._art_at % len(self._art)]
            self._art_at += 1
            try:
                picture = await self.async_prepare(await async_read_media(self._hass, item))
            except (HomeAssistantError, ValueError) as err:
                _LOGGER.warning("Art %s cannot be shown: %s", item, err)
                failed += 1
                if failed >= len(self._art):
                    failed = 0
                    await asyncio.sleep(60)
                continue
            failed = 0
            self._panel.show(picture, self._art_brightness)
            if len(self._art) == 1:
                return
            await asyncio.sleep(self._art_seconds)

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
            lambda: prepare(data, self._panel.width, self._panel.height, 
                crop=self._crop, rotation=self._rotation, scaling=self._scaling, auto_contrast=self._auto_contrast,
            )
        )

    @callback
    def show(self, picture: Picture, seconds: float | None) -> None:
        """Chosen by hand: stays until the time is up, or the followed picture changes."""
        self._by_hand = True
        if self._source == ("art",):
            self._cancel()
        self._stop_timer()
        self._panel.show(picture)
        if seconds:
            self._later(seconds, self.clear)

    @callback
    def clear(self) -> None:
        """Back to what belongs there. The panel stays lit if that is another picture."""
        self._by_hand = False
        self._source = None
        self._stop_timer()
        self.update()
        if self._source is None:
            self._later(0, self._rest)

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
