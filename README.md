# LED Pixel Panel

Home Assistant integration for Bluetooth LED panels that normally use the iPixel Color app, such as the Action LED pixel board (ACT1026, 32x32).

> **Status: early.** Works on a real ACT1026 through Home Assistant. Other sizes should work, but have not been tried.

## What it does

- **Follows pictures:** any media player or `image` entity, so album covers appear by themselves. Choose several, and the first that has a picture is shown.
- **Shows art:** pictures and GIFs that you choose or upload, one after the other. All day, or only while a schedule is on, and at its own brightness if you like.
- **Shows one picture** on request, for a while or until the next cover.
- **Comfortable brightness:** follows a light sensor if you choose one. The slider and **Brightness adjustment** make it lighter or darker than that, in percent, so +50% is half again as bright by day and by night.
- **Dark means dark:** when nothing is shown, the panel turns off. After 5 minutes dark it also keeps a black picture in its storage, so it starts dark after a power cut instead of showing its own screen. It writes that black picture only when something else was stored, so pauses and gaps between songs cost nothing.
- **Knows when the music stopped:** a followed image entity that keeps its last picture but reports `is_active: false` counts as having nothing to show.
- **Sharp on 32x32:** choose how pictures are scaled (Sharp, Smooth or Pixel), and turn on **Auto contrast** for dull covers.
- Fades, slides or dissolves from one picture to the next.
- When there is nothing to show, the LEDs turn off. Or it keeps the last picture, or goes back to what is stored on the panel.

Every panel is a device of its own with its own pictures, art and settings. It needs no other integration.

| Mode | Shows |
| --- | --- |
| Auto | Followed pictures, otherwise art |
| Music and followed pictures only | No art |
| Art only | Art, also outside its schedule |

Use the panel's light to turn it off or change the brightness.

## Set up

1. In the Marketplace (HACS before Home Assistant 2026.11), open the menu, choose **Custom repositories**, and add `https://github.com/vibribbonee/ha-led-pixel-panel` as an **Integration**. Download **LED Pixel Panel** and restart Home Assistant. Without it, copy `custom_components/led_pixel_panel` to the `custom_components` folder instead.
2. Disconnect the panel in the iPixel Color app. Only one thing can be connected to it.
3. The panel is found by itself under **Settings > Devices & services**. It must be near a Bluetooth adapter or a proxy that allows connections.
4. Choose **Configure**, and pick what to follow and which art to show. For set times, first make a schedule under **Settings > Devices & services > Helpers**.

To use the phone app again, turn off the panel's **Bluetooth** switch.

## Show a picture

Use the action **Show a picture** (`led_pixel_panel.show_image`) and choose or upload one, or in an automation:

```yaml
action: led_pixel_panel.show_image
target:
  entity_id: light.led_panel_32x32
data:
  url: https://example.com/picture.gif
  seconds: 30
```

[How the panel works](docs/PROTOCOL.md)
