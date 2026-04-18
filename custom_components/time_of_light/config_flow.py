from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import (
    CONF_ENABLED,
    CONF_OFF_ACTION,
    CONF_OFF_ENABLED,
    CONF_OFF_OFFSET_MIN,
    CONF_OFF_TARGETS,
    CONF_OFF_TIME_SENSOR,
    CONF_ON_ACTION,
    CONF_ON_ENABLED,
    CONF_ON_OFFSET_MIN,
    CONF_ON_TARGETS,
    CONF_ON_TIME_SENSOR,
    CONF_PAST_DUE_CATCH_UP_MINUTES,
    CONF_MANUAL_RECONCILE_ENABLED,
    LEGACY_CONF_PAST_DUE_CATCH_UP_SECONDS,
    CONF_RESET_OPTIONS,
    CONF_VERIFY_MAX_RETRIES,
    CONF_VERIFY_RETRY_DELAY_SECONDS,
    DEFAULT_ENABLED,
    DEFAULT_OFF_ACTION,
    DEFAULT_OFF_ENABLED,
    DEFAULT_OFF_OFFSET_MIN,
    DEFAULT_ON_ACTION,
    DEFAULT_ON_ENABLED,
    DEFAULT_ON_OFFSET_MIN,
    DEFAULT_PAST_DUE_CATCH_UP_MINUTES,
    DEFAULT_MANUAL_RECONCILE_ENABLED,
    DEFAULT_VERIFY_MAX_RETRIES,
    DEFAULT_VERIFY_RETRY_DELAY_SECONDS,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

ACTION_OPTIONS = [
    {"value": "turn_on", "label": "Включить"},
    {"value": "turn_off", "label": "Выключить"},
    {"value": "toggle", "label": "Переключить"},
]


def _entity_single_sensor_selector():
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor", multiple=False)
    )


def _entity_multi_selector():
    return selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [x for x in value if isinstance(x, str) and x.strip() and x.lower() != "none"]
    if isinstance(value, str):
        value = value.strip()
        return [value] if value and value.lower() != "none" else []
    return []


def _as_int(value, default: int) -> int:
    try:
        if value is None or value == "":
            return int(default)
        return int(value)
    except Exception:
        return int(default)


def _as_str(value, default: str) -> str:
    if not isinstance(value, str):
        return default
    value = value.strip()
    return value if value else default


def _sanitize(data: dict) -> dict:
    data = dict(data or {})
    data[CONF_ENABLED] = bool(data.get(CONF_ENABLED, DEFAULT_ENABLED))

    data[CONF_ON_ENABLED] = bool(data.get(CONF_ON_ENABLED, DEFAULT_ON_ENABLED))
    data[CONF_ON_TIME_SENSOR] = _as_str(data.get(CONF_ON_TIME_SENSOR), "")
    data[CONF_ON_TARGETS] = _as_list(data.get(CONF_ON_TARGETS))
    data[CONF_ON_OFFSET_MIN] = _as_int(data.get(CONF_ON_OFFSET_MIN), DEFAULT_ON_OFFSET_MIN)
    data[CONF_ON_ACTION] = _as_str(data.get(CONF_ON_ACTION, DEFAULT_ON_ACTION), DEFAULT_ON_ACTION)

    data[CONF_OFF_ENABLED] = bool(data.get(CONF_OFF_ENABLED, DEFAULT_OFF_ENABLED))
    data[CONF_OFF_TIME_SENSOR] = _as_str(data.get(CONF_OFF_TIME_SENSOR), "")
    data[CONF_OFF_TARGETS] = _as_list(data.get(CONF_OFF_TARGETS))
    data[CONF_OFF_OFFSET_MIN] = _as_int(data.get(CONF_OFF_OFFSET_MIN), DEFAULT_OFF_OFFSET_MIN)
    data[CONF_OFF_ACTION] = _as_str(data.get(CONF_OFF_ACTION, DEFAULT_OFF_ACTION), DEFAULT_OFF_ACTION)

    data[CONF_VERIFY_MAX_RETRIES] = max(0, min(10, _as_int(data.get(CONF_VERIFY_MAX_RETRIES), DEFAULT_VERIFY_MAX_RETRIES)))
    data[CONF_VERIFY_RETRY_DELAY_SECONDS] = max(1, min(300, _as_int(data.get(CONF_VERIFY_RETRY_DELAY_SECONDS), DEFAULT_VERIFY_RETRY_DELAY_SECONDS)))
    legacy_catch_up_seconds = data.get(LEGACY_CONF_PAST_DUE_CATCH_UP_SECONDS)
    if CONF_PAST_DUE_CATCH_UP_MINUTES in data:
        catch_up_minutes = _as_int(data.get(CONF_PAST_DUE_CATCH_UP_MINUTES), DEFAULT_PAST_DUE_CATCH_UP_MINUTES)
    elif legacy_catch_up_seconds is not None:
        catch_up_minutes = max(0, round(_as_int(legacy_catch_up_seconds, DEFAULT_PAST_DUE_CATCH_UP_MINUTES * 60) / 60))
    else:
        catch_up_minutes = DEFAULT_PAST_DUE_CATCH_UP_MINUTES
    data[CONF_PAST_DUE_CATCH_UP_MINUTES] = max(0, min(1440, catch_up_minutes))
    data[CONF_MANUAL_RECONCILE_ENABLED] = bool(data.get(CONF_MANUAL_RECONCILE_ENABLED, DEFAULT_MANUAL_RECONCILE_ENABLED))
    data.pop(LEGACY_CONF_PAST_DUE_CATCH_UP_SECONDS, None)
    return data


def normalize_entry_payload(data: dict | None) -> dict:
    """Normalize stored config/options for backward compatibility."""
    return _sanitize(data or {})


def _validate(data: dict) -> dict[str, str]:
    errors: dict[str, str] = {}
    enabled = bool(data.get(CONF_ENABLED, DEFAULT_ENABLED))

    on_enabled = bool(data.get(CONF_ON_ENABLED, DEFAULT_ON_ENABLED))
    if enabled and on_enabled and not data.get(CONF_ON_TIME_SENSOR):
        errors["base"] = "need_on_sensor"
    elif enabled and on_enabled and not data.get(CONF_ON_TARGETS):
        errors["base"] = "need_on_targets"

    off_enabled = bool(data.get(CONF_OFF_ENABLED, DEFAULT_OFF_ENABLED))
    if enabled and off_enabled and not data.get(CONF_OFF_TIME_SENSOR):
        errors["base"] = "need_off_sensor"
    elif enabled and off_enabled and not data.get(CONF_OFF_TARGETS):
        errors["base"] = "need_off_targets"

    return errors


def build_schema(data: dict, *, include_reset: bool) -> vol.Schema:
    data = _sanitize(data)
    fields: dict = {}

    fields[vol.Optional(CONF_ENABLED, default=data[CONF_ENABLED])] = selector.BooleanSelector()

    fields[vol.Optional(CONF_ON_ENABLED, default=data[CONF_ON_ENABLED])] = selector.BooleanSelector()
    fields[vol.Optional(CONF_ON_TIME_SENSOR, default=data.get(CONF_ON_TIME_SENSOR, ""))] = _entity_single_sensor_selector()
    fields[vol.Optional(CONF_ON_ACTION, default=data[CONF_ON_ACTION])] = selector.SelectSelector(
        selector.SelectSelectorConfig(options=ACTION_OPTIONS, multiple=False)
    )
    fields[vol.Optional(CONF_ON_TARGETS, default=data[CONF_ON_TARGETS])] = _entity_multi_selector()
    fields[vol.Optional(CONF_ON_OFFSET_MIN, default=data[CONF_ON_OFFSET_MIN])] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=-180, max=180, step=1)
    )

    fields[vol.Optional(CONF_OFF_ENABLED, default=data[CONF_OFF_ENABLED])] = selector.BooleanSelector()
    fields[vol.Optional(CONF_OFF_TIME_SENSOR, default=data.get(CONF_OFF_TIME_SENSOR, ""))] = _entity_single_sensor_selector()
    fields[vol.Optional(CONF_OFF_ACTION, default=data[CONF_OFF_ACTION])] = selector.SelectSelector(
        selector.SelectSelectorConfig(options=ACTION_OPTIONS, multiple=False)
    )
    fields[vol.Optional(CONF_OFF_TARGETS, default=data[CONF_OFF_TARGETS])] = _entity_multi_selector()
    fields[vol.Optional(CONF_OFF_OFFSET_MIN, default=data[CONF_OFF_OFFSET_MIN])] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=-180, max=180, step=1)
    )

    fields[vol.Optional(CONF_MANUAL_RECONCILE_ENABLED, default=data[CONF_MANUAL_RECONCILE_ENABLED])] = selector.BooleanSelector()

    fields[vol.Optional(CONF_VERIFY_MAX_RETRIES, default=data[CONF_VERIFY_MAX_RETRIES])] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=10, step=1, mode=selector.NumberSelectorMode.BOX)
    )
    fields[vol.Optional(CONF_VERIFY_RETRY_DELAY_SECONDS, default=data[CONF_VERIFY_RETRY_DELAY_SECONDS])] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=1, max=300, step=1, mode=selector.NumberSelectorMode.BOX)
    )
    fields[vol.Optional(CONF_PAST_DUE_CATCH_UP_MINUTES, default=data[CONF_PAST_DUE_CATCH_UP_MINUTES])] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=1440, step=1, mode=selector.NumberSelectorMode.BOX)
    )

    if include_reset:
        fields[vol.Optional(CONF_RESET_OPTIONS, default=False)] = selector.BooleanSelector()

    return vol.Schema(fields)


class TimeOfLightConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 5

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                cleaned = normalize_entry_payload(user_input)
                cleaned.pop(CONF_RESET_OPTIONS, None)
                errors = _validate(cleaned)
                if not errors:
                    return self.async_create_entry(title="Время света", data=cleaned)
                user_input = cleaned
            except Exception:
                _LOGGER.exception("Validation failed")
                errors["base"] = "internal_error"

        try:
            schema = build_schema(user_input or {}, include_reset=False)
        except Exception:
            _LOGGER.exception("Failed to build schema")
            schema = build_schema({}, include_reset=False)
            errors["base"] = "internal_error"

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return TimeOfLightOptionsFlow()


class TimeOfLightOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                reset = bool(user_input.pop(CONF_RESET_OPTIONS, False))
                if reset:
                    self.hass.config_entries.async_update_entry(self.config_entry, options={})
                    return self.async_create_entry(title="", data={})

                cleaned = normalize_entry_payload(user_input)
                errors = _validate(cleaned)
                if not errors:
                    return self.async_create_entry(title="", data=cleaned)
                user_input = cleaned
            except Exception:
                _LOGGER.exception("Options validation failed")
                errors["base"] = "internal_error"

        try:
            merged = normalize_entry_payload(self.config_entry.data)
            merged.update(normalize_entry_payload(self.config_entry.options))
            if user_input:
                merged.update(user_input)
            schema = build_schema(merged, include_reset=True)
        except Exception:
            _LOGGER.exception("Failed to build options schema")
            schema = build_schema({}, include_reset=True)
            errors["base"] = "internal_error"

        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
