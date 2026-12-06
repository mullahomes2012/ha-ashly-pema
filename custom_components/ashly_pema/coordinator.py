"""Polls a Pema amp for its output mutes and channel names."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, NAME_REFRESH_EVERY
from .protocol import PemaClient, PemaError, PemaState

_LOGGER = logging.getLogger(__name__)


class PemaCoordinator(DataUpdateCoordinator[PemaState]):
    def __init__(self, hass: HomeAssistant, client: PemaClient, title: str, interval: int) -> None:
        super().__init__(
            hass, _LOGGER, name=f"{DOMAIN} {title}", update_interval=timedelta(seconds=interval)
        )
        self.client = client
        self._polls = 0
        self._names: dict[int, str] = {}

    async def _async_update_data(self) -> PemaState:
        try:
            fetch_names = not self._names or self._polls % NAME_REFRESH_EVERY == 0
            state = await self.client.read_state(with_names=fetch_names)
        except PemaError as err:
            raise UpdateFailed(str(err)) from err
        self._polls += 1
        if fetch_names and state.output_names:
            self._names = state.output_names
        state.output_names = self._names
        return state

    def set_local_mute(self, channel: int, muted: bool) -> None:
        """Show a change straight away, before the next poll confirms it."""
        if self.data is not None:
            self.data.output_mutes[channel] = muted
            self.async_update_listeners()
