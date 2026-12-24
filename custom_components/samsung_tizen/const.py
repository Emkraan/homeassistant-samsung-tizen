"""Constants for the Samsung Tizen TV integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "samsung_tizen"

CONF_MAC = "mac"
CONF_TOKEN = "token"
CONF_IP_TOKEN = "ip_control_token"
CONF_IP_PORT = "ip_control_port"
CONF_EXTRA_APPS = "extra_apps"
CONF_BROADCAST = "broadcast"
CONF_INPUT_ENTITY = "input_entity"

INPUT_EXTERNAL = "External input"

DEFAULT_BROADCAST = "255.255.255.255"
REMOTE_NAME = "Home Assistant"

#: State poll while the TV answers.
SCAN_INTERVAL = timedelta(seconds=10)
#: Cheap TCP probe so a power change shows within seconds, not a full poll.
PROBE_INTERVAL = timedelta(seconds=5)
PROBE_TIMEOUT = 2.0
#: How often an app that answered 404 (not installed) is checked again.
NOT_INSTALLED_RECHECK = timedelta(minutes=30)
APP_CONCURRENCY = 6
#: Rejected IP Control reads in a row before asking to pair again (a booting TV can refuse one).
IP_REJECT_LIMIT = 3
ISSUE_IP_CONTROL = "ip_control_rejected"

SERVICE_SEND_KEY = "send_key"
SERVICE_LAUNCH_APP = "launch_app"
SERVICE_CLOSE_APP = "close_app"
SERVICE_SEND_TEXT = "send_text"
SERVICE_SEEK = "seek"
