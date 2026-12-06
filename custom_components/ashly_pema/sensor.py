"""Channel temperature sensors."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PemaCoordinator
from .entity import PemaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PemaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(PemaTemp(coordinator, entry, ch) for ch in range(coordinator.client.channels))


class PemaTemp(PemaEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, channel: int) -> None:
        super().__init__(coordinator, entry)
        self._ch = channel
        self._attr_unique_id = f"{self._mac}_out{channel + 1}_temp"

    @property
    def name(self) -> str:
        return f"{self.coordinator.out_label(self._ch)} temperature"

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        return data.temps.get(self._ch) if data else None

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None
