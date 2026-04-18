from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DATA_EVENTS,
    DATA_LAST_ACTION,
    DATA_LAST_ACTION_AT,
    DATA_LAST_ERROR,
    DATA_LAST_SKIP_REASON,
    DATA_LAST_VERIFY_RESULT,
    DATA_NEXT_OFF,
    DATA_NEXT_ON,
    DATA_STATUS,
    DATA_STATUS_OFF,
    DATA_STATUS_ON,
    DOMAIN,
)


@dataclass(frozen=True, kw_only=True)
class Desc(SensorEntityDescription):
    data_key: str
    include_details: bool = False


SENSORS: tuple[Desc, ...] = (
    Desc(key="next_on", name="Следующее ВКЛ", icon="mdi:timer-play", data_key=DATA_NEXT_ON, device_class="timestamp", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="next_off", name="Следующее ВЫКЛ", icon="mdi:timer-stop", data_key=DATA_NEXT_OFF, device_class="timestamp", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="status", name="Статус", icon="mdi:heart-pulse", data_key=DATA_STATUS, entity_category=EntityCategory.DIAGNOSTIC, include_details=True),
    Desc(key="status_on", name="Статус ВКЛ", icon="mdi:play-circle-outline", data_key=DATA_STATUS_ON, entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="status_off", name="Статус ВЫКЛ", icon="mdi:stop-circle-outline", data_key=DATA_STATUS_OFF, entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="last_action", name="Последнее действие", icon="mdi:information", data_key=DATA_LAST_ACTION, entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="last_action_at", name="Время последнего действия", icon="mdi:clock-outline", data_key=DATA_LAST_ACTION_AT, device_class="timestamp", entity_category=EntityCategory.DIAGNOSTIC),
    Desc(key="last_skip_reason", name="Причина пропуска", icon="mdi:alert-circle-outline", data_key=DATA_LAST_SKIP_REASON, entity_category=EntityCategory.DIAGNOSTIC),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    runner = getattr(entry, "runtime_data", None) or hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TOLSensor(hass, entry, runner, desc) for desc in SENSORS])




STATUS_TRANSLATIONS = {
    "init": "Инициализация",
    "starting": "Запуск",
    "stopped": "Остановлено",
    "disabled": "Отключено",
    "all_branches_disabled": "Отключены оба блока",
    "on_disabled": "ВКЛ отключено",
    "off_disabled": "ВЫКЛ отключено",
    "scheduled": "Запланировано",
    "idle": "Ожидание",
    "running": "Выполняется",
    "running_on": "Выполняется ВКЛ",
    "running_off": "Выполняется ВЫКЛ",
    "waiting_both": "Ожидание обоих сенсоров",
    "waiting_sensor": "Ожидание сенсора",
    "waiting_on_sensor": "Ожидание сенсора ВКЛ",
    "waiting_off_sensor": "Ожидание сенсора ВЫКЛ",
    "past_due": "Просрочено",
    "on_past": "Просрочено ВКЛ",
    "off_past": "Просрочено ВЫКЛ",
    "attention": "Требует внимания",
    "verify_failed": "Проверка не пройдена",
    "catch_up_running": "Выполняется догонка",
    "error": "Ошибка",
    "skipped": "Пропущено",
}

SKIP_REASON_TRANSLATIONS = {
    "off": "Блок отключен",
    "no_targets": "Не выбраны устройства",
    "duplicate_on": "ВКЛ уже выполнялось для этого времени",
    "duplicate_off": "ВЫКЛ уже выполнялось для этого времени",
    "on_no_targets": "Не выбраны устройства ВКЛ",
    "off_no_targets": "Не выбраны устройства ВЫКЛ",
    "on_disabled": "Блок ВКЛ отключен",
    "off_disabled": "Блок ВЫКЛ отключен",
    "due_now": "Событие уже должно выполняться",
    "missing_sensor": "Сенсор времени недоступен",
}

ACTION_TRANSLATIONS = {
    "turn_on": "включить",
    "turn_off": "выключить",
    "toggle": "переключить",
}


def _translate_status(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return STATUS_TRANSLATIONS.get(value, value)


def _translate_skip_reason(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return SKIP_REASON_TRANSLATIONS.get(value, value)


def _translate_last_action(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.startswith("ON:"):
        action = value.split(":", 1)[1]
        return f"ВКЛ: {ACTION_TRANSLATIONS.get(action, action)}"
    if value.startswith("OFF:"):
        action = value.split(":", 1)[1]
        return f"ВЫКЛ: {ACTION_TRANSLATIONS.get(action, action)}"
    return value


class TOLSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, runner, desc: Desc) -> None:
        self.hass = hass
        self.entry = entry
        self.runner = runner
        self.entity_description = desc

        self._attr_unique_id = f"{entry.entry_id}_{desc.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "Время света",
            "manufacturer": "bezuglyy",
            "model": "Время света",
        }
        self._unsub = None

    async def async_added_to_hass(self) -> None:
        @callback
        def _on_update(event: Event) -> None:
            if event.data.get("entry_id") == self.entry.entry_id:
                self.async_write_ha_state()

        self._unsub = self.hass.bus.async_listen(f"{DOMAIN}_update", _on_update)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None

    @property
    def native_value(self):
        value = self.runner.data.get(self.entity_description.data_key)
        if self.entity_description.data_key in {DATA_STATUS, DATA_STATUS_ON, DATA_STATUS_OFF}:
            return _translate_status(value)
        if self.entity_description.data_key == DATA_LAST_SKIP_REASON:
            return _translate_skip_reason(value)
        if self.entity_description.data_key == DATA_LAST_ACTION:
            return _translate_last_action(value)
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.entity_description.include_details:
            return None
        events = list(self.runner.data.get(DATA_EVENTS) or [])
        return {
            "entry_id": self.entry.entry_id,
            "last_error": self.runner.data.get(DATA_LAST_ERROR),
            "status_on": _translate_status(self.runner.data.get(DATA_STATUS_ON)),
            "status_off": _translate_status(self.runner.data.get(DATA_STATUS_OFF)),
            "last_verify_result": self.runner.data.get(DATA_LAST_VERIFY_RESULT),
            "events_count": len(events),
            "events": events,
        }
