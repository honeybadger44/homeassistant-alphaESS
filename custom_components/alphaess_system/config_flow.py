"""Separate official-API setup; no import from the old integration."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ApiClient, ApiError
from .model import DOMAIN


def secret_field():
    return selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            self.credentials = {k: user_input[k].strip() for k in ("app_id", "app_secret")}
            client = ApiClient(async_get_clientsession(self.hass), **self.credentials)
            client.gate.blocked = False
            client.gate.denied_serials.clear()
            try:
                units = (await client.call("getEssList", {}))["data"]
                self.units = (
                    {u["sysSn"]: u for u in units if isinstance(u, dict) and isinstance(u.get("sysSn"), str)}
                    if isinstance(units, list)
                    else {}
                )
                if len(self.units) < 2:
                    errors["base"] = "need_systems"
                else:
                    return await self.async_step_system()
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("app_id"): str,
                    vol.Required("app_secret"): secret_field(),
                }
            ),
        )

    async def async_step_system(self, user_input=None):
        errors = {}
        if user_input:
            if user_input["master"] == user_input["follower"]:
                errors["base"] = "invalid_roles"
            elif any(user_input[k] not in self.units for k in ("master", "follower")):
                errors["base"] = "invalid_roles"
            else:
                await self.async_set_unique_id(self.credentials["app_id"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="AlphaESS System", data={**self.credentials, **user_input})
        choices = {serial: f"{u.get('minv', 'Inverter')} — {serial}" for serial, u in self.units.items()}
        return self.async_show_form(
            step_id="system",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("master"): vol.In(choices),
                    vol.Required("follower"): vol.In(choices),
                    vol.Required("master_capacity", default=19.2): vol.All(
                        vol.Coerce(float), vol.Range(min=0.1, max=1000)
                    ),
                    vol.Required("follower_capacity", default=19.2): vol.All(
                        vol.Coerce(float), vol.Range(min=0.1, max=1000)
                    ),
                    vol.Required("site_scope", default="master"): vol.In(
                        {
                            "master": "Shared site readings: use master",
                            "sum": "Independent site readings: sum both units",
                        }
                    ),
                }
            ),
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input:
            secret = user_input["app_secret"].strip()
            client = ApiClient(async_get_clientsession(self.hass), entry.data["app_id"], secret)
            client.gate.blocked = False
            client.gate.denied_serials.clear()
            try:
                units = (await client.call("getEssList", {}))["data"]
                serials = {u.get("sysSn") for u in units if isinstance(u, dict)} if isinstance(units, list) else set()
                if not {entry.data["master"], entry.data["follower"]} <= serials:
                    errors["base"] = "need_systems"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates={"app_secret": secret})
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="reauth_confirm",
            errors=errors,
            data_schema=vol.Schema({vol.Required("app_secret"): secret_field()}),
        )
