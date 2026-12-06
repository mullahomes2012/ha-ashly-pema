"""Level faders: the amp's software attenuator per output, 0 to -40 dB."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PemaCoordinator
from .entity import PemaEntity
from .protocol import ATTEN_MAX_DB


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PemaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(PemaLevel(coordinator, entry, ch) for ch in range(coordinator.client.channels))


class PemaLevel(PemaEntity, NumberEntity):
    _attr_native_min_value = -ATTEN_MAX_DB
    _attr_native_max_value = 0
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "dB"
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:knob"

    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, channel: int) -> None:
        super().__init__(coordinator, entry)
        self._ch = channel
        self._attr_unique_id = f"{self._mac}_out{channel + 1}_level"

    @property
    def name(self) -> str:
        return f"{self.coordinator.out_label(self._ch)} level"

    def _att(self):
        data = self.coordinator.data
        return data.attenuators.get(self._ch) if data else None

    @property
    def available(self) -> bool:
        return super().available and self._att() is not None

    @property
    def native_value(self) -> float | None:
        att = self._att()
        if att is None:
            return None
        return att.level_db if att.level_db is not None else -ATTEN_MAX_DB

    @property
    def extra_state_attributes(self):
        att = self._att()
        return {"off": att.level_db is None} if att else {}

    async def async_set_native_value(self, value: float) -> None:
        new = None

        async def go():
            nonlocal new
            new = await self.coordinator.client.set_attenuation(self._ch, value)

        await self.coordinator.run(f"Level on channel {self._ch + 1}", go())
        if new is not None:
            self.coordinator.data.attenuators[self._ch] = new
            self.coordinator.async_update_listeners()
