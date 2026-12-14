"""Koordinator: liest Messwerte, wertet die Regeln aus und schaltet den Lüfter."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AQ_SENSOR,
    CONF_DOOR,
    CONF_FAN_ENTITY,
    CONF_FAN_TYPE,
    CONF_HUM_SENSOR,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_RH_IN,
    CONF_RH_OUT,
    CONF_STAGES,
    CONF_T_IN,
    CONF_T_OUT,
    DEFAULTS,
    DOMAIN,
    FAN_STAGED,
    parse_time,
)
from .logic import Decision, Inputs, Rules, RunState, evaluate

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
INTERVAL = timedelta(seconds=30)


def _as_list(value) -> list[str]:
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def _float(hass: HomeAssistant, entity_id: str | None) -> float | None:
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


class VentilationCoordinator:
    """Steuert einen Lüfter."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        conf = {**entry.data, **entry.options}
        self.conf = conf
        self.name: str = conf.get(CONF_NAME) or entry.title
        self.fan_entity: str = conf[CONF_FAN_ENTITY]
        self.fan_type: str = conf.get(CONF_FAN_TYPE)
        self.rules = Rules(
            humidity=bool(conf.get(CONF_HUM_SENSOR)),
            dehumidify=all(conf.get(k) for k in (CONF_T_IN, CONF_RH_IN, CONF_T_OUT, CONF_RH_OUT)),
            air_quality=bool(conf.get(CONF_AQ_SENSOR)),
            power=bool(conf.get(CONF_POWER_SENSOR)),
            door=bool(_as_list(conf.get(CONF_DOOR))),
            staged=self.fan_type == FAN_STAGED,
            stages=int(conf.get(CONF_STAGES) or 4),
        )
        self.settings: dict = dict(DEFAULTS)
        self.state = RunState()
        self.decision = Decision(None)
        self.inputs = Inputs()
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._was_unavailable = False
        self._reconnected = False
        self._last_cmd: tuple | None = None
        self._lock = asyncio.Lock()

    # --- Einstellungen ------------------------------------------------------
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        for key, value in (data.get("settings") or {}).items():
            if key in DEFAULTS:
                self.settings[key] = value

    def set_setting(self, key: str, value) -> None:
        self.settings[key] = value
        self._store.async_delay_save(lambda: {"settings": self.settings}, 2)
        self.hass.async_create_task(self.async_evaluate())

    # --- Listener -----------------------------------------------------------
    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)

        def remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return remove

    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()

    @property
    def watched(self) -> list[str]:
        keys = (CONF_HUM_SENSOR, CONF_T_IN, CONF_RH_IN, CONF_T_OUT, CONF_RH_OUT,
                CONF_AQ_SENSOR, CONF_POWER_SENSOR)
        return [self.fan_entity, *[self.conf[k] for k in keys if self.conf.get(k)],
                *_as_list(self.conf.get(CONF_DOOR))]

    async def async_start(self) -> None:
        fan = self.hass.states.get(self.fan_entity)
        self._was_unavailable = fan is None or fan.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        self._unsubs.append(
            async_track_state_change_event(self.hass, self.watched, self._on_state_change)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_interval, INTERVAL)
        )
        await self.async_evaluate()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self._store.async_save({"settings": self.settings})

    @callback
    def _on_state_change(self, event: Event) -> None:
        if event.data.get("entity_id") == self.fan_entity:
            new = event.data.get("new_state")
            unavailable = new is None or new.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            if unavailable:
                self._was_unavailable = True
            elif self._was_unavailable:
                # Lüfter (z. B. Shelly nach Stromausfall) ist wieder erreichbar
                self._was_unavailable = False
                self._reconnected = True
                self._last_cmd = None
        self.hass.async_create_task(self.async_evaluate())

    async def _on_interval(self, _now: datetime) -> None:
        await self.async_evaluate()

    # --- Auswertung -----------------------------------------------------------
    def _inputs(self) -> Inputs:
        c, h = self.conf, self.hass
        fan = h.states.get(self.fan_entity)
        available = fan is not None and fan.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        fan_on = available and fan.state == STATE_ON
        open_doors = [s for e in _as_list(c.get(CONF_DOOR))
                      if (s := h.states.get(e)) is not None and s.state == STATE_ON]
        return Inputs(
            rh=_float(h, c.get(CONF_HUM_SENSOR)),
            t_in=_float(h, c.get(CONF_T_IN)),
            rh_in=_float(h, c.get(CONF_RH_IN)),
            t_out=_float(h, c.get(CONF_T_OUT)),
            rh_out=_float(h, c.get(CONF_RH_OUT)),
            door_open=bool(open_doors),
            door_open_since=min((s.last_changed for s in open_doors), default=None),
            aq=_float(h, c.get(CONF_AQ_SENSOR)),
            power=_float(h, c.get(CONF_POWER_SENSOR)),
            fan_available=available,
            fan_on=fan_on,
            fan_on_since=fan.last_changed if fan_on else None,
            reconnected=self._reconnected,
        )

    async def async_evaluate(self) -> None:
        async with self._lock:
            await self._evaluate()

    async def _evaluate(self) -> None:
        inp = self._inputs()
        now = dt_util.now()
        decision = evaluate(
            self.rules, self.settings, inp, self.state, now,
            parse_time(self.settings["quiet_start"]), parse_time(self.settings["quiet_end"]),
        )
        if inp.fan_available:
            self._reconnected = False
        self.decision = decision
        self.inputs = inp
        await self._apply(decision, inp)
        self._notify()

    async def _apply(self, d: Decision, inp: Inputs) -> None:
        if d.on is None:
            return
        domain = self.fan_entity.split(".")[0]
        if not d.on:
            if inp.fan_on:
                await self._call(domain, "turn_off", {}, ("off",))
            return
        if self.rules.staged and domain == "fan" and d.stage:
            pct = round(d.stage * 100 / max(1, self.rules.stages))
            fan = self.hass.states.get(self.fan_entity)
            current = fan.attributes.get("percentage") if fan else None
            if not inp.fan_on or current != pct:
                await self._call("fan", "turn_on", {"percentage": pct}, ("on", pct))
            return
        if not inp.fan_on:
            await self._call(domain if domain in ("switch", "fan", "light") else "homeassistant",
                             "turn_on", {}, ("on",))

    async def _call(self, domain: str, service: str, data: dict, key: tuple) -> None:
        try:
            await self.hass.services.async_call(
                domain, service, {"entity_id": self.fan_entity, **data}, blocking=True
            )
            self._last_cmd = key
        except Exception as err:  # noqa: BLE001 - Lüfter evtl. gerade nicht erreichbar
            _LOGGER.warning("%s: Schalten von %s fehlgeschlagen: %s", self.name, self.fan_entity, err)
