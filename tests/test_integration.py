"""The whole integration, with a made-up panel in place of Bluetooth."""
import asyncio
from io import BytesIO
from unittest.mock import Mock, patch

from bleak.exc import BleakError
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError
from PIL import Image
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_restore_cache

from custom_components.led_pixel_panel import panel as panel_module
from custom_components.led_pixel_panel import auto_brightness, protocol, sources, transition
from custom_components.led_pixel_panel.const import DOMAIN

ADDRESS = "AA:BB:CC:DD:EE:FF"
COVER = "image.living_room_cover"


def png(colour, size=(32, 32)):
    out = BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def gif():
    frames = [Image.new("RGB", (32, 32), c) for c in ("red", "lime", "blue")]
    out = BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=50)
    return out.getvalue()


class FakePanel:
    """Understands the bytes it is sent and answers like the real one."""

    mtu_size = 247

    def __init__(self):
        self.reachable, self.links, self.on, self.brightness = True, 0, None, None
        self.content, self.history, self.lost, self.refuse = None, [], None, 0
        self.confirmed = []
        self.modes = []
        self.drawing, self.overpainted, self.answer, self.received = False, False, None, b""
        out = Mock(properties=["write", "write-without-response"])
        self.services = Mock(get_characteristic=lambda _uuid: out)

    async def connect(self, _client, _device, _name, lost, **_options):
        if not self.reachable:
            raise BleakError("out of reach")
        self.links += 1
        self.received = b""
        self.lost = lambda: lost(self)
        return self

    async def disconnect(self):
        self.lost = None
        self.drawing = False

    async def start_notify(self, _uuid, answer):
        self.answer = lambda *data: answer(None, bytearray(data))

    async def write_gatt_char(self, _out, data, response):
        assert len(data) <= self.mtu_size - 3
        self.confirmed.append(response)
        self.received += data
        while len(self.received) >= 2 and len(self.received) >= (size := int.from_bytes(self.received[:2], "little")):
            message, self.received = self.received[:size], self.received[size:]
            self._handle(message)

    def _handle(self, message):
        kind = message[2:4]
        if kind == b"\x01\x80":
            return self.answer(0x0C, 0, 1, 0x80, 0x81, 0, 0, 0, 0, 1, 0, 1)
        if kind in (b"\x00\x00", b"\x02\x00", b"\x03\x00"):
            if self.refuse:
                self.refuse -= 1
                return self.answer(5, 0, *kind, 0)
            if kind[0] == 0:
                # As seen on a real panel: a stored GIF keeps playing over live pictures.
                self.overpainted |= not self.drawing
                self.content = ("live", message[9:12])
            else:
                assert not self.drawing
                self.content = ("gif" if kind[0] == 3 else "png", None)
            self.history.append(self.content)
            return self.answer(5, 0, *kind, 1 if kind[0] == 0 else 3)
        if kind == b"\x04\x01":
            self.drawing = message[4] in (1, 3)
            self.modes.append(message[4])
        elif kind == b"\x07\x01":
            if message[4] and not self.on and self.content and self.content[0] == "live":
                self.content, self.drawing = None, False  # as seen on a real panel
            self.on = bool(message[4])
            self.history.append(("power", self.on))
        elif kind == b"\x04\x80":
            self.brightness = message[4]
        self.answer(5, 0, *kind, 1)


@pytest.fixture
def device():
    fake = FakePanel()
    with (
        patch.object(panel_module, "establish_connection", fake.connect),
        patch.object(panel_module.bluetooth, "async_ble_device_from_address", return_value=Mock()),
        patch.object(panel_module.bluetooth, "async_register_callback", return_value=lambda: None),
        patch.object(panel_module, "RETRY", (0.02,)),
        patch.object(panel_module, "LINGER", 0.05),
        patch.object(sources, "GONE_AFTER", 0.02),
        patch.object(auto_brightness, "SETTLE", 0.01),
    ):
        yield fake
    assert not fake.overpainted


@pytest.fixture
def cover():
    """The picture that COVER has."""
    files = {}

    async def get(_hass, entity_id, timeout=10):
        from homeassistant.components.image import Image as HaImage
        return HaImage("image/png", files[entity_id])

    with patch.object(sources.image, "async_get_image", get):
        yield files


async def setup(hass, **options):
    hass.config.components.add("bluetooth_adapters")
    entry = MockConfigEntry(
        domain=DOMAIN, title="LED panel", unique_id=ADDRESS, data={"address": ADDRESS, "width": 32, "height": 32},
        options={"follow": [COVER], "transition": "none", **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def until(check):
    async with asyncio.timeout(3):
        while not check():
            await asyncio.sleep(0.005)


async def test_leaves_the_panel_alone_until_there_is_a_picture(hass, device, cover):
    await setup(hass)
    await asyncio.sleep(0.05)
    assert device.links == 0


async def test_follows_covers_and_goes_dark_after(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "2026-01-01T10:00:00")
    await until(lambda: device.content == ("live", b"\xff\0\0") and device.on)
    cover[COVER] = png("blue")
    hass.states.async_set(COVER, "2026-01-01T10:03:00")
    await until(lambda: device.content == ("live", b"\0\0\xff"))
    assert device.links == 1
    hass.states.async_set(COVER, "unavailable")
    await until(lambda: device.on is False)
    await until(lambda: device.lost is None)  # lets go, so the phone app can connect
    assert hass.states.get("binary_sensor.led_panel_connected").state == "off"


async def test_shows_the_cover_before_lighting_up(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on)
    assert device.history[:2] == [("live", b"\xff\0\0"), ("power", True)]


async def test_comes_back_after_a_lost_connection_and_a_refusal(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    device.refuse = 2  # refused again after the retry
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content and device.on)
    assert device.links == 2
    device.content = None
    device.lost()
    await until(lambda: device.content == ("live", b"\xff\0\0"))


async def test_says_why_it_cannot_be_reached(hass, device, cover):
    device.reachable = False
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: hass.states.get("light.led_panel").attributes["problem"])
    device.reachable = True
    await until(lambda: device.content)
    await until(lambda: hass.states.get("light.led_panel").attributes["problem"] is None)


async def test_animated_covers(hass, device, cover):
    entry = await setup(hass)
    cover[COVER] = gif()
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("gif", None))
    hass.config_entries.async_update_entry(entry, options=dict(entry.options) | {"animation": "live"})
    await hass.config_entries.async_reload(entry.entry_id)
    device.history.clear()
    await until(lambda: {h[1] for h in device.history if h[0] == "live"} == {b"\xff\0\0", b"\0\xff\0", b"\0\0\xff"})


async def test_an_upload_refused_once_is_tried_again(hass, device, cover):
    await setup(hass)
    cover[COVER] = gif()
    device.refuse = 1
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("gif", None) and device.on)
    assert device.links == 1
    assert not device.confirmed[0] and device.confirmed[-1]  # confirmed writes after the refusal


async def test_a_scrambled_still_is_sent_again_and_writes_stay_confirmed(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    device.refuse = 1
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("live", b"\xff\0\0") and device.on)
    assert device.links == 1 and device.confirmed[-1]


async def test_a_refused_animation_shows_its_first_frame(hass, device, cover):
    await setup(hass)
    cover[COVER] = gif()
    device.refuse = 3  # sent again once, then a second attempt
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("live", b"\xff\0\0") and device.on)
    assert device.links == 1


async def test_players_and_order(hass, device, cover):
    player = "media_player.living_room"
    await setup(hass, follow=[COVER, player])
    with patch.object(sources.Pictures, "_async_read", side_effect=lambda e: png("red" if e == COVER else "blue")):
        hass.states.async_set(player, "playing", {"entity_picture": "/a"})
        await until(lambda: device.content == ("live", b"\0\0\xff"))
        hass.states.async_set(COVER, "1")
        await until(lambda: device.content == ("live", b"\xff\0\0"))
        hass.states.async_set(COVER, "unavailable")
        await until(lambda: device.content == ("live", b"\0\0\xff"))
        hass.states.async_set(player, "paused", {"entity_picture": "/a"})
        await until(lambda: device.on is False)


async def test_from_a_gif_to_a_still_cover_and_back(hass, device, cover):
    await setup(hass)
    for number, (file, shown) in enumerate([(gif(), "gif"), (png("red"), "live"), (gif(), "gif"), (png("red"), "live")]):
        cover[COVER] = file
        hass.states.async_set(COVER, str(number))
        await until(lambda: device.content and device.content[0] == shown)
        assert device.drawing is (shown == "live")


async def test_off_stays_off_and_brightness(hass, device, cover):
    await setup(hass)
    await hass.services.async_call("light", "turn_off", {"entity_id": "light.led_panel"}, blocking=True)
    await until(lambda: device.on is False)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await asyncio.sleep(0.05)
    assert device.on is False
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel", "brightness": 128}, blocking=True)
    await until(lambda: device.on and device.brightness == 50 and device.content)


async def test_bluetooth_switch_lets_go_at_once(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on)
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.led_panel_bluetooth"}, blocking=True)
    await until(lambda: device.lost is None)
    links = device.links
    cover[COVER] = png("blue")
    hass.states.async_set(COVER, "2")
    await asyncio.sleep(0.05)
    assert device.links == links
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.led_panel_bluetooth"}, blocking=True)
    await until(lambda: device.content == ("live", b"\0\0\xff"))


async def test_a_chosen_picture_gives_way_to_the_next_cover(hass, device, cover, tmp_path):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on)
    target = {"entity_id": "light.led_panel"}
    with patch("custom_components.led_pixel_panel.light.async_read_media", return_value=png("lime")) as read:
        await hass.services.async_call(DOMAIN, "show_image", target | {"url": "https://example.com/a.png", "seconds": 1}, blocking=True)
        read.assert_awaited_once()
    await until(lambda: device.content == ("live", b"\0\xff\0"))
    await hass.services.async_call(DOMAIN, "clear_image", target, blocking=True)
    await until(lambda: device.content == ("live", b"\xff\0\0"))
    assert (await hass.config_entries.async_unload(hass.config_entries.async_entries(DOMAIN)[0].entry_id))
    await until(lambda: device.lost is None)


async def test_options_form_opens(hass, device, cover):
    entry = await setup(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] == "form"
    given = {
        "sources": {"follow": [COVER], "idle": "keep"},
        "art": {"art": ART[:1], "art_minutes": 5, "art_brightness": 30},
        "hours": {"on_when": SCHEDULE},
        "brightness": {"light_sensor": LUX, "darkest": 60, "brightest": 50, "bright_lux": 100},
        "look": {"fit": "whole", "scaling": "pixel", "auto_contrast": True, "rotation": "180", "transition": "slide", "transition_seconds": 1, "animation": "still"},
    }
    wrong = await hass.config_entries.options.async_configure(form["flow_id"], given)
    assert wrong["errors"] == {"base": "darkest_above_brightest"}
    given["brightness"]["darkest"] = 0
    done = await hass.config_entries.options.async_configure(form["flow_id"], given)
    assert done["type"] == "create_entry" and entry.options["rotation"] == "180"
    await hass.async_block_till_done()


LUX = "sensor.room_illuminance"
SCHEDULE = "schedule.art"
ART = [{"media_content_id": "media-source://media_source/local/a.png", "media_content_type": "image/png"},
       {"media_content_id": "media-source://media_source/local/b.png", "media_content_type": "image/png"}]


@pytest.fixture
def art():
    async def read(_hass, item):
        return png("yellow" if item.endswith("a.png") else "blue")

    with patch.object(sources, "async_read_media", read):
        yield


YELLOW, BLUE, RED = b"\xff\xff\0", b"\0\0\xff", b"\xff\0\0"


def choose(hass, mode):
    return hass.services.async_call("select", "select_option", {"entity_id": "select.led_panel_mode", "option": mode}, blocking=True)


async def test_followed_before_home_assistant_has_started(hass, device, cover):
    from homeassistant.core import CoreState
    hass.set_state(CoreState.starting)
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("live", RED) and device.on)


async def test_lights_up_with_the_picture_after_being_dark(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on)
    hass.states.async_set(COVER, "unavailable")
    await until(lambda: device.on is False)
    hass.states.async_set(COVER, "2")
    await until(lambda: device.on and device.content == ("live", RED) and device.drawing)


async def test_back_to_the_cover_without_going_dark(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.content)
    target = {"entity_id": "light.led_panel"}
    with patch("custom_components.led_pixel_panel.light.async_read_media", return_value=png("lime")):
        await hass.services.async_call(DOMAIN, "show_image", target | {"url": "https://example.com/a.png"}, blocking=True)
    await until(lambda: device.content == ("live", b"\0\xff\0"))
    await hass.services.async_call(DOMAIN, "clear_image", target, blocking=True)
    await until(lambda: device.content == ("live", RED))
    assert ("power", False) not in device.history


async def test_a_cover_that_cannot_be_read_at_first(hass, device, cover):
    await setup(hass)
    with patch.object(sources, "READ_AGAIN", (0.01, 0.01)):
        tries = iter([HomeAssistantError("not yet"), HomeAssistantError("not yet"), png("red")])

        async def read(_self, _entity):
            if isinstance(result := next(tries), Exception):
                raise result
            return result

        with patch.object(sources.Pictures, "_async_read", read):
            hass.states.async_set(COVER, "1")
            await until(lambda: device.content == ("live", RED))


async def test_art_when_there_is_no_music_and_its_brightness(hass, device, cover, art):
    await setup(hass, art=ART[:1], art_brightness=20)
    await until(lambda: device.content == ("live", YELLOW) and device.on and device.brightness == 20)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("live", RED) and device.brightness == 100)
    hass.states.async_set(COVER, "unavailable")
    await until(lambda: device.content == ("live", YELLOW) and device.brightness == 20)
    assert ("power", False) not in device.history


async def test_art_changes_by_itself(hass, device, cover, art):
    await setup(hass, art=ART, art_minutes=0.0005)
    await until(lambda: {("live", YELLOW), ("live", BLUE)} <= set(device.history))


async def test_schedule_and_modes(hass, device, cover, art):
    hass.states.async_set(SCHEDULE, "off")
    await setup(hass, art=ART[:1], art_when=SCHEDULE)
    await asyncio.sleep(0.05)
    assert device.links == 0
    hass.states.async_set(SCHEDULE, "on")
    await until(lambda: device.content == ("live", YELLOW) and device.on)
    hass.states.async_set(SCHEDULE, "off")
    await until(lambda: device.on is False)
    await choose(hass, "art")
    await until(lambda: device.content == ("live", YELLOW) and device.on)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await asyncio.sleep(0.05)
    assert device.content == ("live", YELLOW)
    await choose(hass, "follow")
    await until(lambda: device.content == ("live", RED))
    hass.states.async_set(COVER, "unavailable")
    hass.states.async_set(SCHEDULE, "on")
    await until(lambda: device.on is False)


async def test_fades_between_covers_and_to_dark(hass, device, cover):
    panel_module.BLANK_AFTER = 0
    await setup(hass, transition="fade", transition_seconds=0.3)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.content == ("live", RED))
    device.history.clear()
    cover[COVER] = png("blue")
    hass.states.async_set(COVER, "2")
    await until(lambda: device.content == ("live", BLUE))
    reds = [shown[0] for _, shown in device.history]
    assert 3 <= len(reds) <= 8 and reds == sorted(reds, reverse=True)
    device.history.clear()
    hass.states.async_set(COVER, "unavailable")
    await until(lambda: device.on is False)
    # Stored black as well, so that it also starts dark when it gets power again.
    assert device.history[-3:] == [("live", b"\0\0\0"), ("gif", None), ("power", False)]


async def test_stores_black_only_once(hass, device, cover):
    panel_module.BLANK_AFTER = 0
    await setup(hass)
    for _ in range(2):
        cover[COVER] = png("red")
        hass.states.async_set(COVER, "1")
        await until(lambda: device.on and device.content == ("live", b"\xff\0\0"))
        hass.states.async_set(COVER, "unavailable")
        await until(lambda: device.on is False)
    assert device.history.count(("gif", None)) == 1


async def test_a_newer_cover_cuts_a_fade_short(hass, device, cover):
    await setup(hass, transition="fade", transition_seconds=5)
    for number, colour in enumerate(["red", "blue", "yellow"]):
        cover[COVER] = png(colour)
        hass.states.async_set(COVER, str(number))
        await asyncio.sleep(0.15)
    assert ("live", BLUE) in device.history


@pytest.mark.parametrize("kind", transition.TRANSITIONS[1:])
def test_every_transition_keeps_the_size_and_moves(kind):
    one, other = bytes(range(96)) * 32, bytes(reversed(range(96))) * 32
    half = transition.between(kind, one, other, 32, 32, 0.4)
    assert len(half) == len(one) and half not in (one, other)
    assert transition.between(kind, one, other, 32, 32, 0) == one
    assert transition.between(kind, one, other, 32, 32, 1) == other


async def test_brightness_follows_the_room_with_an_offset(hass, device, cover, art):
    hass.states.async_set(LUX, "unknown")
    await setup(hass, light_sensor=LUX, art=ART[:1], art_brightness=50)
    await until(lambda: device.on)
    hass.states.async_set(LUX, "80")
    await until(lambda: device.brightness == 20)  # 40, and art gets half of it
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.brightness == 40)
    hass.states.async_set(LUX, "0")
    await until(lambda: device.brightness == 2)
    hass.states.async_set(LUX, "unavailable")
    await asyncio.sleep(0.05)
    assert device.brightness == 2
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel", "brightness_pct": 4}, blocking=True)
    await until(lambda: device.brightness == 4)
    assert hass.states.get("number.led_panel_brightness_adjustment").state == "100"  # twice as bright
    hass.states.async_set(LUX, "40")
    await until(lambda: device.brightness == 40)  # twice the 20 it asks for
    await hass.services.async_call("number", "set_value", {"entity_id": "number.led_panel_brightness_adjustment", "value": -50}, blocking=True)
    await until(lambda: device.brightness == 10)
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel", "brightness_pct": 100}, blocking=True)
    await until(lambda: hass.states.get("number.led_panel_brightness_adjustment").state == "400")  # as far as it goes


async def test_off_in_a_dark_room(hass, device, cover):
    hass.states.async_set(LUX, "50")
    await setup(hass, light_sensor=LUX, darkest=0)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.brightness == 25)
    hass.states.async_set(LUX, "0")
    await until(lambda: device.on is False)
    await until(lambda: device.lost is None)  # lets go, so the phone app can connect
    light = hass.states.get("light.led_panel")
    assert light.state == "on" and light.attributes["brightness"] == 0  # comes back by itself
    hass.states.async_set(LUX, "1.5")  # 0.75%: not enough to come back
    await asyncio.sleep(0.05)
    assert device.on is False
    hass.states.async_set(LUX, "4")
    await until(lambda: device.on and device.brightness == 2 and device.content == ("live", RED))
    hass.states.async_set(LUX, "0")
    await until(lambda: device.on is False)
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel", "brightness_pct": 10}, blocking=True)
    await until(lambda: device.on and device.brightness == 10)
    assert hass.states.get("number.led_panel_brightness_adjustment").state == "0"
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel", "brightness": 0}, blocking=True)
    await until(lambda: device.on is False and hass.states.get("light.led_panel").state == "off")


async def test_a_dark_room_is_not_remembered(hass, device, cover):
    mock_restore_cache(hass, [State("light.led_panel", "on", {"brightness": 0})])
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.content == ("live", RED))


async def test_on_and_off_hours(hass, device, cover):
    hass.states.async_set(SCHEDULE, "off")
    await setup(hass, on_when=SCHEDULE)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on is False)
    hass.states.async_set(SCHEDULE, "on")
    await until(lambda: device.on and device.content == ("live", RED))
    hass.states.async_set(SCHEDULE, "off")
    await until(lambda: device.on is False)
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.led_panel"}, blocking=True)
    await until(lambda: device.on)  # by hand, until the hours change
    hass.states.async_set(SCHEDULE, "on")
    hass.states.async_set(SCHEDULE, "off")
    await until(lambda: device.on is False)
    hass.states.async_set(SCHEDULE, "unavailable")
    await until(lambda: device.on)
    await hass.services.async_call("light", "turn_off", {"entity_id": "light.led_panel"}, blocking=True)
    await until(lambda: device.on is False)
    hass.states.async_set(SCHEDULE, "off")
    hass.states.async_set(SCHEDULE, "on")
    await asyncio.sleep(0.05)
    assert device.on is False  # off by hand stays off


async def test_no_offset_without_a_sensor(hass, device, cover):
    await setup(hass)
    assert hass.states.get("number.led_panel_brightness_adjustment") is None



async def test_waits_before_storing_black(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.content == ("live", b"\xff\0\0"))
    hass.states.async_set(COVER, "1", {"is_active": False})  # keeps its picture, but the music stopped
    await until(lambda: device.on is False)
    assert ("gif", None) not in device.history



async def test_leaves_live_pictures_for_the_stored_program_before_an_upload(hass, device, cover):
    await setup(hass)
    cover[COVER] = png("red")
    hass.states.async_set(COVER, "1")
    await until(lambda: device.on and device.content == ("live", b"\xff\0\0"))
    device.modes = []
    cover[COVER] = gif()
    hass.states.async_set(COVER, "2")
    await until(lambda: device.content == ("gif", None))
    assert device.modes == [0]  # not 2, which some panels answer by keeping the live picture



async def test_a_lost_connection_does_not_upload_the_animation_again(hass, device, cover):
    await setup(hass, animation="upload")
    cover[COVER] = gif()
    hass.states.async_set(COVER, "1")
    await until(lambda: device.content == ("gif", None) and device.on)
    uploads = device.history.count(("gif", None))
    device.lost()
    await asyncio.sleep(0.2)
    assert device.history.count(("gif", None)) == uploads, device.history


async def test_deleting_the_panel_leaves_no_file_behind(hass, device, cover, hass_storage):
    entry = MockConfigEntry(domain=DOMAIN, title="LED panel", unique_id=ADDRESS,
                            data={"address": ADDRESS, "width": 32, "height": 32}, options={"follow": [COVER]})
    key = f"led_pixel_panel.{entry.entry_id}"
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": {"stored": "blank"}}
    hass.config.components.add("bluetooth_adapters")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage
