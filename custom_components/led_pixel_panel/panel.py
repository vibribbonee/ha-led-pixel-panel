"""Keeps one panel showing what it should, over Bluetooth."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from time import monotonic

from bleak import BleakClient
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from . import protocol, transition
from .const import ANIMATION_LIVE, ANIMATION_STILL, ANIMATION_UPLOAD, IDLE_DARK, IDLE_PROGRAM
from .picture import Picture

_LOGGER = logging.getLogger(__name__)

ANSWER_TIMEOUT = 8
# Only one thing can be connected, so let go when there is nothing left to show.
LINGER = 30
RETRY = (2, 5, 15, 30, 60)
MAX_WRITE = 509
BLANK, PICTURE = "blank", "picture"
# Dark this long before black is stored: a pause, or a gap between songs, is no reason to write to the panel.
BLANK_AFTER = 300
STEP = 0.05  # at least this many seconds between the pictures of a transition
# Live pictures can still be queued on the way to the panel, which then turns an upload away.
UPLOAD_PAUSE = 0.5


class PanelError(Exception):
    """The panel cannot be reached, or refused something."""


class PanelRefused(PanelError):
    """The panel answered, but does not take this picture."""


class PanelFull(PanelRefused):
    """Out of storage: trying again does not help."""


class Link:
    """One connection."""

    # Panels that got scrambled data: they keep getting confirmed writes, also after a reconnect.
    careful: set[str] = set()

    def __init__(self, client: BleakClient, answers: asyncio.Queue[bytes], address: str = "") -> None:
        self._address = address
        self._client = client
        self._answers = answers
        out = client.services.get_characteristic(protocol.WRITE)
        if out is None:
            raise PanelError("This device is not an iPixel Color panel")
        self._out = out
        self.drawing = False
        self.shown: bytes | None = None  # the live picture that is on the panel
        self._can_confirm = "write" in out.properties
        self._confirmed = "write-without-response" not in out.properties or (
            self._can_confirm and address in Link.careful)

    @classmethod
    async def open(cls, hass: HomeAssistant, address: str, name: str, lost: Callable[[], None]) -> Link:
        device = bluetooth.async_ble_device_from_address(hass, address, connectable=True)
        if device is None:
            raise PanelError("The panel is out of reach, or connected to the phone app")
        answers: asyncio.Queue[bytes] = asyncio.Queue()
        client = await establish_connection(
            BleakClientWithServiceCache, device, name, lambda _client: lost(), max_attempts=2,
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(hass, address, connectable=True) or device,
        )
        try:
            link = cls(client, answers, address)
            await client.start_notify(protocol.NOTIFY, lambda _c, data: answers.put_nowait(bytes(data)))
        except BaseException:
            await client.disconnect()
            raise
        return link

    async def close(self) -> None:
        try:
            await self._client.disconnect()
        except (BleakError, TimeoutError, EOFError):
            _LOGGER.debug("Disconnecting failed", exc_info=True)

    async def write(self, message: bytes) -> None:
        step = max(20, min(MAX_WRITE, self._client.mtu_size - 3))
        for at in range(0, len(message), step):
            await self._client.write_gatt_char(self._out, message[at : at + step], response=self._confirmed)

    async def hello(self) -> tuple[int, int] | None:
        """Sets the clock and returns the size, or None for a type that is not known."""
        self._forget_answers()
        await self.write(protocol.hello(dt_util.now()))
        async with asyncio.timeout(ANSWER_TIMEOUT):
            while not protocol.is_hello(answer := await self._answers.get()):
                pass
        return protocol.size(answer)

    async def show_live(self, rgb: bytes) -> None:
        if not self.drawing:
            await self.write(protocol.drawing(True))
            self.drawing = True
        await self._send(protocol.live(rgb))
        self.shown = rgb

    async def store(self, gif: bytes) -> None:
        """Tries twice: right after live pictures, a panel can refuse an upload it takes a moment later."""
        busy = self.drawing
        if busy:
            # Back to what is stored, not "keep the picture": some panels then keep showing the last live
            # picture over the new upload. Its previous picture shows while the upload is on its way.
            await self.write(protocol.own_program())
            self._not_drawing()
        for attempt in range(2):
            if busy or attempt:
                await asyncio.sleep(UPLOAD_PAUSE * (attempt + 1))
            try:
                await self._send(protocol.stored(gif, gif=True))
                return
            except PanelFull:
                raise
            except PanelRefused:
                if attempt:
                    raise

    async def stop_drawing(self) -> None:
        if self.drawing:
            await self.write(protocol.drawing(False))
            self._not_drawing()

    async def show_own_program(self) -> None:
        await self.write(protocol.own_program())
        self._not_drawing()

    async def power(self, on: bool) -> None:
        await self.write(protocol.power(on))
        self._not_drawing()  # it may start its own program when it lights up

    def _not_drawing(self) -> None:
        self.drawing = False
        self.shown = None

    async def _send(self, blocks: list[bytes]) -> None:
        for block in blocks:
            status = await self._deliver(block)
            if status == 0 and self._can_confirm and not self._confirmed:
                # Scrambled on the way, as a Bluetooth proxy on a weak link can do with writes
                # that are not confirmed. Slower confirmed writes from now on, and this block again.
                _LOGGER.info("Parts of a picture got lost on the way. Waiting for each part to arrive from now on")
                self._confirmed = True
                Link.careful.add(self._address)
                status = await self._deliver(block)
            if status == 2:
                raise PanelFull("The panel has no space for this picture")
            if status not in (1, 3):
                raise PanelRefused(f"The panel refused this picture (answer {status})")

    async def _deliver(self, block: bytes) -> int:
        self._forget_answers()
        await self.write(block)
        async with asyncio.timeout(ANSWER_TIMEOUT):
            while (status := protocol.status(await self._answers.get(), block)) is None:
                pass
        return status

    def _forget_answers(self) -> None:
        while not self._answers.empty():
            self._answers.get_nowait()


class Panel:
    """Others say what should be shown; a single task makes it so, again after a lost connection."""

    def __init__(self, hass: HomeAssistant, address: str, name: str, width: int, height: int,
                 animation: str = ANIMATION_UPLOAD, idle: str = IDLE_DARK,
                 change: str = transition.NONE, change_seconds: float = 0) -> None:
        self._hass, self.address, self.name = hass, address, name
        self.width, self.height = width, height
        self._animation, self._idle = animation, idle
        self._change, self._change_seconds = change, change_seconds
        self.on = True
        self._in_hours = True
        self._anyway = False  # turned on by hand outside its hours, which lasts until they change
        self.brightness: int | None = None  # percent, 0 in a dark room, None until someone chooses one
        self.dimmed: int | None = None  # percent, for pictures that have their own brightness
        self.automatic = False  # then dimmed is a share of the brightness
        self.picture: Picture | None = None
        self.allowed = True
        self.error: str | None = None
        self._was_used = False
        # What the panel shows when it starts: BLANK, PICTURE (an uploaded animation) or None (not known).
        self.stored: str | None = None
        self.on_stored: Callable[[str], None] = lambda _value: None
        self._dark_since: float | None = None
        self._blank_timer: asyncio.TimerHandle | None = None
        self._link: Link | None = None
        self._applied: dict[str, object] = {}
        self._wake = asyncio.Event()
        self._listeners: set[Callable[[], None]] = set()

    @property
    def connected(self) -> bool:
        return self._link is not None

    @callback
    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def set(self, *, on: bool | None = None, brightness: int | None = None, allowed: bool | None = None) -> None:
        if on is not None:
            self.on = on
            self._anyway = False
            self._was_used = True
        if brightness is not None:
            self.brightness = brightness
        if allowed is not None:
            self.allowed = allowed
        self._changed()

    @callback
    def turn_on(self) -> None:
        """By hand, so also outside its hours."""
        self.set(on=True)
        self._anyway = not self._in_hours

    @callback
    def set_hours(self, now: bool) -> None:
        if now != self._in_hours:
            self._in_hours, self._anyway = now, False
            self._changed()

    @property
    def _off(self) -> bool:
        """Dark, whatever there is to show."""
        return not self.on or not (self._in_hours or self._anyway) or self.brightness == 0

    @callback
    def show(self, picture: Picture | None, brightness: int | None = None) -> None:
        """None when there is nothing to show. A brightness counts for this picture only."""
        self.dimmed = brightness if picture else None
        if picture is None and self.picture is None:
            return
        self._was_used = True
        self.picture = picture.still if picture and self._animation == ANIMATION_STILL else picture
        self._changed()

    @callback
    def _changed(self) -> None:
        self._wake.set()
        self.notify()

    @callback
    def notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    def _wanted(self) -> dict[str, object]:
        """In the order in which to send it, so that lighting up never shows the previous picture."""
        wanted: dict[str, object] = {}
        if not self._was_used:
            return wanted  # leave the panel alone until there is a reason not to
        dark = self._off or (self.picture is None and self._idle == IDLE_DARK)
        if dark:
            if self._idle == IDLE_DARK and self.stored != BLANK and self._dark_for() >= BLANK_AFTER:
                # Stored black, so that the panel also starts dark when it gets power again.
                wanted["stored"] = BLANK
            wanted["power"] = False
            return wanted
        self._not_dark()
        level = self.brightness if self.dimmed is None else self.dimmed
        if self.automatic and self.brightness is not None and self.dimmed is not None:
            level = max(1, round(self.brightness * self.dimmed / 100))
        if level is None and "brightness" in self._applied:
            level = 100  # back from a dimmed picture, and nobody chose a brightness
        if level is not None:
            wanted["brightness"] = level
        if self.picture is not None:
            wanted["content"] = self.picture
        elif self._idle == IDLE_PROGRAM:
            wanted["content"] = IDLE_PROGRAM
        wanted["power"] = True
        return wanted

    def _dark_for(self) -> float:
        if self._dark_since is None:
            self._dark_since = monotonic()
            self._blank_timer = self._hass.loop.call_later(BLANK_AFTER, self._wake.set)
        return monotonic() - self._dark_since

    def _not_dark(self) -> None:
        self._dark_since = None
        if self._blank_timer is not None:
            self._blank_timer.cancel()
            self._blank_timer = None

    def _todo(self) -> dict[str, object]:
        return {k: v for k, v in self._wanted().items() if self._applied.get(k) != v}

    async def run(self) -> None:
        """Runs for as long as the panel is set up."""
        failures = 0
        stop = bluetooth.async_register_callback(
            self._hass, self._seen, {"address": self.address, "connectable": True}, bluetooth.BluetoothScanningMode.ACTIVE,
        )
        try:
            while True:
                self._wake.clear()
                if not self.allowed:
                    await self._close()
                    await self._wake.wait()
                    continue
                if not self._todo():
                    await self._rest()
                    continue
                try:
                    await self._apply()
                    failures = 0
                    self._report(None)
                except (BleakError, TimeoutError, EOFError, PanelError) as err:
                    self._forget()
                    await self._close()
                    self._report(str(err) or "The panel did not answer")
                    await self._wait(RETRY[min(failures, len(RETRY) - 1)])
                    failures += 1
        finally:
            stop()
            self._not_dark()
            await self._close()

    async def _rest(self) -> None:
        """Nothing to change. Plays a live animation, and lets go of the panel when it is idle."""
        picture = self._applied.get("content")
        if self._link is None:
            await self._wake.wait()
        elif self.picture is None or self._off:
            if not await self._wait(LINGER):
                await self._close()
        elif self._animation == ANIMATION_LIVE and isinstance(picture, Picture) and picture.animated:
            try:
                await self._play(picture)
            except (BleakError, TimeoutError, EOFError, PanelError):
                self._applied.clear()
                await self._close()
        else:
            await self._wake.wait()

    async def _wait(self, seconds: float) -> bool:
        """Whether something happened before the time was up."""
        try:
            async with asyncio.timeout(seconds):
                await self._wake.wait()
        except TimeoutError:
            return False
        return True

    async def _apply(self) -> None:
        if self._link is None:
            _LOGGER.debug("%s: connecting", self.name)
            self._link = await Link.open(self._hass, self.address, self.name, self._lost)
            self._forget()
            self.notify()
            await self._link.hello()
        link = self._link
        for what, value in self._todo().items():
            _LOGGER.debug("%s: %s %s", self.name, what, _describe(value))
            if what == "power":
                live = link.drawing
                if not value and live:
                    await self._change_to(link, bytes(self.width * self.height * 3))
                await link.power(bool(value))
                shown = self._applied.get("content")
                if value and live and isinstance(shown, Picture):
                    # A panel that was dark does not keep a live picture that it got before lighting up.
                    await link.show_live(shown.frames[0][0])
            elif what == "brightness":
                await link.write(protocol.brightness(int(value)))  # type: ignore[call-overload]
            elif what == "stored":
                black = Picture(self.width, self.height, [(bytes(self.width * self.height * 3), 1.0)])
                if link.drawing:
                    await self._change_to(link, black.frames[0][0])  # still fades out
                await link.store(await self._hass.async_add_executor_job(black.gif))
                self._stored(BLANK)
            elif isinstance(value, Picture):
                try:
                    await self._show(link, value)
                except PanelRefused as err:
                    if not value.animated:
                        raise
                    _LOGGER.warning("%s: %s. Showing only its first frame", self.name, err)
                    await link.show_live(value.frames[0][0])
            else:
                await link.show_own_program()
            if what == "power" and not value:
                self._applied.pop("content", None)  # its program may be back when it lights up again
            self._applied[what] = value

    def _uploads(self, picture: Picture) -> bool:
        return picture.animated and self._animation == ANIMATION_UPLOAD

    async def _show(self, link: Link, picture: Picture) -> None:
        if self._uploads(picture):
            gif = await self._hass.async_add_executor_job(picture.gif)
            if link.drawing:
                await self._change_to(link, picture.frames[0][0])
            await link.store(gif)
            self._stored(PICTURE)
        else:
            await self._change_to(link, picture.frames[0][0])

    def _stored(self, what: str) -> None:
        if self.stored != what:
            self.stored = what
            self.on_stored(what)

    async def _change_to(self, link: Link, rgb: bytes) -> None:
        """By the clock: a slow connection gives fewer steps, not a longer change."""
        before, began = link.shown, monotonic()
        if before is not None and before != rgb and self._change != transition.NONE:
            while (done := (monotonic() - began + STEP) / max(STEP, self._change_seconds)) < 1:
                if self._wake.is_set():
                    break  # something newer is waiting
                started = monotonic()
                await link.show_live(transition.between(self._change, before, rgb, self.width, self.height, done))
                await asyncio.sleep(max(0, STEP - (monotonic() - started)))
        await link.show_live(rgb)

    async def _play(self, picture: Picture) -> None:
        """By the clock, so a slow connection leaves frames out instead of slowing down."""
        link, total, began, last = self._link, sum(s for _, s in picture.frames), monotonic(), 0
        while link is not None and not self._wake.is_set():
            at = (monotonic() - began) % total
            index = 0
            while index < len(picture.frames) - 1 and at >= picture.frames[index][1]:
                at -= picture.frames[index][1]
                index += 1
            if index != last:
                await link.show_live(picture.frames[index][0])
                last = index
            else:
                await self._wait(max(0.01, picture.frames[index][1] - at))

    @callback
    def _seen(self, _info, _change) -> None:
        """The panel can be reached, perhaps after the phone app let go of it."""
        if self._link is None and self.error and self._todo():
            self._wake.set()

    @callback
    def _lost(self) -> None:
        if self._link is None:
            return
        _LOGGER.debug("%s: connection lost", self.name)
        self._link = None
        self._forget()
        self._changed()

    def _forget(self) -> None:
        """After a lost connection. An uploaded animation stays on the panel and keeps playing: sending it
        again would only interrupt it and wear the panel's memory. Live pictures do not stay."""
        content = self._applied.get("content")
        self._applied.clear()
        if isinstance(content, Picture) and self._uploads(content):
            self._applied["content"] = content

    async def _close(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            await link.close()
            self.notify()

    @callback
    def _report(self, error: str | None) -> None:
        if error != self.error:
            if error:
                _LOGGER.info("%s: %s. Trying again", self.name, error.rstrip("."))
            self.error = error
            self.notify()


def _describe(value: object) -> str:
    if isinstance(value, Picture):
        return f"picture of {len(value.frames)} frame(s)"
    return repr(value)
