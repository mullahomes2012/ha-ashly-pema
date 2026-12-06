"""Mute all / unmute all buttons."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PemaCoordinator
from .entity import PemaEntity
from .protocol import PemaError


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PemaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([PemaAllButton(coordinator, entry, True), PemaAllButton(coordinator, entry, False)])


class PemaAllButton(PemaEntity, ButtonEntity):
    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, mute: bool) -> None:
        super().__init__(coordinator, entry)
        self._mute = mute
        self._attr_name = "Mute all" if mute else "Unmute all"
        self._attr_icon = "mdi:volume-off" if mute else "mdi:volume-high"
        self._attr_unique_id = f"{self._mac}_{'mute' if mute else 'unmute'}_all"

    async def async_press(self) -> None:
        try:
            await self.coordinator.client.set_all_output_mutes(self._mute)
        except PemaError as err:
            raise HomeAssistantError(f"Could not change mutes: {err}") from err
        for ch in range(self.coordinator.client.channels):
            self.coordinator.set_local_mute(ch, self._mute)
        await self.coordinator.async_request_refresh()
