"""Constants for the mobileSensor integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "mobilesensor"
MANUFACTURER: Final = "mobileSensor"

DEFAULT_PORT: Final = 8080
ZEROCONF_TYPE: Final = "_mobilesensor._tcp.local."

# Config entry data keys (host/port/password come from homeassistant.const)
CONF_DEVICE_ID: Final = "device_id"
CONF_DEVICE_NAME: Final = "device_name"
CONF_MODEL: Final = "model"
CONF_SW_VERSION: Final = "sw_version"
CONF_WEBHOOK_ID: Final = "webhook_id"

# mDNS TXT keys the phone publishes
TXT_DEVICE_ID: Final = "id"
TXT_DEVICE_NAME: Final = "name"
TXT_VERSION: Final = "ver"

# Dispatcher signal — appended with entry_id to scope per-device
SIGNAL_READING: Final = f"{DOMAIN}_reading"

# Coordinator
DEFAULT_SCAN_INTERVAL_SECONDS: Final = 30

# Schedule sub-device identifier suffix (one HA sub-device per schedule, via_device the phone)
SCHEDULE_DEVICE_PREFIX: Final = "sched"

# Endpoint auto-pointing: schedules whose endpoint is blank, still the app's factory
# default, or already an HA webhook URL get pointed at our webhook. A deliberate custom
# endpoint is left untouched.
APP_DEFAULT_ENDPOINT: Final = "https://httpbin.org/post"
WEBHOOK_PATH_MARKER: Final = "/api/webhook/"
