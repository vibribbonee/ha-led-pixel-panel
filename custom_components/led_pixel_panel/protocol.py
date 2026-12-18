"""Packets for iPixel Color panels. See docs/PROTOCOL.md."""
from __future__ import annotations

from datetime import datetime
import zlib

WRITE = "0000fa02-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000fa03-0000-1000-8000-00805f9b34fb"
BLOCK = 12288
SIZES = {
    0x80: (64, 64), 0x81: (32, 32), 0x82: (32, 16), 0x83: (64, 16), 0x84: (96, 16), 0x85: (64, 20),
    0x86: (128, 32), 0x87: (144, 16), 0x88: (192, 16), 0x89: (48, 24), 0x8A: (64, 32), 0x8B: (96, 32),
    0x8C: (128, 32), 0x8D: (96, 32), 0x8E: (160, 32), 0x8F: (192, 32), 0x90: (256, 32), 0x91: (320, 32),
    0x92: (384, 32), 0x93: (448, 32),
}


def live(rgb: bytes) -> list[bytes]:
    """A picture that is shown without being stored. rgb has three bytes per pixel, row by row."""
    return [
        (len(part) + 9).to_bytes(2, "little") + bytes((0, 0, 2 if at else 0)) + BLOCK.to_bytes(4, "little") + part
        for at, part in _blocks(rgb)
    ]


def stored(file: bytes, *, gif: bool, slot: int = 0) -> list[bytes]:
    """A PNG or GIF file of exactly the panel's size. Wait for an answer after each block."""
    kind, marker = (3, 2) if gif else (2, 0)
    return [
        (len(part) + 15).to_bytes(2, "little") + bytes((kind, 0, 2 if at else 0)) + len(file).to_bytes(4, "little")
        + zlib.crc32(file).to_bytes(4, "little") + bytes((marker, slot)) + part
        for at, part in _blocks(file)
    ]


def hello(now: datetime) -> bytes:
    """Sets the clock. The panel answers with its type."""
    return bytes((8, 0, 1, 0x80, now.hour, now.minute, now.second, 0))


def brightness(percent: int) -> bytes:
    return bytes((5, 0, 4, 0x80, max(1, min(100, percent))))


def power(on: bool) -> bytes:
    return bytes((5, 0, 7, 1, on))


def drawing(on: bool) -> bytes:
    """Without this, a stored GIF keeps playing over live pictures. On clears the screen; off keeps what is shown.

    Some panels ignore the variant that keeps the screen (3) and let their own program paint over live pictures.
    """
    return bytes((5, 0, 4, 1, 1 if on else 2))


def own_program() -> bytes:
    """Out of drawing, and back to what is stored on the panel."""
    return bytes((5, 0, 4, 1, 0))


def size(answer: bytes) -> tuple[int, int] | None:
    """Width and height from the answer to hello()."""
    return SIZES.get(answer[4]) if is_hello(answer) else None


def is_hello(answer: bytes) -> bool:
    return len(answer) > 5 and answer[2:4] == b"\x01\x80"


def status(answer: bytes, block: bytes) -> int | None:
    """How this block went: 0 refused, 1 go on, 2 no space, 3 complete. None if it answers something else."""
    return answer[4] if len(answer) == 5 and answer[0] == 5 and answer[2:4] == block[2:4] else None


def _blocks(data: bytes):
    return ((at, data[at : at + BLOCK]) for at in range(0, len(data), BLOCK))
