"""Constants for the IQAir Cloud integration."""
from datetime import timedelta
from typing import Final

DOMAIN: Final = "iqair_cloud"
SCAN_INTERVAL: Final = timedelta(seconds=30)

# How often the dashboard sign-in is checked without sending a command.
SESSION_CHECK_INTERVAL: Final = timedelta(hours=6)

# How long a value set from Home Assistant is kept while IQAir's status
# feed catches up, so the entity doesn't flip back to the old value.
OPTIMISTIC_HOLD_SECONDS: Final = 90

# --- Configuration keys ---
CONF_EMAIL: Final = "email"
CONF_PASSWORD: Final = "password"
CONF_LOGIN_TOKEN: Final = "login_token"
CONF_USER_ID: Final = "user_id"
CONF_DEVICE_ID: Final = "device_id"
CONF_SERIAL_NUMBER: Final = "serial_number"
CONF_SESSION_COOKIE: Final = "session_cookie"

# --- IQAir web endpoints ---
# Status feed (read-only), authenticated with the account's login token.
WEB_API_SIGNIN_URL: Final = "https://website-api.airvisual.com/v2/auth/signin/by/email"
WEB_API_URL: Final = "https://website-api.airvisual.com/v2/users/{user_id}/devices"
WEB_API_PARAMS: Final = {
    "page": "1",
    "perPage": "15",
    "units.system": "imperial",
    "AQI": "US",
    "language": "en",
}

# Controls, sent the way dashboard.iqair.com sends them, authenticated with
# the dashboard's "session" sign-in cookie.
DASHBOARD_BASE_URL: Final = "https://dashboard.iqair.com"
DASHBOARD_DEVICE_PATH: Final = "/personal/devices/{device_id}"
DASHBOARD_COMMAND_PATH: Final = DASHBOARD_DEVICE_PATH + "/remote-control/command"
DASHBOARD_HEADERS: Final = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": DASHBOARD_BASE_URL,
}
SESSION_COOKIE_NAME: Final = "session"

# --- Value mappings (status feed id <-> dashboard command value) ---
POWER_ON: Final = 2
POWER_STANDBY: Final = 3

AUTO_MODE_PROFILES: Final = {1: "Quiet", 2: "Balanced", 3: "Max"}
AUTO_MODE_PROFILE_COMMAND: Final = {1: "quiet", 2: "balanced", 3: "max"}

LIGHT_LEVELS: Final = {1: "Low", 2: "Medium", 3: "High"}
LIGHT_LEVEL_COMMAND: Final = {1: "low", 2: "medium", 3: "high"}

FAN_PRESET_AUTO: Final = "Auto"
FAN_PRESET_MANUAL: Final = "Manual"

# --- Session states ---
SESSION_OK: Final = "ok"
SESSION_EXPIRED: Final = "expired"
SESSION_MISSING: Final = "missing"
SESSION_UNKNOWN: Final = "unknown"

ISSUE_SESSION_EXPIRED: Final = "session_expired"
