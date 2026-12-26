"""Names shared by the parts of this integration."""
DOMAIN = "led_pixel_panel"

CONF_WIDTH = "width"
CONF_HEIGHT = "height"

CONF_FOLLOW = "follow"
CONF_FIT = "fit"
CONF_SCALING = "scaling"
CONF_AUTO_CONTRAST = "auto_contrast"
CONF_ROTATION = "rotation"
CONF_IDLE = "idle"
CONF_ANIMATION = "animation"
CONF_TRANSITION = "transition"
CONF_TRANSITION_SECONDS = "transition_seconds"
CONF_ON_WHEN = "on_when"
CONF_LIGHT_SENSOR = "light_sensor"
CONF_DARKEST = "darkest"
CONF_BRIGHTEST = "brightest"
CONF_BRIGHT_LUX = "bright_lux"
CONF_ART = "art"
CONF_ART_MINUTES = "art_minutes"
CONF_ART_WHEN = "art_when"
CONF_ART_BRIGHTNESS = "art_brightness"

MODE_AUTO = "auto"
MODE_FOLLOW = "follow"
MODE_ART = "art"
MODES = [MODE_AUTO, MODE_FOLLOW, MODE_ART]

IDLE_DARK = "dark"
IDLE_PROGRAM = "program"
IDLE_KEEP = "keep"

ANIMATION_UPLOAD = "upload"
ANIMATION_LIVE = "live"
ANIMATION_STILL = "still"

DEFAULTS = {
    CONF_FOLLOW: [],
    CONF_FIT: "crop",
    CONF_SCALING: "sharp",
    CONF_AUTO_CONTRAST: False,
    CONF_ROTATION: "0",
    CONF_IDLE: IDLE_DARK,
    CONF_ANIMATION: ANIMATION_UPLOAD,
    CONF_TRANSITION: "fade",
    CONF_TRANSITION_SECONDS: 0.8,
    CONF_DARKEST: 2,
    CONF_BRIGHTEST: 50,
    CONF_BRIGHT_LUX: 100,
    CONF_ART: [],
    CONF_ART_MINUTES: 10,
}
