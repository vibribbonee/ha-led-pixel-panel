"""Turns any picture or GIF into what fits on the panel. Slow; call it in an executor."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from PIL import Image, ImageFilter, ImageOps, ImageSequence

MAX_FRAMES = 60
MAX_PIXELS = 40_000_000
SCALINGS = ["sharp", "smooth", "pixel"]
SHARPEN = 0.6  # kept low: on LEDs, halos show sooner than on a screen
MAX_GAIN = 1.8


@dataclass(frozen=True)
class Picture:
    """frames holds (RGB bytes, seconds). One frame for a still picture."""

    width: int
    height: int
    frames: tuple[tuple[bytes, float], ...]

    @property
    def animated(self) -> bool:
        return len(self.frames) > 1

    @property
    def still(self) -> Picture:
        return Picture(self.width, self.height, self.frames[:1])

    @property
    def fingerprint(self) -> str:
        digest = sha256()
        for rgb, seconds in self.frames:
            digest.update(rgb + str(seconds).encode())
        return digest.hexdigest()

    def gif(self, scale: int = 1) -> bytes:
        """Every frame whole, with its own colours.

        Image libraries store only the part of a frame that changed. The panels cannot play
        such frames: they show the first one and stop. So each frame is written as its own
        picture and the pictures are put together here.
        """
        width, height = self.width * scale, self.height * scale
        out = bytearray(b"GIF89a" + width.to_bytes(2, "little") + height.to_bytes(2, "little") + bytes((0, 0, 0)))
        out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # play forever
        for rgb, seconds in self.frames:
            single = BytesIO()
            self._image(rgb, scale).quantize(256, dither=Image.Dither.NONE).save(single, "GIF", interlace=False)
            out += _frame(single.getvalue(), max(1, round(seconds * 100)))
        out += b"\x3b"
        return bytes(out)

    def preview(self, scale: int = 8) -> tuple[str, bytes]:
        """Content type and file, enlarged so that it stays sharp on a dashboard."""
        if self.animated:
            return "image/gif", self.gif(scale)
        out = BytesIO()
        self._image(self.frames[0][0], scale).save(out, "PNG")
        return "image/png", out.getvalue()

    def _image(self, rgb: bytes, scale: int) -> Image.Image:
        image = Image.frombytes("RGB", (self.width, self.height), rgb)
        return image if scale == 1 else image.resize((self.width * scale, self.height * scale), Image.Resampling.NEAREST)


def prepare(
    data: bytes, width: int, height: int, *, crop: bool = True, rotation: int = 0, scaling: str = "sharp", auto_contrast: bool = False,
) -> Picture:
    """Raises ValueError when data is not a picture that can be read. scaling is one of SCALINGS."""
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > MAX_PIXELS:
                raise ValueError("The picture is too large")
            count = getattr(source, "n_frames", 1)
            step = max(1, -(-count // MAX_FRAMES)) # leave frames out evenly, and show the others longer
            frames: list[tuple[bytes, float]] = []
            held = 0.0
            for index, frame in enumerate(ImageSequence.Iterator(source)):
                held += max(20, frame.info.get("duration") or 100) / 1000 if count > 1 else 0
                if index % step == 0:
                    frames.append((_fit(frame, width, height, crop, rotation, scaling), 0.0))
                if index % step == step - 1 or index == count - 1:
                    frames[-1] = (frames[-1][0], held)
                    held = 0.0
    except ValueError:
        raise
    except Exception as err:  # Pillow raises many kinds for broken files
        raise ValueError("This file is not a picture that can be read") from err
    if auto_contrast:
        frames = _stretched(frames)
    merged: list[tuple[bytes, float]] = []
    for rgb, seconds in frames:
        if merged and merged[-1][0] == rgb:
            merged[-1] = (rgb, merged[-1][1] + seconds)
        else:
            merged.append((rgb, seconds))
    return Picture(width, height, tuple(merged))


def _fit(frame: Image.Image, width: int, height: int, crop: bool, rotation: int, scaling: str) -> bytes:
    image = ImageOps.exif_transpose(frame).convert("RGBA")
    image = Image.alpha_composite(Image.new("RGBA", image.size, (0, 0, 0, 255)), image).convert("RGB")
    target = (height, width) if rotation in (90, 270) else (width, height)
    # Small pictures are pixel art: keep their hard edges.
    small = image.width <= target[0] and image.height <= target[1]
    method = {"sharp": Image.Resampling.BOX, "smooth": Image.Resampling.LANCZOS}.get(scaling) if not small else None
    image = (ImageOps.fit if crop else ImageOps.pad)(image, target, method or Image.Resampling.NEAREST)
    if scaling == "sharp" and not small:
        # Averaging pixels softens edges; this moves every pixel away from the average of its neighbours.
        image = Image.blend(image.filter(ImageFilter.BoxBlur(1)), image, 1 + SHARPEN)
    if rotation:
        image = image.rotate(-rotation, expand=True)
    return image.tobytes()


def _stretched(frames: list[tuple[bytes, float]]) -> list[tuple[bytes, float]]:
    """Stretches brightness so the darkest parts are black and the brightest full, ignoring the outermost 1%.

    Every colour and frame changes alike, which keeps hues and does not flicker. Limited, so a dark picture stays dark.
    """
    images = [Image.frombytes("RGB", (len(rgb) // 3, 1), rgb) for rgb, _ in frames]
    count = [sum(column) for column in zip(*(i.convert("L").histogram() for i in images))]
    edge = sum(count) // 100

    def first(steps: range) -> int:
        seen = 0
        for level in steps:
            seen += count[level]
            if seen > edge:
                return level
        return steps[-1]

    low, high = min(first(range(256)), 64), first(range(255, -1, -1))
    gain = min(255 / max(high - low, 1), MAX_GAIN)
    # The brightest part never gets darker. Otherwise one flat colour, all of it "darkest", would turn black.
    low = max(0, min(low, int(high * (1 - 1 / gain))))
    if low == 0 and gain <= 1:
        return frames
    table = [max(0, min(255, round((v - low) * gain))) for v in range(256)] * 3
    return [(image.point(table).tobytes(), seconds) for image, (_, seconds) in zip(images, frames)]


def _frame(gif: bytes, centiseconds: int) -> bytes:
    """The picture of a one-frame GIF, with its colours, as one frame of an animation."""
    flags = gif[10]
    colours = 3 << ((flags & 7) + 1) if flags & 0x80 else 0
    at = 13
    table, at = gif[at : at + colours], at + colours
    while gif[at] == 0x21:  # extensions of the single picture are not needed
        at += 2
        while gif[at]:
            at += gif[at] + 1
        at += 1
    if gif[at] != 0x2C:
        raise ValueError("Not a GIF picture")
    descriptor = bytearray(gif[at : at + 10])
    if table:
        descriptor[9] = (descriptor[9] & 0x40) | 0x80 | (flags & 7)  # its colours travel with the frame
    control = b"\x21\xf9\x04\x04" + centiseconds.to_bytes(2, "little") + b"\x00\x00"  # disposal 1: keep
    return control + bytes(descriptor) + table + gif[at + 10 : gif.rindex(b"\x3b")]
