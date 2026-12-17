# Protocol

**Seen** means observed on a real ACT1026 (firmware 11.4) with iPixel Color 3.8.1, from the bytes that app writes to the Android log, or by sending them from our own test. **Reported** comes from other open projects and still has to be tried.

## Connection

- Advertises as `LED_BLE_` plus eight hex digits. **Seen**
- One connection at a time: while the phone app is connected, nothing else can be. **Reported**
- Write to `0000fa02-…`, answers arrive as notifications on `0000fa03-…`. **Seen**
- The app agrees an MTU of 517 and writes 509 bytes at a time. **Seen**
- The answer to the device query has the type in byte 4: `81` is 32x32. **Seen**

## Live picture (not stored)

**Seen**, for a full 32x32 picture:

| Bytes | Meaning |
| --- | --- |
| `09 0c` | Length of the whole message, little-endian: 3081 |
| `00 00` | Live picture |
| `00` | First block |
| `00 30 00 00` | Always 12288, also when the picture is smaller |
| 3072 bytes | Pixels from the top left, row by row, as red, green, blue |

The panel answers `05 00 00 00 01`. Sending took 18 ms and the answer came 76 ms later, and 80 pictures in a row ran at 8.4 a second, each answered, with a phone nearby. Another project sends a JPEG here instead; this panel got plain pixels.

## Stored pictures

**Seen** for a GIF in slot 0, reported for the rest: PNG is type `02 00`, GIF type `03 00`, in blocks of up to 12288 bytes. Each has a 15-byte header: the nine bytes above with the full file length, then its CRC32, `00` (PNG) or `02` (GIF), and the slot. The panel answers each block before the next is sent; the last answer to a GIF is `05 00 03 00 03`.

## Small commands

**Reported:** brightness `05 00 04 80 level`, power `05 00 07 01 on`, upside down `05 00 06 80 on`.

## To find out

- Why the panel flickered between pictures when live ones were sent right after a GIF. Perhaps it needs drawing mode first (`05 00 04 01 mode`, reported: 1 clears, 3 keeps what is shown, 2 leaves and keeps, 0 leaves and goes back to the stored program).
- Whether a live picture stays when the connection drops, and how long.
- Whether a GIF in slot 0 is kept in flash. Every cover written to flash would wear it.
- The frame rate through a Bluetooth proxy.

Useful references: [pypixelcolor](https://github.com/lucagoc/pypixelcolor) (MIT). Some Home Assistant integrations for these panels are GPL; do not copy their code into this project.
