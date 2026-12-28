"""Ajout du compte depuis l'interface, et nouvelle saisie du mot de passe s'il est refusé."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import SicaeAuthError, SicaeClient, SicaeError
from .const import DOMAIN

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password"))


class SicaeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _check(self, user: str, password: str) -> str | None:
        try:
            contracts = await SicaeClient(async_create_clientsession(self.hass), user, password).fetch()
        except SicaeAuthError:
            return "invalid_auth"
        except SicaeError:
            return "cannot_connect"
        return None if contracts else "no_contract"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            user = user_input[CONF_USERNAME].strip()
            await self.async_set_unique_id(user.lower())
            self._abort_if_unique_id_configured()
            error = await self._check(user, user_input[CONF_PASSWORD])
            if error is None:
                return self.async_create_entry(
                    title="Sica Électricité", data={CONF_USERNAME: user, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): PASSWORD}),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            error = await self._check(entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            if error is None:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD}),
            description_placeholders={"user": entry.data[CONF_USERNAME]},
            errors=errors,
        )
