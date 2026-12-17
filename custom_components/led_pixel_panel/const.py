"""Names shared by the parts of this integration."""
DOMAIN = "led_pixel_panel"

CONF_WIDTH = "width"
CONF_HEIGHT = "height"

CONF_FOLLOW = "follow"
CONF_FIT = "fit"
CONF_ROTATION = "rotation"
CONF_IDLE = "idle"
CONF_ANIMATION = "animation"

IDLE_DARK = "dark"
IDLE_PROGRAM = "program"
IDLE_KEEP = "keep"

ANIMATION_UPLOAD = "upload"
ANIMATION_LIVE = "live"
ANIMATION_STILL = "still"

DEFAULTS = {
    CONF_FOLLOW: [],
    CONF_FIT: "crop",
    CONF_ROTATION: "0",
    CONF_IDLE: IDLE_DARK,
    CONF_ANIMATION: ANIMATION_UPLOAD,
}
