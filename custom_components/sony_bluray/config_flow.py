"""Config flow: address, then optional PIN pairing."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.helpers.device_registry import format_mac

from . import make_client
from .api import BlurayError, CannotConnect, PairingRequired, normalize_mac
from .const import (
    CONF_DEVICE_ID,
    CONF_NICKNAME,
    CONF_PIN,
    DEFAULT_DEVICE_ID,
    DEFAULT_NICKNAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

CONF_PAIR = "pair"


class SonyBlurayConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_DEVICE_ID: user_input[CONF_DEVICE_ID].strip(),
                CONF_NICKNAME: user_input[CONF_NICKNAME].strip(),
            }
            mac = (user_input.get(CONF_MAC) or "").strip()
            try:
                if mac:
                    mac = normalize_mac(mac)
            except BlurayError:
                errors[CONF_MAC] = "invalid_mac"
            else:
                client = make_client(self.hass, data)
                try:
                    info = await client.async_system_information()
                except BlurayError:
                    info = {}
                    if not mac:
                        errors["base"] = "cannot_connect"
                if not errors:
                    mac = mac or info.get("macAddr", "")
                    if not mac:
                        errors["base"] = "no_mac"
                if not errors:
                    data[CONF_MAC] = format_mac(normalize_mac(mac))
                    if info.get("version"):
                        data["sw_version"] = info["version"]
                    await self.async_set_unique_id(data[CONF_MAC])
                    self._abort_if_unique_id_configured(updates={CONF_HOST: data[CONF_HOST]})
                    self._data = data
                    if not user_input.get(CONF_PAIR):
                        return self._create()
                    try:
                        await make_client(self.hass, data).async_register()
                    except PairingRequired:
                        return await self.async_step_pin()
                    except CannotConnect:
                        errors["base"] = "pair_unreachable"
                    except BlurayError:
                        errors["base"] = "pair_failed"
                    else:
                        return self._create()

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
                vol.Optional(CONF_MAC, default=defaults.get(CONF_MAC, "")): str,
                vol.Required(
                    CONF_DEVICE_ID, default=defaults.get(CONF_DEVICE_ID, DEFAULT_DEVICE_ID)
                ): str,
                vol.Required(
                    CONF_NICKNAME, default=defaults.get(CONF_NICKNAME, DEFAULT_NICKNAME)
                ): str,
                vol.Optional(CONF_PAIR, default=defaults.get(CONF_PAIR, False)): bool,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_pin(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            pin = user_input[CONF_PIN].strip()
            try:
                await make_client(self.hass, self._data).async_register(pin)
            except PairingRequired:
                errors["base"] = "invalid_pin"
            except BlurayError:
                errors["base"] = "pair_failed"
            else:
                return self._create()
        return self.async_show_form(
            step_id="pin",
            data_schema=vol.Schema({vol.Required(CONF_PIN): str}),
            errors=errors,
        )

    def _create(self) -> ConfigFlowResult:
        return self.async_create_entry(title="Blu-ray Player", data=self._data)
