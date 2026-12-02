"""Config flow for IQAir Cloud."""
from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    CannotConnect,
    IQAirClient,
    InvalidAuth,
    async_signin,
    decode_session_cookie,
    parse_session_cookie,
)
from .const import (
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_LOGIN_TOKEN,
    CONF_PASSWORD,
    CONF_SERIAL_NUMBER,
    CONF_SESSION_COOKIE,
    CONF_USER_ID,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

COOKIE_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT, multiline=True))
PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class IQAirConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for IQAir Cloud."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._auth: dict[str, Any] = {}
        self._devices: list[dict[str, Any]] = []

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> IQAirOptionsFlow:
        """Return the options flow."""
        return IQAirOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how to sign in."""
        return self.async_show_menu(step_id="user", menu_options=["cookie", "credentials"])

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Sign in again when IQAir refuses the saved login."""
        return await self.async_step_user()

    async def _async_load_devices(self) -> str | None:
        """Fetch the account's devices. Returns an error key, or None."""
        client = IQAirClient(
            async_get_clientsession(self.hass),
            self._auth[CONF_USER_ID],
            self._auth[CONF_LOGIN_TOKEN],
        )
        try:
            self._devices = await client.async_get_devices()
        except InvalidAuth:
            return "invalid_auth"
        except CannotConnect:
            return "cannot_connect"
        return None if self._devices else "no_devices"

    async def async_step_cookie(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in with the dashboard sign-in cookie (full control)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            cookie = parse_session_cookie(user_input[CONF_SESSION_COOKIE])
            info = decode_session_cookie(cookie) if cookie else None
            if not cookie:
                errors["base"] = "invalid_cookie"
            elif not info:
                errors["base"] = "cookie_unreadable"
            else:
                self._auth = {
                    CONF_USER_ID: info["user_id"],
                    CONF_LOGIN_TOKEN: info["login_token"],
                    CONF_SESSION_COOKIE: cookie,
                }
                if (error := await self._async_load_devices()) is None:
                    return await self.async_step_select_device()
                errors["base"] = error
        return self.async_show_form(
            step_id="cookie",
            data_schema=vol.Schema({vol.Required(CONF_SESSION_COOKIE): COOKIE_SELECTOR}),
            errors=errors,
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in with email and password (status only unless a cookie is added)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_cookie = user_input.get(CONF_SESSION_COOKIE) or ""
            cookie = parse_session_cookie(raw_cookie)
            if raw_cookie.strip() and not cookie:
                errors["base"] = "invalid_cookie"
            else:
                try:
                    signin = await async_signin(
                        async_get_clientsession(self.hass),
                        user_input[CONF_EMAIL],
                        user_input[CONF_PASSWORD],
                    )
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    self._auth = {
                        CONF_USER_ID: signin["user_id"],
                        CONF_LOGIN_TOKEN: signin["login_token"],
                    }
                    if cookie:
                        self._auth[CONF_SESSION_COOKIE] = cookie
                if not errors:
                    if (error := await self._async_load_devices()) is None:
                        return await self.async_step_select_device()
                    errors["base"] = error
        return self.async_show_form(
            step_id="credentials",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                    vol.Optional(CONF_SESSION_COOKIE, default=""): COOKIE_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_select_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick the device, or update the existing entry when signing in again."""
        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            if not any(d.get("id") == entry.data[CONF_DEVICE_ID] for d in self._devices):
                return self.async_abort(reason="wrong_account")
            new_data = {**entry.data, **self._auth}
            return self.async_update_reload_and_abort(entry, data=new_data)

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            device = next(d for d in self._devices if d.get("id") == device_id)
            await self.async_set_unique_id(device_id)
            self._abort_if_unique_id_configured(updates=self._auth)
            return self.async_create_entry(
                title=device.get("name") or "IQAir purifier",
                data={
                    **self._auth,
                    CONF_DEVICE_ID: device_id,
                    CONF_SERIAL_NUMBER: device.get("serialNumber"),
                },
            )

        options = {d["id"]: d.get("name") or d["id"] for d in self._devices if d.get("id")}
        return self.async_show_form(
            step_id="select_device",
            data_schema=vol.Schema({vol.Required(CONF_DEVICE_ID): vol.In(options)}),
        )


class IQAirOptionsFlow(OptionsFlow):
    """Update the dashboard sign-in cookie."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Paste a new sign-in cookie."""
        errors: dict[str, str] = {}
        entry = self.config_entry
        if user_input is not None:
            raw = user_input.get(CONF_SESSION_COOKIE) or ""
            if raw.strip():
                cookie = parse_session_cookie(raw)
                if not cookie:
                    errors["base"] = "invalid_cookie"
                else:
                    new_data = {**entry.data, CONF_SESSION_COOKIE: cookie}
                    info = decode_session_cookie(cookie)
                    if info and info["user_id"] != entry.data.get(CONF_USER_ID):
                        errors["base"] = "wrong_account"
                    else:
                        if info:
                            # The cookie also carries a fresh login token.
                            new_data[CONF_LOGIN_TOKEN] = info["login_token"]
                        self.hass.config_entries.async_update_entry(entry, data=new_data)
            if not errors:
                # A new timestamp makes the integration reload with the new cookie.
                return self.async_create_entry(data={"saved_at": int(time.time())})

        coordinator = self.hass.data.get(DOMAIN, {}).get(entry.entry_id, {}).get("coordinator")
        state = coordinator.session_state_label if coordinator else "unknown"
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {vol.Optional(CONF_SESSION_COOKIE, default=""): COOKIE_SELECTOR}
            ),
            errors=errors,
            description_placeholders={"state": state},
        )
