"""Set-up screens: add an amp by IP address."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback

from .const import (
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_USER,
    DOMAIN,
)
from .protocol import PemaClient, PemaError, lookup_mac, mac_to_bytes, format_mac


class PemaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        defaults = user_input or {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            mac = (user_input.get(CONF_MAC) or "").strip()
            if not mac:
                mac = await lookup_mac(host) or ""
            if not mac:
                errors[CONF_MAC] = "mac_needed"
            else:
                try:
                    mac = format_mac(mac_to_bytes(mac))
                except ValueError:
                    errors[CONF_MAC] = "bad_mac"
            if not errors:
                client = PemaClient(
                    host, mac, user_input[CONF_USERNAME], user_input.get(CONF_PASSWORD, "")
                )
                try:
                    await client.get_output_mutes()
                    dev_name, _fw = await client.get_info()
                except PemaError:
                    errors["base"] = "cannot_connect"
                finally:
                    await client.close()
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
                vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
                vol.Optional(CONF_NAME, default=defaults.get(CONF_NAME, "")): str,
                vol.Optional(CONF_MAC, default=defaults.get(CONF_MAC, "")): str,
                vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USER)): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(entry: config_entries.ConfigEntry):
        return PemaOptionsFlow()


class PemaOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        schema = vol.Schema(
            {vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(int, vol.Range(min=2, max=300))}
        )
        return self.async_show_form(step_id="init", data_schema=schema)
