"""Pictures in between two others."""
from __future__ import annotations

from random import Random

from PIL import Image

NONE, FADE, BLACK, SLIDE, DISSOLVE = TRANSITIONS = ["none", "fade", "black", "slide", "dissolve"]


def between(kind: str, before: bytes, after: bytes, width: int, height: int, done: float) -> bytes:
    """done goes from 0 to 1. All pictures are RGB, row by row."""
    if done <= 0:
        return before
    if done >= 1:
        return after
    if kind == SLIDE:
        split, row = round(width * done) * 3, width * 3
        return b"".join(
            before[at + split : at + row] + after[at : at + split] for at in range(0, len(before), row)
        )
    if kind == DISSOLVE:
        order = Random(0).sample(range(width * height), round(width * height * done))
        mixed = bytearray(before)
        for pixel in order:
            mixed[pixel * 3 : pixel * 3 + 3] = after[pixel * 3 : pixel * 3 + 3]
        return bytes(mixed)
    if kind == BLACK:
        black = bytes(len(before))
        if done < 0.5:
            return _blend(before, black, done * 2, width, height)
        return _blend(black, after, done * 2 - 1, width, height)
    return _blend(before, after, done, width, height)


def _blend(one: bytes, other: bytes, part: float, width: int, height: int) -> bytes:
    size = (width, height)
    return Image.blend(Image.frombytes("RGB", size, one), Image.frombytes("RGB", size, other), part).tobytes()
