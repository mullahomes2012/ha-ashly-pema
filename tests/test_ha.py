"""End-to-end: set up the integration in a real HA test instance against the fake amp."""
import asyncio
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ashly_pema import protocol as p
from custom_components.ashly_pema.const import DOMAIN

from .test_protocol import MAC, FakePema


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield


@pytest.fixture
async def amp(hass: HomeAssistant):
    proto = FakePema()
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(lambda: proto, local_addr=("127.0.0.1", 0))
    proto.port = transport.get_extra_info("sockname")[1]
    yield proto
    transport.close()


async def test_switches_and_buttons(hass: HomeAssistant, amp):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Amp 1",
        unique_id="0014aa000001",
        data={"host": "127.0.0.1", "mac": MAC, "username": "admin", "password": "secret", "port": amp.port},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    states = {s.entity_id: s for s in hass.states.async_all()}
    print(sorted(states))
    sw = "switch.amp_1_ch_1_main_hall_front_mute"
    assert states[sw].state == "off"
    assert "switch.amp_1_ch_3_mute" in states

    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    assert amp.mutes[0] is True
    assert hass.states.get(sw).state == "on"

    await hass.services.async_call("button", "press", {"entity_id": "button.amp_1_mute_all"}, blocking=True)
    assert all(amp.mutes.values())
    await hass.services.async_call("button", "press", {"entity_id": "button.amp_1_unmute_all"}, blocking=True)
    assert not any(amp.mutes.values())

    # A change made elsewhere (e.g. in Protea) shows up after a refresh
    amp.mutes[4] = True
    await hass.data[DOMAIN][entry.entry_id].async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("switch.amp_1_ch_5_back_hall_mute").state == "on"

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_config_flow(hass: HomeAssistant, amp):
    real = p.PemaClient

    def make(*a, **kw):
        kw["port"] = amp.port
        return real(*a, **kw)

    with patch("custom_components.ashly_pema.config_flow.PemaClient", side_effect=make):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        assert result["type"] == "form"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "127.0.0.1", "name": "", "mac": "00-14-aa-00-00-01", "username": "admin", "password": "secret"},
        )
    assert result["type"] == "create_entry"
    assert result["title"] == "Ashly 1"
    assert result["data"]["mac"] == MAC


async def test_config_flow_no_answer(hass: HomeAssistant):
    def make(*a, **kw):
        kw.update(port=9, timeout=0.05, retries=0)
        return p.PemaClient(*a, **kw)

    with patch("custom_components.ashly_pema.config_flow.PemaClient", side_effect=make):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"host": "127.0.0.1", "name": "", "mac": MAC, "username": "admin", "password": "x"},
        )
    assert result["errors"] == {"base": "cannot_connect"}
