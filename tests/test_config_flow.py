"""Adding a panel: found by Bluetooth, asked for its size, and refused when out of reach."""
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.led_pixel_panel import config_flow
from custom_components.led_pixel_panel.const import DOMAIN

from test_integration import ADDRESS, device  # noqa: F401 (fixture)

FOUND = SimpleNamespace(address=ADDRESS, name="LED_BLE_1A2B3C")


@pytest.fixture(autouse=True)
def _bluetooth(hass):
    """Bluetooth itself is not needed: the flow only asks it what is nearby."""
    hass.config.components.add("bluetooth_adapters")


def _nearby(*infos):
    return patch.object(config_flow.bluetooth, "async_discovered_service_info", return_value=list(infos))


async def test_add_a_panel_that_is_nearby(hass, device):  # noqa: F811
    with _nearby(FOUND, SimpleNamespace(address="11:22:33:44:55:66", name="Some speaker")):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "user"
    assert list(result["data_schema"].schema["address"].container) == [ADDRESS], "only panels are offered"

    with patch("custom_components.led_pixel_panel.async_setup_entry", return_value=True):
        hass.states.async_set("media_player.kitchen", "playing", {"entity_picture": "/cover.jpg"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"address": ADDRESS})
        assert result["step_id"] == "show"
        [follow] = [key for key in result["data_schema"].schema if key == "follow"]
        assert follow.description == {"suggested_value": ["media_player.kitchen"]}, "something that is playing is suggested"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"follow": ["media_player.kitchen"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["follow"] == ["media_player.kitchen"] and result["options"]["art"] == [], "the rest starts at its default"
    assert result["title"] == "LED panel 32x32", "its size comes from the panel itself"
    assert result["data"] == {"address": ADDRESS, "width": 32, "height": 32}
    assert device.links == 1 and device.lost is None, "and the connection is let go"


async def test_a_panel_out_of_reach_is_not_added(hass, device):  # noqa: F811
    device.reachable = False
    with _nearby(FOUND):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"address": ADDRESS})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_nothing_nearby(hass):
    with _nearby():
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"
