"""Ashly Pema amplifier control for Home Assistant."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_CHANNELS,
    CONF_MAC,
    CONF_MATRIX,
    CONF_SCAN_INTERVAL,
    DEFAULT_CHANNELS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import PemaCoordinator
from .protocol import PORT, PemaClient, PemaError


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = entry.data
    client = PemaClient(
        host=data[CONF_HOST],
        mac=data[CONF_MAC],
        user=data.get(CONF_USERNAME, "admin"),
        password=data.get(CONF_PASSWORD, ""),
        channels=data.get(CONF_CHANNELS, DEFAULT_CHANNELS),
        port=data.get(CONF_PORT, PORT),
    )
    coordinator = PemaCoordinator(
        hass,
        entry,
        client,
        entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        entry.options.get(CONF_MATRIX, False),
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:
        await client.close()
        if isinstance(err, PemaError):
            raise ConfigEntryNotReady(str(err)) from err
        raise
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        coordinator: PemaCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await coordinator.client.close()
    return ok
