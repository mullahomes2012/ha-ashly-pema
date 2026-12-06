"""Polls a Pema amp for mutes, levels, temperatures and (optionally) its mixer."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, NAME_REFRESH_EVERY
from .protocol import PemaAuthError, PemaClient, PemaError, PemaState

_LOGGER = logging.getLogger(__name__)


class PemaCoordinator(DataUpdateCoordinator[PemaState]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: PemaClient,
        interval: int,
        matrix: bool,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.matrix = matrix
        self._polls = 0
        self._out_names: dict[int, str] = {}
        self._in_names: dict[int, str] = {}

    async def _async_update_data(self) -> PemaState:
        try:
            fetch_names = not self._out_names or self._polls % NAME_REFRESH_EVERY == 0
            state = await self.client.read_state(with_names=fetch_names, with_mixer=self.matrix)
        except PemaError as err:
            raise UpdateFailed(str(err)) from err
        self._polls += 1
        if fetch_names:
            self._out_names = state.output_names or self._out_names
            self._in_names = state.input_names or self._in_names
        state.output_names = self._out_names
        state.input_names = self._in_names
        return state

    async def run(self, what: str, coro) -> None:
        """Send a change to the amp; turn amp errors into HA errors (and ask for a new password)."""
        try:
            await coro
        except PemaAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"{what}: the amp refused the login. Update the password.") from err
        except PemaError as err:
            raise HomeAssistantError(f"{what}: {err}") from err

    def out_label(self, ch: int) -> str:
        name = self._out_names.get(ch)
        return f"Ch {ch + 1} {name}" if name else f"Ch {ch + 1}"

    def in_label(self, ch: int) -> str:
        name = self._in_names.get(ch)
        return f"In {ch + 1} {name}" if name else f"In {ch + 1}"
