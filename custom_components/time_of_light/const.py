from __future__ import annotations

DOMAIN = "time_of_light"
PLATFORMS: list[str] = ["sensor"]

CONF_ENABLED = "enabled"

# ON block (by time)
CONF_ON_ENABLED = "on_enabled"
CONF_ON_TIME_SENSOR = "on_time_sensor"
CONF_ON_TARGETS = "on_targets"
CONF_ON_OFFSET_MIN = "on_offset_min"
CONF_ON_ACTION = "on_action"

# OFF block (by time)
CONF_OFF_ENABLED = "off_enabled"
CONF_OFF_TIME_SENSOR = "off_time_sensor"
CONF_OFF_TARGETS = "off_targets"
CONF_OFF_OFFSET_MIN = "off_offset_min"
CONF_OFF_ACTION = "off_action"

# verification / recovery
CONF_VERIFY_MAX_RETRIES = "verify_max_retries"
CONF_VERIFY_RETRY_DELAY_SECONDS = "verify_retry_delay_seconds"
CONF_PAST_DUE_CATCH_UP_MINUTES = "past_due_catch_up_minutes"
LEGACY_CONF_PAST_DUE_CATCH_UP_SECONDS = "past_due_catch_up_seconds"
CONF_MANUAL_RECONCILE_ENABLED = "manual_reconcile_enabled"

ACTIONS = ["turn_on", "turn_off", "toggle"]

CONF_RESET_OPTIONS = "reset_options"

DATA_NEXT_ON = "next_on"
DATA_NEXT_OFF = "next_off"
DATA_STATUS = "status"
DATA_STATUS_ON = "status_on"
DATA_STATUS_OFF = "status_off"
DATA_LAST_ACTION = "last_action"
DATA_LAST_ACTION_AT = "last_action_at"
DATA_LAST_SKIP_REASON = "last_skip_reason"
DATA_EVENTS = "events"
DATA_LAST_ERROR = "last_error"
DATA_LAST_ON_FIRED_FOR = "last_on_fired_for"
DATA_LAST_OFF_FIRED_FOR = "last_off_fired_for"
DATA_LAST_VERIFY_RESULT = "last_verify_result"

DEFAULT_ENABLED = True

DEFAULT_ON_ENABLED = True
DEFAULT_ON_OFFSET_MIN = 0
DEFAULT_ON_ACTION = "turn_on"

DEFAULT_OFF_ENABLED = True
DEFAULT_OFF_OFFSET_MIN = 0
DEFAULT_OFF_ACTION = "turn_off"

DEFAULT_VERIFY_RETRY_DELAY_SECONDS = 15
DEFAULT_VERIFY_MAX_RETRIES = 3
DEFAULT_PAST_DUE_CATCH_UP_MINUTES = 360
DEFAULT_MANUAL_RECONCILE_ENABLED = False

GRACE_SECONDS = 120
EVENTS_LIMIT = 50
