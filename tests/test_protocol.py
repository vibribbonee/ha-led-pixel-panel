import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components" / "led_pixel_panel"))
import protocol


def test_live_matches_the_app():
    (message,) = protocol.live(bytes(32 * 32 * 3))
    assert message[:9].hex(" ") == "09 0c 00 00 00 00 30 00 00"
    assert len(message) == 3081


def test_stored_blocks():
    first, second = protocol.stored(bytes(12288 + 10), gif=True, slot=3)
    assert first[:9].hex(" ") == "0f 30 03 00 00 0a 30 00 00"
    assert first[13:15] == b"\x02\x03" and len(first) == 12303
    assert second[:5].hex(" ") == "19 00 03 00 02" and first[9:13] == second[9:13]
