from io import BytesIO

from PIL import Image
import pytest

from custom_components.led_pixel_panel import protocol
from custom_components.led_pixel_panel.picture import prepare


def test_live_matches_the_app():
    (message,) = protocol.live(bytes(32 * 32 * 3))
    assert message[:9].hex(" ") == "09 0c 00 00 00 00 30 00 00"
    assert len(message) == 3081


def test_stored_blocks():
    first, second = protocol.stored(bytes(12288 + 10), gif=True, slot=3)
    assert first[:9].hex(" ") == "0f 30 03 00 00 0a 30 00 00"
    assert first[13:15] == b"\x02\x03" and len(first) == 12303
    assert second[:5].hex(" ") == "19 00 03 00 02" and first[9:13] == second[9:13]


def test_answers_seen_on_a_real_panel():
    hello = bytes.fromhex("0c0001808100000000010001")
    live, gif = protocol.live(bytes(3072))[0], protocol.stored(b"GIF", gif=True)[0]
    assert protocol.size(hello) == (32, 32) and protocol.status(hello, live) is None
    assert protocol.status(bytes.fromhex("0500000001"), live) == 1
    assert protocol.status(bytes.fromhex("0500030003"), gif) == 3
    assert protocol.status(bytes.fromhex("0500040101"), live) is None  # this one answers drawing()


def _file(image, kind="PNG", **options):
    out = BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def test_fills_or_shows_all_and_rotates():
    wide = Image.new("RGB", (200, 100), "red")
    assert prepare(_file(wide), 32, 32).frames[0][0] == b"\xff\0\0" * 1024
    assert prepare(_file(wide), 32, 32, crop=False).frames[0][0][:3] == b"\0\0\0"
    left = Image.new("RGB", (32, 32))
    left.paste("blue", (0, 0, 16, 32))
    top = prepare(_file(left), 32, 32, rotation=90).frames[0][0]
    assert top[:3] == b"\0\0\xff" and top[-3:] == b"\0\0\0"


def test_keeps_the_length_of_a_long_gif():
    frames = [Image.new("RGB", (64, 64), (i, 0, 255 - i)) for i in range(150)]
    picture = prepare(_file(frames[0], "GIF", save_all=True, append_images=frames[1:], duration=40), 32, 32)
    assert picture.animated and len(picture.frames) <= 60
    assert sum(s for _, s in picture.frames) == pytest.approx(6.0, abs=.1)
    again = Image.open(BytesIO(picture.gif()))
    assert again.size == (32, 32) and again.n_frames == len(picture.frames)


def test_refuses_what_is_not_a_picture():
    with pytest.raises(ValueError):
        prepare(b"hello", 32, 32)


def test_scaling_and_auto_contrast():
    stripes = Image.new("RGB", (320, 320))
    for x in range(0, 320, 40):
        stripes.paste("white", (x, 0, x + 20, 320))
    pixel = prepare(_file(stripes), 32, 32, scaling="pixel").frames[0][0]
    assert set(pixel) <= {0, 255}
    sharp, smooth = (prepare(_file(stripes), 32, 32, scaling=s).frames[0][0] for s in ("sharp", "smooth"))
    assert sharp != smooth and max(sharp) == 255 and min(sharp) == 0
    dull = Image.new("RGB", (64, 64), (60, 60, 60))
    dull.paste((140, 100, 120), (0, 0, 32, 64))
    flat = prepare(_file(dull), 32, 32, scaling="pixel").frames[0][0]
    bright = prepare(_file(dull), 32, 32, scaling="pixel", auto_contrast=True).frames[0][0]
    assert max(bright) - min(bright) > max(flat) - min(flat) and max(bright) > 240
    small = Image.new("RGB", (16, 16), (60, 60, 60))
    assert prepare(_file(small), 32, 32, auto_contrast=True).frames[0][0][:3] != b"\0\0\0"  # a flat picture is left alone
