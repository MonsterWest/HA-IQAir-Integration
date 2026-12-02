"""The IQAir Cloud integration."""
from __future__ import annotations

import logging

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import IQAirClient
from .const import (
    CONF_DEVICE_ID,
    CONF_LOGIN_TOKEN,
    CONF_SESSION_COOKIE,
    CONF_USER_ID,
    DOMAIN,
    ISSUE_SESSION_EXPIRED,
)
from .coordinator import IQAirDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.FAN,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up IQAir Cloud from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # A session of its own, with no cookie jar: the sign-in cookie is sent
    # explicitly and never shared with other integrations. Home Assistant
    # detaches it when the entry unloads.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())

    coordinator: IQAirDataUpdateCoordinator | None = None

    @callback
    def _on_cookie_refresh(cookie: str) -> None:
        if coordinator is not None:
            coordinator.persist_refreshed_cookie(cookie)

    client = IQAirClient(
        session,
        user_id=entry.data[CONF_USER_ID],
        login_token=entry.data[CONF_LOGIN_TOKEN],
        session_cookie=entry.data.get(CONF_SESSION_COOKIE),
        on_cookie_refresh=_on_cookie_refresh,
    )
    coordinator = IQAirDataUpdateCoordinator(hass, entry, client, entry.data[CONF_DEVICE_ID])
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        # Reload only when options change, not when a refreshed cookie is saved.
        "options": dict(entry.options),
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload after the Configure screen is saved."""
    stored = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    if stored.get("options") != dict(entry.options):
        await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clear this entry's Repairs issue when it is deleted."""
    ir.async_delete_issue(hass, DOMAIN, f"{ISSUE_SESSION_EXPIRED}_{entry.entry_id}")
