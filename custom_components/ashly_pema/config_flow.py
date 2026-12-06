"""Set-up screens: add an amp, change its login or address, and options."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback

from .const import (
    CONF_MAC,
    CONF_MATRIX,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USER,
    DOMAIN,
)
from .protocol import (
    PORT,
    PemaAuthError,
    PemaClient,
    PemaError,
    format_mac,
    lookup_mac,
    mac_to_bytes,
)


async def _check(host: str, mac: str, user: str, password: str, port: int, test_login: bool):
    """Return (device name, error key or None). Optionally proves the login works."""
    client = PemaClient(host, mac, user, password, port=port)
    try:
        mutes = await client.get_output_mutes()
        name, _fw = await client.get_info()
        if test_login and mutes:
            # Re-send channel 1's current mute: a no-op that the amp only accepts with a valid login.
            await client.set_output_mute(0, mutes.get(0, False))
        return name, None
    except PemaAuthError:
        return None, "invalid_auth"
    except PemaError:
        return None, "cannot_connect"
    finally:
        await client.close()


async def _resolve_mac(host: str, typed: str) -> tuple[str | None, str | None]:
    mac = (typed or "").strip() or (await lookup_mac(host) or "")
    if not mac:
        return None, "mac_needed"
    try:
        return format_mac(mac_to_bytes(mac)), None
    except ValueError:
        return None, "bad_mac"


class PemaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        d = user_input or {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            mac, err = await _resolve_mac(host, user_input.get(CONF_MAC, ""))
            if err:
                errors[CONF_MAC] = err
            else:
                dev_name, err = await _check(
                    host, mac, user_input[CONF_USERNAME], user_input.get(CONF_PASSWORD, ""),
                    user_input.get(CONF_PORT, PORT), test_login=True,
                )
                if err:
                    errors["base"] = err
            if not errors:
                await self.async_set_unique_id(mac.lower().replace(":", ""))
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                title = (user_input.get(CONF_NAME) or "").strip() or dev_name or f"Pema {host}"
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_HOST: host,
                        CONF_MAC: mac,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
                vol.Optional(CONF_NAME, default=d.get(CONF_NAME, "")): str,
                vol.Optional(CONF_MAC, default=d.get(CONF_MAC, "")): str,
                vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, DEFAULT_USER)): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        """Change the IP address, MAC or login of an amp that's already set up."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            mac, err = await _resolve_mac(host, user_input.get(CONF_MAC, ""))
            if err:
                errors[CONF_MAC] = err
            else:
                # Blank password = keep the saved one.
                password = user_input.get(CONF_PASSWORD) or entry.data.get(CONF_PASSWORD, "")
                _name, err = await _check(
                    host, mac, user_input[CONF_USERNAME], password,
                    entry.data.get(CONF_PORT, PORT), test_login=True,
                )
                if err:
                    errors["base"] = err
                elif mac.lower().replace(":", "") != entry.unique_id:
                    errors[CONF_MAC] = "different_amp"
                else:
                    return self.async_update_reload_and_abort(
                        entry,
                        data_updates={
                            CONF_HOST: host,
                            CONF_MAC: mac,
                            CONF_USERNAME: user_input[CONF_USERNAME],
                            CONF_PASSWORD: password,
                        },
                    )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                vol.Optional(CONF_MAC, default=entry.data[CONF_MAC]): str,
                vol.Required(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, DEFAULT_USER)): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        """The amp refused the saved login: ask for a new one."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            _name, err = await _check(
                entry.data[CONF_HOST], entry.data[CONF_MAC], user_input[CONF_USERNAME],
                user_input.get(CONF_PASSWORD, ""), entry.data.get(CONF_PORT, PORT), test_login=True,
            )
            if err:
                errors["base"] = err
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, DEFAULT_USER)): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    @staticmethod
    @callback
    def async_get_options_flow(entry: config_entries.ConfigEntry):
        return PemaOptionsFlow()


class PemaOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                ): vol.All(int, vol.Range(min=2, max=300)),
                vol.Required(CONF_MATRIX, default=opts.get(CONF_MATRIX, False)): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
