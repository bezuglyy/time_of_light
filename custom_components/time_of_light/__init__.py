from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_time, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .config_flow import normalize_entry_payload
from .const import (
    ACTIONS,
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
    CONF_VERIFY_MAX_RETRIES,
    CONF_VERIFY_RETRY_DELAY_SECONDS,
    DATA_EVENTS,
    DATA_LAST_ACTION,
    DATA_LAST_ACTION_AT,
    DATA_LAST_ERROR,
    DATA_LAST_OFF_FIRED_FOR,
    DATA_LAST_ON_FIRED_FOR,
    DATA_LAST_SKIP_REASON,
    DATA_LAST_VERIFY_RESULT,
    DATA_NEXT_OFF,
    DATA_NEXT_ON,
    DATA_STATUS,
    DATA_STATUS_OFF,
    DATA_STATUS_ON,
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
    EVENTS_LIMIT,
    GRACE_SECONDS,
    PLATFORMS,
)

_LOGGER = logging.getLogger(__name__)


def _cfg(entry: ConfigEntry, key: str, default=None):
    if entry.options and key in entry.options:
        return entry.options.get(key)
    return entry.data.get(key, default)


def _parse_dt_from_sensor(state_str: str) -> datetime | None:
    if not state_str or state_str.lower() in {"unknown", "unavailable", "none", ""}:
        return None
    dt = dt_util.parse_datetime(state_str)
    if dt is None:
        return None
    return dt_util.as_local(dt)


def _fmt_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    try:
        return dt_util.as_local(value).isoformat()
    except Exception:
        return str(value)


def _expected_state_for_action(action: str) -> str | None:
    if action == "turn_on":
        return "on"
    if action == "turn_off":
        return "off"
    return None


class Runner:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.data: dict[str, Any] = {
            DATA_NEXT_ON: None,
            DATA_NEXT_OFF: None,
            DATA_STATUS: "init",
            DATA_STATUS_ON: "init",
            DATA_STATUS_OFF: "init",
            DATA_LAST_ACTION: None,
            DATA_LAST_ACTION_AT: None,
            DATA_LAST_SKIP_REASON: None,
            DATA_EVENTS: [],
            DATA_LAST_ERROR: None,
            DATA_LAST_ON_FIRED_FOR: None,
            DATA_LAST_OFF_FIRED_FOR: None,
            DATA_LAST_VERIFY_RESULT: None,
        }
        self._unsubs: list[Any] = []
        self._timer_on = None
        self._timer_off = None
        self._suppress_manual_until: dict[str, datetime] = {}

    def _emit(self) -> None:
        self.hass.bus.async_fire(f"{DOMAIN}_update", {"entry_id": self.entry.entry_id})

    def _push_event(self, etype: str, **data: Any) -> None:
        try:
            item = {"ts": dt_util.now().isoformat(), "type": etype, **data}
            ev = list(self.data.get(DATA_EVENTS) or [])
            ev.append(item)
            self.data[DATA_EVENTS] = ev[-EVENTS_LIMIT:]
            self.hass.bus.async_fire(f"{DOMAIN}_event", {"entry_id": self.entry.entry_id, **item})
            _LOGGER.info(
                "[%s] %s %s",
                self.entry.entry_id,
                etype,
                {k: v for k, v in data.items() if k != "targets"},
            )
        except Exception:
            _LOGGER.exception("Failed to push event")
        finally:
            self._emit()


    def _manual_reconcile_enabled(self) -> bool:
        return bool(_cfg(self.entry, CONF_MANUAL_RECONCILE_ENABLED, DEFAULT_MANUAL_RECONCILE_ENABLED))

    def _mark_targets_suppressed(self, targets: list[str], seconds: int = 5) -> None:
        until = dt_util.now() + timedelta(seconds=max(1, seconds))
        for entity_id in targets:
            self._suppress_manual_until[entity_id] = until

    def _is_entity_suppressed(self, entity_id: str) -> bool:
        until = self._suppress_manual_until.get(entity_id)
        if until is None:
            return False
        if until <= dt_util.now():
            self._suppress_manual_until.pop(entity_id, None)
            return False
        return True

    def _get_branch_config(self, branch: str) -> tuple[bool, datetime | None, str, list[str]]:
        if branch == "on":
            enabled = self._is_enabled() and self._on_enabled()
            value = self._calc_dt(_cfg(self.entry, CONF_ON_TIME_SENSOR), CONF_ON_OFFSET_MIN, DEFAULT_ON_OFFSET_MIN)
            action = _cfg(self.entry, CONF_ON_ACTION, DEFAULT_ON_ACTION) or DEFAULT_ON_ACTION
            targets = _cfg(self.entry, CONF_ON_TARGETS, []) or []
        else:
            enabled = self._is_enabled() and self._off_enabled()
            value = self._calc_dt(_cfg(self.entry, CONF_OFF_TIME_SENSOR), CONF_OFF_OFFSET_MIN, DEFAULT_OFF_OFFSET_MIN)
            action = _cfg(self.entry, CONF_OFF_ACTION, DEFAULT_OFF_ACTION) or DEFAULT_OFF_ACTION
            targets = _cfg(self.entry, CONF_OFF_TARGETS, []) or []
        return enabled, value, action, targets

    def _desired_branch_for_entity(self, entity_id: str) -> tuple[str, str, list[str], datetime] | None:
        now = dt_util.now()
        candidates: list[tuple[datetime, str, str, list[str]]] = []
        for branch in ("on", "off"):
            enabled, when, action, targets = self._get_branch_config(branch)
            if not enabled or when is None or when > now or entity_id not in targets:
                continue
            if _expected_state_for_action(action) is None:
                continue
            candidates.append((when, branch, action, targets))
        if not candidates:
            return None
        when, branch, action, targets = max(candidates, key=lambda x: x[0])
        return branch, action, targets, when

    async def _handle_manual_target_change(self, entity_id: str, state_value: str | None) -> None:
        if not self._manual_reconcile_enabled():
            return
        if self._is_entity_suppressed(entity_id):
            return
        desired = self._desired_branch_for_entity(entity_id)
        if desired is None:
            return
        branch, action, targets, when = desired
        expected = _expected_state_for_action(action)
        current = (state_value or "").lower()
        if expected is None or current in {"unknown", "unavailable", "none", ""}:
            return
        if current == expected:
            return

        self._push_event(
            "manual_reconcile",
            entity_id=entity_id,
            which=branch,
            action=action,
            expected=expected,
            current=current,
            at=_fmt_dt(when),
        )
        self._mark_targets_suppressed(targets, seconds=10)
        if branch == "on":
            await self._fire_on(catch_up=True)
        else:
            await self._fire_off(catch_up=True)

    def _refresh_status(self) -> None:
        on_state = self.data.get(DATA_STATUS_ON, "init")
        off_state = self.data.get(DATA_STATUS_OFF, "init")
        summary = self._calc_summary_status(on_state, off_state)
        if self.data.get(DATA_STATUS) != summary:
            self.data[DATA_STATUS] = summary
        self._emit()

    def _calc_summary_status(self, on_state: str, off_state: str) -> str:
        if not self._is_enabled():
            return "disabled"
        if on_state == "error" or off_state == "error":
            return "error"
        if on_state in {"verify_failed", "catch_up_running"} or off_state in {"verify_failed", "catch_up_running"}:
            return "attention"
        if on_state.startswith("running") or off_state.startswith("running"):
            return "running"
        if on_state == "waiting_sensor" and off_state == "waiting_sensor":
            return "waiting_both"
        if on_state == "waiting_sensor":
            return "waiting_on_sensor"
        if off_state == "waiting_sensor":
            return "waiting_off_sensor"
        if on_state == "past_due" and off_state == "past_due":
            return "past_due"
        if on_state == "past_due":
            return "on_past"
        if off_state == "past_due":
            return "off_past"
        if on_state == "scheduled" or off_state == "scheduled":
            return "scheduled"
        if on_state == "disabled" and off_state == "disabled":
            return "all_branches_disabled"
        if on_state == "disabled":
            return "on_disabled"
        if off_state == "disabled":
            return "off_disabled"
        return "idle"

    def _set_branch_status(self, branch: str, status: str) -> None:
        key = DATA_STATUS_ON if branch == "on" else DATA_STATUS_OFF
        if self.data.get(key) != status:
            self.data[key] = status
        self._refresh_status()

    def _cancel_timer(self, which: str) -> None:
        if which == "on":
            if self._timer_on:
                self._timer_on()
            self._timer_on = None
        else:
            if self._timer_off:
                self._timer_off()
            self._timer_off = None

    def _is_enabled(self) -> bool:
        return bool(_cfg(self.entry, CONF_ENABLED, DEFAULT_ENABLED))

    def _on_enabled(self) -> bool:
        return bool(_cfg(self.entry, CONF_ON_ENABLED, DEFAULT_ON_ENABLED))

    def _off_enabled(self) -> bool:
        return bool(_cfg(self.entry, CONF_OFF_ENABLED, DEFAULT_OFF_ENABLED))

    def _calc_dt(self, sensor_id: str | None, offset_key: str, default_offset: int) -> datetime | None:
        if not sensor_id:
            return None
        st = self.hass.states.get(sensor_id)
        if not st:
            return None
        value = _parse_dt_from_sensor(st.state)
        if value is None:
            return None
        offset_min = int(_cfg(self.entry, offset_key, default_offset) or 0)
        return value + timedelta(minutes=offset_min)

    async def _do_action(self, action: str, targets: list[str]) -> None:
        if action not in ACTIONS:
            raise ValueError(f"Unsupported action: {action}")
        self._mark_targets_suppressed(targets)
        await self.hass.services.async_call(
            "homeassistant",
            action,
            {"entity_id": targets},
            blocking=True,
        )

    def _targets_match_expected(self, targets: list[str], action: str) -> tuple[bool, list[str], list[str]]:
        expected = _expected_state_for_action(action)
        if expected is None:
            return True, [], []

        mismatched: list[str] = []
        unverifiable: list[str] = []
        for entity_id in targets:
            state = self.hass.states.get(entity_id)
            if state is None:
                mismatched.append(entity_id)
                continue
            current = str(state.state).lower()
            if current in {"unknown", "unavailable", "none", ""}:
                mismatched.append(entity_id)
                continue
            if current not in {"on", "off"}:
                unverifiable.append(entity_id)
                continue
            if current != expected:
                mismatched.append(entity_id)

        if len(unverifiable) == len(targets):
            return True, [], unverifiable
        return len(mismatched) == 0, mismatched, unverifiable

    def _already_fired_for(self, branch: str, scheduled_at: str | None) -> bool:
        if not scheduled_at:
            return False
        key = DATA_LAST_ON_FIRED_FOR if branch == "on" else DATA_LAST_OFF_FIRED_FOR
        return self.data.get(key) == scheduled_at

    def _remember_fired_for(self, branch: str, scheduled_at: str | None) -> None:
        if not scheduled_at:
            return
        key = DATA_LAST_ON_FIRED_FOR if branch == "on" else DATA_LAST_OFF_FIRED_FOR
        self.data[key] = scheduled_at

    def _should_catch_up(self, branch: str, value: datetime, action: str, targets: list[str]) -> bool:
        scheduled_at = _fmt_dt(value)
        if self._already_fired_for(branch, scheduled_at):
            return False
        age_seconds = (dt_util.now() - value).total_seconds()
        catch_up_seconds = int(_cfg(self.entry, CONF_PAST_DUE_CATCH_UP_MINUTES, DEFAULT_PAST_DUE_CATCH_UP_MINUTES) or 0) * 60
        if catch_up_seconds <= 0:
            return False
        if age_seconds > catch_up_seconds:
            return False
        matches, mismatched, _unverifiable = self._targets_match_expected(targets, action)
        if _expected_state_for_action(action) is None:
            return True
        return not matches and len(mismatched) > 0

    async def _execute_with_verification(self, branch: str, action: str, targets: list[str], scheduled_at: str | None) -> int:
        expected = _expected_state_for_action(action)
        if expected is None:
            await self._do_action(action, targets)
            self.data[DATA_LAST_VERIFY_RESULT] = f"{branch}:not_supported:{action}"
            return 1

        retry_count = int(_cfg(self.entry, CONF_VERIFY_MAX_RETRIES, DEFAULT_VERIFY_MAX_RETRIES) or 0)
        retry_delay = int(_cfg(self.entry, CONF_VERIFY_RETRY_DELAY_SECONDS, DEFAULT_VERIFY_RETRY_DELAY_SECONDS) or 1)
        attempts = retry_count + 1
        for attempt in range(1, attempts + 1):
            await self._do_action(action, targets)
            await asyncio.sleep(retry_delay)
            matches, mismatched, unverifiable = self._targets_match_expected(targets, action)
            if matches:
                detail = {
                    "which": branch,
                    "attempt": attempt,
                    "action": action,
                    "at": scheduled_at,
                }
                if unverifiable:
                    detail["unverifiable"] = unverifiable
                self.data[DATA_LAST_VERIFY_RESULT] = f"{branch}:ok:{attempt}"
                self._push_event("verify_ok", **detail)
                return attempt

            if attempt < attempts:
                self._push_event(
                    "verify_retry",
                    which=branch,
                    attempt=attempt,
                    action=action,
                    at=scheduled_at,
                    mismatched=mismatched,
                    unverifiable=unverifiable,
                )

        self.data[DATA_LAST_VERIFY_RESULT] = f"{branch}:failed:{attempts}"
        raise RuntimeError(
            f"State verification failed for {branch} after {attempts} attempts; mismatched: {', '.join(mismatched) or 'unknown'}"
        )

    def schedule_on(self) -> None:
        self._cancel_timer("on")

        if not self._is_enabled():
            self.data[DATA_NEXT_ON] = None
            self._set_branch_status("on", "disabled")
            return

        if not self._on_enabled():
            self.data[DATA_NEXT_ON] = None
            self._set_branch_status("on", "disabled")
            return

        value = self._calc_dt(_cfg(self.entry, CONF_ON_TIME_SENSOR), CONF_ON_OFFSET_MIN, DEFAULT_ON_OFFSET_MIN)
        self.data[DATA_NEXT_ON] = value

        if value is None:
            self._set_branch_status("on", "waiting_sensor")
            self._push_event("on_waiting_sensor")
            return

        self._push_event("on_scheduled", at=_fmt_dt(value))
        now = dt_util.now()
        targets = _cfg(self.entry, CONF_ON_TARGETS, []) or []
        action = _cfg(self.entry, CONF_ON_ACTION, DEFAULT_ON_ACTION) or DEFAULT_ON_ACTION
        if value < now - timedelta(seconds=GRACE_SECONDS):
            if self._should_catch_up("on", value, action, targets):
                self._set_branch_status("on", "catch_up_running")
                self._push_event("on_catch_up", at=_fmt_dt(value))
                self.hass.async_create_task(self._fire_on(catch_up=True))
                return
            self._set_branch_status("on", "past_due")
            self._push_event("on_past", at=_fmt_dt(value))
            return

        if value <= now:
            self._set_branch_status("on", "due_now")
            self.hass.async_create_task(self._fire_on())
            return

        self._set_branch_status("on", "scheduled")

        @callback
        def _run(now_ts: datetime) -> None:
            self.hass.async_create_task(self._fire_on())

        self._timer_on = async_track_point_in_time(self.hass, _run, value)

    def schedule_off(self) -> None:
        self._cancel_timer("off")

        if not self._is_enabled():
            self.data[DATA_NEXT_OFF] = None
            self._set_branch_status("off", "disabled")
            return

        if not self._off_enabled():
            self.data[DATA_NEXT_OFF] = None
            self._set_branch_status("off", "disabled")
            return

        value = self._calc_dt(_cfg(self.entry, CONF_OFF_TIME_SENSOR), CONF_OFF_OFFSET_MIN, DEFAULT_OFF_OFFSET_MIN)
        self.data[DATA_NEXT_OFF] = value

        if value is None:
            self._set_branch_status("off", "waiting_sensor")
            self._push_event("off_waiting_sensor")
            return

        self._push_event("off_scheduled", at=_fmt_dt(value))
        now = dt_util.now()
        targets = _cfg(self.entry, CONF_OFF_TARGETS, []) or []
        action = _cfg(self.entry, CONF_OFF_ACTION, DEFAULT_OFF_ACTION) or DEFAULT_OFF_ACTION
        if value < now - timedelta(seconds=GRACE_SECONDS):
            if self._should_catch_up("off", value, action, targets):
                self._set_branch_status("off", "catch_up_running")
                self._push_event("off_catch_up", at=_fmt_dt(value))
                self.hass.async_create_task(self._fire_off(catch_up=True))
                return
            self._set_branch_status("off", "past_due")
            self._push_event("off_past", at=_fmt_dt(value))
            return

        if value <= now:
            self._set_branch_status("off", "due_now")
            self.hass.async_create_task(self._fire_off())
            return

        self._set_branch_status("off", "scheduled")

        @callback
        def _run(now_ts: datetime) -> None:
            self.hass.async_create_task(self._fire_off())

        self._timer_off = async_track_point_in_time(self.hass, _run, value)

    async def _fire_on(self, catch_up: bool = False) -> None:
        scheduled_at = _fmt_dt(self.data.get(DATA_NEXT_ON))
        try:
            if not self._is_enabled() or not self._on_enabled():
                self.data[DATA_LAST_SKIP_REASON] = "on_disabled"
                self._set_branch_status("on", "disabled")
                self._push_event("skip", reason="on_disabled")
                return

            if scheduled_at and self._already_fired_for("on", scheduled_at):
                self.data[DATA_LAST_SKIP_REASON] = "duplicate_on"
                self._push_event("skip", reason="duplicate_on", at=scheduled_at)
                return

            targets = _cfg(self.entry, CONF_ON_TARGETS, []) or []
            action = _cfg(self.entry, CONF_ON_ACTION, DEFAULT_ON_ACTION) or DEFAULT_ON_ACTION
            if not targets:
                self.data[DATA_LAST_SKIP_REASON] = "on_no_targets"
                self._set_branch_status("on", "idle")
                self._push_event("skip", reason="on_no_targets")
                return

            matches, mismatched, unverifiable = self._targets_match_expected(targets, action)
            if _expected_state_for_action(action) is not None and matches:
                self.data[DATA_LAST_SKIP_REASON] = None
                self.data[DATA_LAST_ERROR] = None
                self.data[DATA_LAST_VERIFY_RESULT] = f"on:already_ok"
                self._remember_fired_for("on", scheduled_at)
                self._set_branch_status("on", "idle")
                self._push_event("already_in_state", which="on", action=action, at=scheduled_at, unverifiable=unverifiable)
                return

            self._set_branch_status("on", "running_on")
            attempts = await self._execute_with_verification("on", action, targets, scheduled_at)
            self.data[DATA_LAST_ACTION] = f"ON:{action}"
            self.data[DATA_LAST_ACTION_AT] = dt_util.now()
            self.data[DATA_LAST_SKIP_REASON] = None
            self.data[DATA_LAST_ERROR] = None
            self._remember_fired_for("on", scheduled_at)
            self._set_branch_status("on", "idle")
            self._push_event(
                "fired",
                which="on",
                action=action,
                targets=targets,
                at=scheduled_at,
                attempts=attempts,
                catch_up=catch_up,
            )
        except Exception as exc:
            self.data[DATA_LAST_ERROR] = str(exc)
            self.data[DATA_LAST_SKIP_REASON] = None
            self._set_branch_status("on", "verify_failed" if "verification failed" in str(exc).lower() else "error")
            _LOGGER.exception("Fire ON failed")
            self._push_event("error", error=str(exc), which="on", catch_up=catch_up)
        finally:
            self.schedule_on()

    async def _fire_off(self, catch_up: bool = False) -> None:
        scheduled_at = _fmt_dt(self.data.get(DATA_NEXT_OFF))
        try:
            if not self._is_enabled() or not self._off_enabled():
                self.data[DATA_LAST_SKIP_REASON] = "off_disabled"
                self._set_branch_status("off", "disabled")
                self._push_event("skip", reason="off_disabled")
                return

            if scheduled_at and self._already_fired_for("off", scheduled_at):
                self.data[DATA_LAST_SKIP_REASON] = "duplicate_off"
                self._push_event("skip", reason="duplicate_off", at=scheduled_at)
                return

            targets = _cfg(self.entry, CONF_OFF_TARGETS, []) or []
            action = _cfg(self.entry, CONF_OFF_ACTION, DEFAULT_OFF_ACTION) or DEFAULT_OFF_ACTION
            if not targets:
                self.data[DATA_LAST_SKIP_REASON] = "off_no_targets"
                self._set_branch_status("off", "idle")
                self._push_event("skip", reason="off_no_targets")
                return

            matches, mismatched, unverifiable = self._targets_match_expected(targets, action)
            if _expected_state_for_action(action) is not None and matches:
                self.data[DATA_LAST_SKIP_REASON] = None
                self.data[DATA_LAST_ERROR] = None
                self.data[DATA_LAST_VERIFY_RESULT] = f"off:already_ok"
                self._remember_fired_for("off", scheduled_at)
                self._set_branch_status("off", "idle")
                self._push_event("already_in_state", which="off", action=action, at=scheduled_at, unverifiable=unverifiable)
                return

            self._set_branch_status("off", "running_off")
            attempts = await self._execute_with_verification("off", action, targets, scheduled_at)
            self.data[DATA_LAST_ACTION] = f"OFF:{action}"
            self.data[DATA_LAST_ACTION_AT] = dt_util.now()
            self.data[DATA_LAST_SKIP_REASON] = None
            self.data[DATA_LAST_ERROR] = None
            self._remember_fired_for("off", scheduled_at)
            self._set_branch_status("off", "idle")
            self._push_event(
                "fired",
                which="off",
                action=action,
                targets=targets,
                at=scheduled_at,
                attempts=attempts,
                catch_up=catch_up,
            )
        except Exception as exc:
            self.data[DATA_LAST_ERROR] = str(exc)
            self.data[DATA_LAST_SKIP_REASON] = None
            self._set_branch_status("off", "verify_failed" if "verification failed" in str(exc).lower() else "error")
            _LOGGER.exception("Fire OFF failed")
            self._push_event("error", error=str(exc), which="off", catch_up=catch_up)
        finally:
            self.schedule_off()

    async def async_start(self) -> None:
        self._set_branch_status("on", "init")
        self._set_branch_status("off", "init")
        self._push_event("started")
        on_sensor = _cfg(self.entry, CONF_ON_TIME_SENSOR)
        off_sensor = _cfg(self.entry, CONF_OFF_TIME_SENSOR)
        ids = [entity_id for entity_id in [on_sensor, off_sensor] if entity_id]
        if ids:
            self._unsubs.append(async_track_state_change_event(self.hass, ids, self._on_sensor_change))

        if self._manual_reconcile_enabled():
            target_ids = sorted(set((_cfg(self.entry, CONF_ON_TARGETS, []) or []) + (_cfg(self.entry, CONF_OFF_TARGETS, []) or [])))
            if target_ids:
                self._unsubs.append(async_track_state_change_event(self.hass, target_ids, self._on_target_change))

        self.schedule_on()
        self.schedule_off()

    @callback
    def _on_sensor_change(self, event: Event) -> None:
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        self._push_event(
            "sensor_changed",
            entity_id=entity_id,
            state=getattr(new_state, "state", None),
        )
        self.schedule_on()
        self.schedule_off()

    @callback
    def _on_target_change(self, event: Event) -> None:
        if not self._manual_reconcile_enabled():
            return
        entity_id = event.data.get("entity_id")
        new_state = event.data.get("new_state")
        if not entity_id or new_state is None:
            return
        self.hass.async_create_task(
            self._handle_manual_target_change(entity_id, getattr(new_state, "state", None))
        )

    async def async_stop(self) -> None:
        self._set_branch_status("on", "stopped")
        self._set_branch_status("off", "stopped")
        self._push_event("stopped")
        for unsub in self._unsubs:
            try:
                unsub()
            except Exception:
                pass
        self._unsubs.clear()
        self._cancel_timer("on")
        self._cancel_timer("off")


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate older config entries and normalize stored settings."""
    try:
        new_data = normalize_entry_payload(entry.data)
        new_options = normalize_entry_payload(entry.options) if entry.options else {}
        changed = (new_data != (entry.data or {})) or (new_options != (entry.options or {})) or entry.version < 5
        if changed:
            hass.config_entries.async_update_entry(entry, data=new_data, options=new_options, version=5)
            _LOGGER.info("Migrated Time of Light entry %s to version 5", entry.entry_id)
        return True
    except Exception:
        _LOGGER.exception("Failed to migrate config entry %s", entry.entry_id)
        return False


async def _update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    runner = Runner(hass, entry)
    entry.runtime_data = runner
    entry.async_on_unload(entry.add_update_listener(_update_listener))
    hass.data[DOMAIN][entry.entry_id] = runner

    await runner.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    runner: Runner | None = getattr(entry, "runtime_data", None) or hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    entry.runtime_data = None
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if runner:
        await runner.async_stop()
    return unload_ok
