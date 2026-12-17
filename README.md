# LED Pixel Panel

Home Assistant integration for Bluetooth LED panels that normally use the iPixel Color app, such as the Action LED pixel board (ACT1026, 32x32).

> **Status: early.** Tested against a simulated panel. Sending pictures has been tried on a real ACT1026, but not yet from Home Assistant.

## What it does

- Follows any `image` entity or media player, so album covers appear by themselves. Choose several: the first that has a picture is shown. Any number of panels can follow the same one.
- Shows a picture or GIF that you choose, upload, or give as an address, for a while or until the next cover.
- Turns the LEDs off when there is nothing to show, or goes back to what is stored on the panel.
- On, off, brightness, rotation, and a preview for dashboards.

## Set up

1. In the Marketplace (HACS before Home Assistant 2026.11), open the menu, choose **Custom repositories**, and add `https://github.com/vibribbonee/ha-led-pixel-panel` as an **Integration**. Download **LED Pixel Panel** and restart Home Assistant. Without it, copy `custom_components/led_pixel_panel` to the `custom_components` folder instead.
2. Disconnect the panel in the iPixel Color app. Only one thing can be connected to it.
3. The panel is found by itself under **Settings > Devices & services**. It must be near a Bluetooth adapter or a proxy that allows connections.
4. Choose **Configure** and pick the pictures to follow.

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
