# Protocol

**Seen** means observed on a real ACT1026 (firmware 11.4) with iPixel Color 3.8.1, from the bytes that app writes to the Android log, or by sending them from our own test. **Reported** comes from other open projects and still has to be tried.

## Connection

- Advertises as `LED_BLE_` plus eight hex digits. **Seen**
- One connection at a time: while the phone app is connected, nothing else can be. **Reported**
- Write to `0000fa02-…`, answers arrive as notifications on `0000fa03-…`. **Seen**
- A stored GIF must have every frame at full size. Most image libraries save only the part of a frame that changed; the panel then shows the first frame and stops. **Seen**
- `0000fa02-…` takes both confirmed writes and writes without response. Through a Bluetooth proxy on a weak link, writes without response can get lost, and the panel then shows a scrambled picture or answers `0`. Confirmed writes avoid that, but are much slower, so the integration only switches to them after such an answer. **Seen**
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

### Drawing mode

Send `05 00 04 01 01` before the first live picture. Without it, a GIF stored on the panel keeps playing and paints over each live picture, which looks like flicker. **Seen**

`05 00 04 01 03` does the same without clearing the screen first, but a second ACT1026 with the same answer to the first message ignored it and kept showing its own screen between live pictures. `01` held on both. **Seen**

`05 00 04 01 02` leaves the mode again and is what this integration sends before a stored picture. The panel accepted both and answers `05 00 04 01 01`, so look at bytes 2 and 3 to tell which message an answer belongs to. **Seen**

Reported: 1 enters with a cleared panel, 0 leaves and goes back to the stored program. **Seen:** after `02`, one panel sometimes kept showing the last live picture over a GIF uploaded next. `00` after the upload made it play the GIF only once, so the integration sends `00` before an upload instead.

Send a live picture again after switching the panel on. One that was sent while it was off is not shown, and the screen stays black. **Seen**

## Stored pictures

**Seen** for a GIF in slot 0, reported for the rest: PNG is type `02 00`, GIF type `03 00`, in blocks of up to 12288 bytes. Each has a 15-byte header: the nine bytes above with the full file length, then its CRC32, `00` (PNG) or `02` (GIF), and the slot. The panel answers each block before the next is sent; the last answer to a GIF is `05 00 03 00 03`.

## Small commands

**Reported:** brightness `05 00 04 80 level`, power `05 00 07 01 on`, upside down `05 00 06 80 on`.

## To find out

- Whether a live picture stays when the connection drops, and how long.
- Whether a GIF in slot 0 is kept in flash. Every cover written to flash would wear it.
- The frame rate through a Bluetooth proxy.

Useful references: [pypixelcolor](https://github.com/lucagoc/pypixelcolor) (MIT). Some Home Assistant integrations for these panels are GPL; do not copy their code into this project.
