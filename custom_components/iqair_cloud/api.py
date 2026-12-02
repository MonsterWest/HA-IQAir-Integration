"""Client for IQAir's status feed and dashboard controls.

Status is read from IQAir's website API with the account's login token.
Controls are sent to the purifier's remote-control address on
dashboard.iqair.com, which accepts only the dashboard's "session" sign-in
cookie. This module has no Home Assistant imports so it can be tested alone.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote

import aiohttp

from .const import (
    DASHBOARD_BASE_URL,
    DASHBOARD_COMMAND_PATH,
    DASHBOARD_DEVICE_PATH,
    DASHBOARD_HEADERS,
    SESSION_COOKIE_NAME,
    WEB_API_PARAMS,
    WEB_API_SIGNIN_URL,
    WEB_API_URL,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class IQAirError(Exception):
    """Base error for this client."""


class CannotConnect(IQAirError):
    """IQAir could not be reached, or answered with an unexpected error."""


class InvalidAuth(IQAirError):
    """The login token or credentials were refused."""


class SessionExpired(IQAirError):
    """The dashboard sign-in cookie is missing, expired or was refused."""


class CommandFailed(IQAirError):
    """The dashboard accepted the request but the command did not succeed."""


def parse_session_cookie(raw: str | None) -> str | None:
    """Return the dashboard "session" cookie value from what the user pasted.

    Accepts the bare value, "session=<value>", or a whole Cookie header
    (optionally starting with "cookie:"). Returns None if nothing usable.
    """
    if not raw:
        return None
    text = raw.strip().strip('"').strip()
    if text.lower().startswith("cookie:"):
        text = text[len("cookie:"):].strip()
    if ";" in text or text.startswith(f"{SESSION_COOKIE_NAME}="):
        for part in text.split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name.strip() == SESSION_COOKIE_NAME and value.strip():
                return value.strip()
        return None
    # A bare value: the dashboard's cookie is "<payload>.<signature>".
    if "." not in text or any(ch.isspace() for ch in text):
        return None
    return text


def decode_session_cookie(value: str) -> dict[str, str] | None:
    """Read the account ID and login token stored inside the session cookie.

    The cookie's first part is base64-encoded JSON written by IQAir. Returns
    None if it can't be read, which leaves the cookie usable for controls.
    """
    try:
        payload = unquote(value).split(".", 1)[0]
        payload += "=" * (-len(payload) % 4)
        try:
            raw = base64.b64decode(payload, validate=False)
        except binascii.Error:
            raw = base64.urlsafe_b64decode(payload)
        data = json.loads(raw)
        customer = data.get("customer") or {}
        user_id = customer.get("id")
        login_token = customer.get("loginToken")
        if isinstance(user_id, str) and isinstance(login_token, str):
            return {"user_id": user_id, "login_token": login_token}
    except (ValueError, binascii.Error, AttributeError, TypeError):
        pass
    return None


async def async_signin(
    session: aiohttp.ClientSession, email: str, password: str
) -> dict[str, str]:
    """Sign in to IQAir's website API. Returns the user ID and login token."""
    try:
        async with session.post(
            WEB_API_SIGNIN_URL,
            json={"email": email, "password": password},
            timeout=REQUEST_TIMEOUT,
        ) as resp:
            if resp.status in (400, 401, 403):
                raise InvalidAuth("IQAir refused the email or password")
            if resp.status >= 400:
                raise CannotConnect(f"Sign-in failed with HTTP {resp.status}")
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise CannotConnect(f"Sign-in request failed: {err}") from err
    if not isinstance(data, dict) or not data.get("id") or not data.get("loginToken"):
        raise CannotConnect("Sign-in answer did not include a login token")
    return {"user_id": data["id"], "login_token": data["loginToken"]}


class IQAirClient:
    """Reads one IQAir account's devices and sends dashboard commands."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        user_id: str,
        login_token: str,
        session_cookie: str | None = None,
        on_cookie_refresh: Callable[[str], None] | None = None,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._user_id = user_id
        self._login_token = login_token
        self._cookie = session_cookie
        self._on_cookie_refresh = on_cookie_refresh

    @property
    def has_session_cookie(self) -> bool:
        """Return whether a dashboard sign-in cookie is set."""
        return bool(self._cookie)

    # --- Status feed -----------------------------------------------------

    async def async_get_devices(self) -> list[dict[str, Any]]:
        """Return every device on the account, as IQAir's status feed lists them."""
        url = WEB_API_URL.format(user_id=self._user_id)
        try:
            async with self._session.get(
                url,
                params=WEB_API_PARAMS,
                headers={"x-login-token": self._login_token},
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise InvalidAuth("IQAir refused the login token")
                if resp.status >= 400:
                    raise CannotConnect(f"Status feed answered HTTP {resp.status}")
                data = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Status feed request failed: {err}") from err
        if not isinstance(data, list):
            raise CannotConnect("Status feed answer was not a device list")
        return data

    async def async_get_device(self, device_id: str) -> dict[str, Any] | None:
        """Return one device's record from the status feed, or None if absent."""
        for device in await self.async_get_devices():
            if device.get("id") == device_id:
                return device
        return None

    # --- Dashboard controls ------------------------------------------------

    def _dashboard_headers(self, device_id: str) -> dict[str, str]:
        if not self._cookie:
            raise SessionExpired("No dashboard sign-in cookie is set")
        return {
            **DASHBOARD_HEADERS,
            "Referer": DASHBOARD_BASE_URL + DASHBOARD_DEVICE_PATH.format(device_id=device_id),
            "Cookie": f"{SESSION_COOKIE_NAME}={self._cookie}",
        }

    def _capture_refreshed_cookie(self, resp: aiohttp.ClientResponse) -> None:
        """Keep a session cookie the dashboard re-issues, so sign-in lasts longer."""
        morsel = resp.cookies.get(SESSION_COOKIE_NAME)
        if morsel is None or not morsel.value or morsel.value == self._cookie:
            return
        if morsel["max-age"] == "0" or morsel["expires"].startswith("Thu, 01 Jan 1970"):
            return
        self._cookie = morsel.value
        _LOGGER.debug("IQAir dashboard issued a refreshed sign-in cookie")
        if self._on_cookie_refresh is not None:
            self._on_cookie_refresh(morsel.value)

    async def async_send_command(
        self, device_id: str, command: dict[str, Any]
    ) -> Any:
        """Send one dashboard command, e.g. {"command": "setFanSpeed", "level": 3}.

        Returns the "value" the dashboard answers with. Raises SessionExpired
        when the sign-in cookie is refused, CommandFailed when IQAir reports
        the command failed, and CannotConnect for anything else.
        """
        url = DASHBOARD_BASE_URL + DASHBOARD_COMMAND_PATH.format(device_id=device_id)
        headers = self._dashboard_headers(device_id)
        try:
            async with self._session.post(
                url,
                json=command,
                headers=headers,
                allow_redirects=False,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                self._capture_refreshed_cookie(resp)
                if resp.status in REDIRECT_STATUSES or resp.status == 401:
                    raise SessionExpired(
                        f"IQAir dashboard sent the command to sign-in (HTTP {resp.status})"
                    )
                if resp.status >= 400:
                    raise CannotConnect(f"IQAir dashboard answered HTTP {resp.status}")
                text = await resp.text()
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Dashboard request failed: {err}") from err

        try:
            body = json.loads(text)
        except ValueError:
            if text.lstrip()[:1] == "<":
                # A web page here is the sign-in page served in place.
                raise SessionExpired("IQAir dashboard answered with a web page") from None
            raise CommandFailed("IQAir dashboard gave an unreadable answer") from None
        _LOGGER.debug("Command %s answered %s", command.get("command"), body)
        if not isinstance(body, dict):
            raise CommandFailed("IQAir dashboard gave an unreadable answer")
        if not body.get("ok"):
            raise CommandFailed(str(body.get("error") or "IQAir reported the command failed"))
        return body.get("value")

    async def async_check_session(self, device_id: str) -> bool | None:
        """Check the sign-in cookie without sending a command.

        Returns True if the dashboard accepts it, False if it sends the request
        to sign-in, and None if the answer doesn't tell (e.g. a temporary error).
        """
        if not self._cookie:
            return False
        url = DASHBOARD_BASE_URL + DASHBOARD_DEVICE_PATH.format(device_id=device_id)
        try:
            async with self._session.get(
                url,
                headers=self._dashboard_headers(device_id),
                allow_redirects=False,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                self._capture_refreshed_cookie(resp)
                if resp.status in REDIRECT_STATUSES or resp.status == 401:
                    return False
                if resp.status == 200:
                    return True
                _LOGGER.debug("Sign-in check got HTTP %s; leaving status as is", resp.status)
                return None
        except aiohttp.ClientError as err:
            _LOGGER.debug("Sign-in check failed: %s", err)
            return None
