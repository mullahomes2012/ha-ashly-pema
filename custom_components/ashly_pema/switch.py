"""Output mute switches (on = muted) and, optionally, matrix crosspoint switches (on = routed)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PemaCoordinator
from .entity import PemaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PemaCoordinator = hass.data[DOMAIN][entry.entry_id]
    n = coordinator.client.channels
    entities: list[SwitchEntity] = [PemaMuteSwitch(coordinator, entry, ch) for ch in range(n)]
    if coordinator.matrix:
        entities += [
            PemaCrosspointSwitch(coordinator, entry, out, inp) for out in range(n) for inp in range(n)
        ]
    async_add_entities(entities)


class PemaMuteSwitch(PemaEntity, SwitchEntity):
    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, channel: int) -> None:
        super().__init__(coordinator, entry)
        self._ch = channel
        self._attr_unique_id = f"{self._mac}_out{channel + 1}_mute"

    @property
    def name(self) -> str:
        return f"{self.coordinator.out_label(self._ch)} mute"

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.output_mutes.get(self._ch) if self.coordinator.data else None

    @property
    def available(self) -> bool:
        return super().available and self.is_on is not None

    @property
    def icon(self) -> str:
        return "mdi:volume-off" if self.is_on else "mdi:volume-high"

    async def _set(self, muted: bool) -> None:
        await self.coordinator.run(
            f"Mute on channel {self._ch + 1}", self.coordinator.client.set_output_mute(self._ch, muted)
        )
        self.coordinator.data.output_mutes[self._ch] = muted
        self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class PemaCrosspointSwitch(PemaEntity, SwitchEntity):
    """Input -> output route in the output's DSP mixer. On = routed (unmuted, level not off)."""

    _attr_icon = "mdi:transit-connection-variant"

    def __init__(self, coordinator: PemaCoordinator, entry: ConfigEntry, out: int, inp: int) -> None:
        super().__init__(coordinator, entry)
        self._out = out
        self._in = inp
        self._attr_unique_id = f"{self._mac}_mix_in{inp + 1}_out{out + 1}"

    @property
    def name(self) -> str:
        return f"Matrix {self.coordinator.in_label(self._in)} → {self.coordinator.out_label(self._out)}"

    def _xp(self):
        data = self.coordinator.data
        return data.mixer.get(self._out, {}).get(self._in) if data else None

    @property
    def available(self) -> bool:
        return super().available and self._xp() is not None

    @property
    def is_on(self) -> bool | None:
        xp = self._xp()
        return xp.routed if xp else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        xp = self._xp()
        if not xp:
            return {}
        return {"level_db": xp.gain_db, "crosspoint_muted": xp.muted, "enabled_in_dsp": xp.enabled}

    async def async_turn_on(self, **kwargs: Any) -> None:
        client = self.coordinator.client
        what = f"Route input {self._in + 1} to output {self._out + 1}"
        xp = self._xp()
        if xp is None or xp.gain_db is None:
            await self.coordinator.run(what, client.set_crosspoint_gain(self._out, self._in, 0.0))
        await self.coordinator.run(what, client.set_crosspoint_mute(self._out, self._in, False))
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.run(
            f"Unroute input {self._in + 1} from output {self._out + 1}",
            self.coordinator.client.set_crosspoint_mute(self._out, self._in, True),
        )
        await self.coordinator.async_request_refresh()
