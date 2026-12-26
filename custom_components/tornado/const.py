# custom_components/tornado/const.py
"""Constants for the Tornado AC integration."""

DOMAIN = "tornado"
CONF_EMAIL = "email"
# Configuration key for password field - not the actual password value
CONF_PASSWORD = "password"  # noqa: S105
CONF_REGION = "region"

# Supported regions
REGIONS = ["eu", "usa"]

# Off and on timers: select option -> minutes. "off" (OFF_TIMER_OPTION_OFF) cancels.
OFF_TIMER_OPTION_OFF = "off"
OFF_TIMER_DURATION_MAP = {
    "15m": 15,
    "30m": 30,
    **{f"{hours}h": hours * 60 for hours in range(1, 13)},
}

BOOST_DURATION_MAP = {
    "15min": 15,
    "20min": 20,
    "30min": 30,
}
