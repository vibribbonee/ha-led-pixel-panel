"""Packets for iPixel Color panels. See docs/PROTOCOL.md."""
from __future__ import annotations

import zlib

BLOCK = 12288
SIZES = {0x80: (64, 64), 0x81: (32, 32), 0x82: (32, 16), 0x83: (64, 16), 0x84: (96, 16), 0x85: (64, 20)}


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


def _blocks(data: bytes):
    return ((at, data[at : at + BLOCK]) for at in range(0, len(data), BLOCK))
