"""One mute switch per amp output channel (on = muted)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
    async_add_entities(
        PemaMuteSwitch(coordinator, entry, ch) for ch in range(coordinator.client.channels)
    )


class PemaMuteSwitch(PemaEntity, SwitchEntity):
    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, channel: int) -> None:
        super().__init__(coordinator, entry)
        self._ch = channel
        self._attr_unique_id = f"{self._mac}_out{channel + 1}_mute"

    @property
    def name(self) -> str:
        label = (self.coordinator.data.output_names or {}).get(self._ch) if self.coordinator.data else None
        base = f"Ch {self._ch + 1}"
        return f"{base} {label} mute" if label else f"{base} mute"

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.output_mutes.get(self._ch)

    @property
    def available(self) -> bool:
        return super().available and self.is_on is not None

    @property
    def icon(self) -> str:
        return "mdi:volume-off" if self.is_on else "mdi:volume-high"

    async def _set(self, muted: bool) -> None:
        try:
            await self.coordinator.client.set_output_mute(self._ch, muted)
        except PemaError as err:
            raise HomeAssistantError(f"Could not change mute on channel {self._ch + 1}: {err}") from err
        self.coordinator.set_local_mute(self._ch, muted)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
