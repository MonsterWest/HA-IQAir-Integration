"""Data update coordinator for the IQAir Cloud integration."""
from __future__ import annotations

import copy
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, CommandFailed, IQAirClient, InvalidAuth, SessionExpired
from .const import (
    CONF_SESSION_COOKIE,
    DOMAIN,
    ISSUE_SESSION_EXPIRED,
    OPTIMISTIC_HOLD_SECONDS,
    SCAN_INTERVAL,
    SESSION_CHECK_INTERVAL,
    SESSION_EXPIRED,
    SESSION_MISSING,
    SESSION_OK,
    SESSION_UNKNOWN,
)

_LOGGER = logging.getLogger(__name__)


class IQAirDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls one device's status and sends its commands."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: IQAirClient,
        device_id: str,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.device_id = device_id
        # "unknown" until the first sign-in check, so that check always clears
        # (or raises) the Repairs issue left from before a reload.
        self.session_state = SESSION_UNKNOWN if client.has_session_cookie else SESSION_MISSING
        self._last_session_check: float | None = None
        # remote key -> (value, monotonic deadline)
        self._overrides: dict[str, tuple[Any, float]] = {}

    @property
    def remote(self) -> dict[str, Any]:
        """Return the device's control state from the latest status."""
        return (self.data or {}).get("remote") or {}

    @property
    def current(self) -> dict[str, Any]:
        """Return the device's latest readings."""
        return (self.data or {}).get("current") or {}

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the device's status record."""
        try:
            data = await self.client.async_get_device(self.device_id)
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except CannotConnect as err:
            raise UpdateFailed(str(err)) from err
        if data is None:
            raise UpdateFailed("The device is no longer on this IQAir account")

        self._apply_overrides(data)

        now = time.monotonic()
        if self.client.has_session_cookie and (
            self._last_session_check is None
            or now - self._last_session_check >= SESSION_CHECK_INTERVAL.total_seconds()
        ):
            self._last_session_check = now
            valid = await self.client.async_check_session(self.device_id)
            if valid is True:
                self._set_session_state(SESSION_OK)
            elif valid is False:
                self._set_session_state(SESSION_EXPIRED)
        return data

    def _apply_overrides(self, data: dict[str, Any]) -> None:
        """Keep values just set from HA until the status feed reports them."""
        remote = data.setdefault("remote", {})
        now = time.monotonic()
        for key, (value, deadline) in list(self._overrides.items()):
            if remote.get(key) == value or now >= deadline:
                del self._overrides[key]
            else:
                remote[key] = value

    def _set_session_state(self, state: str) -> None:
        """Record the sign-in state and raise or clear the Repairs issue."""
        if state == self.session_state:
            return
        self.session_state = state
        issue_id = f"{ISSUE_SESSION_EXPIRED}_{self.config_entry.entry_id}"
        if state == SESSION_EXPIRED:
            _LOGGER.warning(
                "IQAir dashboard sign-in for %s has expired; controls won't work "
                "until a new sign-in cookie is entered",
                self.config_entry.title,
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_SESSION_EXPIRED,
                translation_placeholders={"name": self.config_entry.title},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        if self.data is not None:
            self.async_update_listeners()

    def persist_refreshed_cookie(self, cookie: str) -> None:
        """Save a sign-in cookie the dashboard re-issued."""
        entry = self.config_entry
        if entry.data.get(CONF_SESSION_COOKIE) == cookie:
            return
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_SESSION_COOKIE: cookie}
        )

    async def async_send_command(
        self, command: dict[str, Any], optimistic: dict[str, Any] | None = None
    ) -> Any:
        """Send a dashboard command and show its result right away."""
        if not self.client.has_session_cookie:
            self._set_session_state(SESSION_MISSING)
            raise HomeAssistantError(
                "No IQAir dashboard sign-in cookie is set. Add one under the "
                "integration's Configure screen to control the purifier."
            )
        try:
            value = await self.client.async_send_command(self.device_id, command)
        except SessionExpired as err:
            self._set_session_state(SESSION_EXPIRED)
            raise HomeAssistantError(
                "IQAir dashboard sign-in has expired. Paste a new sign-in cookie "
                "in the integration's Configure screen."
            ) from err
        except CommandFailed as err:
            self._set_session_state(SESSION_OK)
            raise HomeAssistantError(f"IQAir didn't accept the command: {err}") from err
        except CannotConnect as err:
            raise HomeAssistantError(f"Couldn't reach IQAir: {err}") from err

        self._set_session_state(SESSION_OK)
        if optimistic and self.data is not None:
            deadline = time.monotonic() + OPTIMISTIC_HOLD_SECONDS
            new_data = copy.deepcopy(self.data)
            remote = new_data.setdefault("remote", {})
            for key, val in optimistic.items():
                remote[key] = val
                self._overrides[key] = (val, deadline)
            self.async_set_updated_data(new_data)
        return value

    @property
    def session_problem(self) -> bool:
        """Return True when controls can't work because of the sign-in."""
        return self.session_state in (SESSION_EXPIRED, SESSION_MISSING)

    @property
    def session_state_label(self) -> str:
        """Return the sign-in state for display."""
        return self.session_state if self.session_state else SESSION_UNKNOWN
