"""Polls a Pema amp for mutes, levels, temperatures and (optionally) its mixer."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, NAME_REFRESH_EVERY
from .protocol import CH_INPUT, PemaAuthError, PemaClient, PemaError, PemaState

MIXER_RETRY_SECONDS = 300  # after the amp fails to report a mixer, wait this long before asking again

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
        self._mixer_retry_at = 0.0
        self._mixer_missing_logged = False

    async def _async_update_data(self) -> PemaState:
        # Core readings: if these fail the amp really is unreachable.
        try:
            fetch_names = not self._out_names or self._polls % NAME_REFRESH_EVERY == 0
            state = await self.client.read_state(with_names=fetch_names, with_mixer=False)
        except PemaError as err:
            raise UpdateFailed(str(err)) from err
        self._polls += 1
        if fetch_names:
            self._out_names = state.output_names or self._out_names
        state.output_names = self._out_names
        if self.matrix:
            await self._read_matrix(state, fetch_names)
        state.input_names = self._in_names
        return state

    async def _read_matrix(self, state: PemaState, fetch_names: bool) -> None:
        """Optional: never lets a missing mixer take the mutes, levels or temps down with it."""
        now = self.hass.loop.time()
        if now < self._mixer_retry_at:
            return
        try:
            if fetch_names or not self._in_names:
                self._in_names = await self.client.get_names(CH_INPUT) or self._in_names
            state.mixer = await self.client.get_mixer(retries=0)
        except PemaError as err:
            state.mixer = {}
            _LOGGER.debug("Mixer read failed: %s", err)
        if state.mixer:
            if self._mixer_missing_logged:
                _LOGGER.info("%s: DSP mixer found again, matrix switches are back", self.config_entry.title)
            self._mixer_missing_logged = False
            self._mixer_retry_at = 0.0
        else:
            if not self._mixer_missing_logged:
                _LOGGER.warning(
                    "%s: the amp isn't reporting a DSP mixer (is DSP turned on in Protea?). "
                    "Matrix switches are unavailable; checking again every %s minutes",
                    self.config_entry.title,
                    MIXER_RETRY_SECONDS // 60,
                )
            self._mixer_missing_logged = True
            self._mixer_retry_at = now + MIXER_RETRY_SECONDS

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
