"""Config flow for Tornado AC integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .aux_cloud import AuxApiError, AuxAuthError, AuxCredentials, DnaClient
from .const import CONF_REGION, DOMAIN, REGIONS

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.data_entry_flow import FlowResult

_LOGGER = logging.getLogger(__name__)


async def async_validate_credentials(
    hass: HomeAssistant, email: str, password: str, region: str
) -> str | None:
    """Log in once and return a config-flow error key, or None on success."""
    client = DnaClient(region=region, session=async_get_clientsession(hass))
    try:
        await client.login(AuxCredentials.email(email, password))
    except AuxAuthError:
        return "invalid_auth"
    except AuxApiError:
        _LOGGER.exception("Failed to connect to AUX Cloud")
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error validating AUX Cloud credentials")
        return "unknown"
    finally:
        await client.close()
    return None


class TornadoConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tornado AC."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
        config_entry: config_entries.ConfigEntry | None = None,
    ) -> FlowResult:
        """Handle the initial step."""
        errors = {}

        if config_entry:
            self._config_entry = config_entry

        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL])
            self._abort_if_unique_id_configured()
            error = await async_validate_credentials(
                self.hass,
                user_input[CONF_EMAIL],
                user_input[CONF_PASSWORD],
                user_input[CONF_REGION],
            )
            if error is None:
                return self.async_create_entry(
                    title=user_input[CONF_EMAIL], data=user_input
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Required(CONF_REGION, default="eu"): vol.In(REGIONS),
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, _entry_data: Mapping[str, Any]) -> FlowResult:
        """Start re-authentication after the cloud rejected stored credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Ask for the current password and update the entry."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await async_validate_credentials(
                self.hass,
                entry.data[CONF_EMAIL],
                user_input[CONF_PASSWORD],
                entry.data.get(CONF_REGION, "eu"),
            )
            if error is None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> TornadoOptionsFlow:
        """Get the options flow for this handler."""
        return TornadoOptionsFlow(config_entry)


class TornadoOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Tornado AC."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage options."""
        errors = {}

        if user_input is not None:
            # Test the new configuration
            error = await async_validate_credentials(
                self.hass,
                self._config_entry.data[CONF_EMAIL],
                self._config_entry.data[CONF_PASSWORD],
                user_input[CONF_REGION],
            )
            if error is None:
                return self.async_create_entry(title="", data=user_input)
            errors["base"] = error

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_REGION,
                        default=self._config_entry.data.get(CONF_REGION, "eu"),
                    ): vol.In(REGIONS),
                }
            ),
            errors=errors,
        )
