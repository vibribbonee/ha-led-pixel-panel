import pytest


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Let Home Assistant load this integration."""


@pytest.fixture(autouse=True)
def _fresh_links():
    from custom_components.led_pixel_panel.panel import Link
    Link.careful.clear()
    from custom_components.led_pixel_panel import panel
    panel.BLANK_AFTER = 300
