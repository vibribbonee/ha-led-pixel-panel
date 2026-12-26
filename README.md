<img src="custom_components/led_pixel_panel/brand/icon.png" alt="" width="64" height="64" align="right">

# LED Pixel Panel

Album covers and pixel art on a Bluetooth LED panel, from Home Assistant. For panels that use the iPixel Color app, such as the Action LED pixel board.

![An album cover, and how the panel shows it](docs/panel.jpg)

- Shows the cover of what's playing, and your own pictures and GIFs when nothing is
- Goes dark when there is nothing to show, also after a power cut
- Follows a light sensor, so it's never too bright at night, or off in a dark room
- Keeps to on and off hours, from a schedule
- Fades, slides or dissolves between pictures

Tested on a 32x32 panel (ACT1026). Other sizes should work, but haven't been tried.

## Setup

[![Add to Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=vibribbonee&repository=ha-led-pixel-panel&category=integration)

1. Install it with the button above and restart Home Assistant.
2. Disconnect the panel in the iPixel Color app. Only one thing can be connected to it.
3. The panel shows up under **Settings → Devices & services**. Add it, and choose what it should show.

It has to be near a Bluetooth adapter or proxy. To use the phone app again, turn off the panel's **Bluetooth** switch.

## Everyday use

- **On, off and brightness:** the panel's light.
- **Mode:** Auto shows covers, then art. Or choose only covers, or only art.
- **Everything else** is under **Configure**: on and off hours, when to show art, the light sensor, scaling, transitions.

## In automations

```yaml
action: led_pixel_panel.show_image
target:
  entity_id: light.led_panel_32x32
data:
  url: https://example.com/picture.gif
  seconds: 30
```

[How the panel works](docs/PROTOCOL.md)
