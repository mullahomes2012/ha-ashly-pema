"""Shared entity base."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MAC, DOMAIN
from .coordinator import PemaCoordinator


class PemaEntity(CoordinatorEntity[PemaCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        mac = entry.data[CONF_MAC].lower()
        self._mac = mac.replace(":", "")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._mac)},
            connections={(CONNECTION_NETWORK_MAC, mac)},
            manufacturer="Ashly Audio",
            model="Pema",
            name=entry.title,
        )
