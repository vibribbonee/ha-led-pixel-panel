

def test_every_frame_of_an_animation_is_whole():
    # The panels show only the first frame of a GIF whose frames are cut to what changed.
    from io import BytesIO
    from PIL import Image
    from custom_components.led_pixel_panel.picture import Picture
    frames = [(bytes([0] * 3 * 1024), 0.1), (bytes([0] * 3 * 1000 + [255] * 3 * 24), 0.1), (bytes([9] * 3 * 1024), 0.25)]
    gif = Image.open(BytesIO(Picture(32, 32, frames).gif()))
    seen = []
    for index in range(3):
        gif.seek(index)
        seen.append((gif.tile[0][1], gif.info["duration"], gif.convert("RGB").getpixel((31, 31))))
    assert [s[0] for s in seen] == [(0, 0, 32, 32)] * 3
    assert [s[1] for s in seen] == [100, 100, 250]
    assert seen[1][2] == (255, 255, 255) and seen[2][2] == (9, 9, 9)
    assert gif.info["loop"] == 0
