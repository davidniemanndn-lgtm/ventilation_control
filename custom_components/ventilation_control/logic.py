"""Regel-Logik der Lüftersteuerung, ohne Home-Assistant-Abhängigkeiten (testbar)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

# Gründe (Schlüssel für den Status-Sensor)
R_AUTO_OFF = "automatik_aus"
R_UNAVAILABLE = "nicht_erreichbar"
R_IDLE = "kein_bedarf"
R_HUM = "feuchte"
R_DEHUM = "entfeuchten"
R_AQ = "luftguete"
R_FIXED = "feste_stufe"
R_MIN_RUN = "mindestlaufzeit"
R_MAX_RUN = "hoechstlaufzeit"
R_PAUSE = "pause"
R_QUIET = "ruhezeit"
R_QUIET_EXC = "ausnahme_ruhezeit"
R_QUIET_STAGE1 = "ruhezeit_stufe1"
R_DOOR = "tuer_offen"
R_FROST = "frost"
R_SELF_STOP = "selbst_beendet"
R_RECONNECT = "nach_ausfall_aus"

REASONS = [
    R_AUTO_OFF, R_UNAVAILABLE, R_IDLE, R_HUM, R_DEHUM, R_AQ, R_FIXED, R_MIN_RUN,
    R_MAX_RUN, R_PAUSE, R_QUIET, R_QUIET_EXC, R_QUIET_STAGE1, R_DOOR, R_FROST,
    R_SELF_STOP, R_RECONNECT,
]


@dataclass
class Rules:
    """Welche Regeln für diesen Lüfter eingerichtet sind."""

    humidity: bool = False
    dehumidify: bool = False
    air_quality: bool = False
    power: bool = False
    door: bool = False
    staged: bool = False
    stages: int = 4


@dataclass
class Inputs:
    """Aktuelle Messwerte (None = unbekannt)."""

    rh: float | None = None
    t_in: float | None = None
    rh_in: float | None = None
    t_out: float | None = None
    rh_out: float | None = None
    door_open: bool = False
    door_open_since: datetime | None = None
    aq: float | None = None
    power: float | None = None
    fan_available: bool = True
    fan_on: bool = False
    fan_on_since: datetime | None = None
    reconnected: bool = False   # Lüfter war gerade nicht erreichbar und ist wieder da


@dataclass
class RunState:
    """Laufzeit-Zustand zwischen zwei Auswertungen."""

    hum_active: bool = False
    hum_below_since: datetime | None = None
    dehum_active: bool = False
    aq_active: bool = False
    pause_until: datetime | None = None
    exception_start: datetime | None = None
    exception_used: bool = False
    power_seen: bool = False
    power_low_since: datetime | None = None
    done_lock: bool = False


@dataclass
class Decision:
    on: bool | None            # None = nichts schalten
    stage: int | None = None
    reason: str = R_IDLE
    extra: dict = field(default_factory=dict)


def absolute_humidity(t: float, rh: float) -> float:
    """Absolute Feuchte in g/m³ (Magnus-Formel)."""
    return 6.112 * math.exp((17.62 * t) / (243.12 + t)) * rh / 100 * 216.7 / (t + 273.15)


def in_window(now: time, start: time, end: time) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def _minutes(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 60


def evaluate(rules: Rules, s: dict, inp: Inputs, st: RunState, now: datetime,
             quiet_start: time, quiet_end: time) -> Decision:
    """Entscheidet, ob der Lüfter laufen soll und auf welcher Stufe."""
    if not s["automatik"]:
        return Decision(None, reason=R_AUTO_OFF)
    if not inp.fan_available:
        return Decision(None, reason=R_UNAVAILABLE)

    extra: dict = {}

    # --- Bedarf je Regel (mit Hysterese) ---------------------------------
    if rules.humidity and inp.rh is not None:
        if inp.rh >= s["hum_on"]:
            st.hum_active = True
            st.hum_below_since = None
        elif st.hum_active:
            if inp.rh < s["hum_off"]:
                if st.hum_below_since is None:
                    st.hum_below_since = now
                if _minutes(now, st.hum_below_since) >= s["hum_after"]:
                    st.hum_active = False
                    st.hum_below_since = None
            else:
                st.hum_below_since = None
    elif not rules.humidity:
        st.hum_active = False

    frost = False
    if rules.dehumidify:
        vals = (inp.t_in, inp.rh_in, inp.t_out, inp.rh_out)
        if all(v is not None for v in vals):
            ah_in = absolute_humidity(inp.t_in, inp.rh_in)
            ah_out = absolute_humidity(inp.t_out, inp.rh_out)
            diff = ah_in - ah_out
            extra.update(ah_in=round(ah_in, 2), ah_out=round(ah_out, 2), ah_diff=round(diff, 2))
            frost = inp.t_in < s["frost_in"] or inp.t_out < s["frost_out"]
            if frost:
                st.dehum_active = False
            elif not st.dehum_active:
                if diff >= s["dehum_diff_on"] and inp.rh_in >= s["dehum_rh_min"]:
                    st.dehum_active = True
            elif diff < s["dehum_diff_off"] or inp.rh_in < s["dehum_rh_min"] - s["dehum_rh_hyst"]:
                st.dehum_active = False
        else:
            st.dehum_active = False
    else:
        st.dehum_active = False

    if rules.air_quality and inp.aq is not None:
        if inp.aq >= s["aq_on"]:
            st.aq_active = True
        elif st.aq_active and inp.aq < s["aq_off"]:
            st.aq_active = False
    elif not rules.air_quality:
        st.aq_active = False

    demand = st.hum_active or st.dehum_active or st.aq_active
    if rules.staged and s["stage_mode"] == "fixed":
        reason = R_FIXED
    elif st.hum_active:
        reason = R_HUM
    elif st.aq_active:
        reason = R_AQ
    elif st.dehum_active:
        reason = R_DEHUM
    else:
        reason = R_FROST if frost else R_IDLE

    # Lüfter hat selbst beendet: erst wieder einschalten, wenn der Bedarf einmal weg war
    if st.done_lock:
        if not demand:
            st.done_lock = False
        else:
            demand, reason = False, R_SELF_STOP

    # Pause nach Höchstlaufzeit
    if st.pause_until is not None:
        if now < st.pause_until:
            if demand:
                demand, reason = False, R_PAUSE
        else:
            st.pause_until = None

    # --- Ruhezeit -------------------------------------------------------
    force_off = False
    cap_stage1 = False
    if s["quiet_enabled"] and in_window(now.time(), quiet_start, quiet_end):
        exc_trigger = s["quiet_exception"] and (
            (rules.humidity and inp.rh is not None and inp.rh >= s["hum_exception"])
            or (rules.air_quality and inp.aq is not None and inp.aq >= s["aq_very_bad"])
        )
        allowed = False
        if exc_trigger and not st.exception_used:
            if st.exception_start is None:
                st.exception_start = now
            if _minutes(now, st.exception_start) < s["exception_minutes"]:
                allowed = True
            else:
                st.exception_used = True
                st.exception_start = None
        elif not exc_trigger:
            # Wert ist wieder unter der Ausnahme-Schwelle: nächste Ausnahme ist wieder erlaubt
            st.exception_start = None
            st.exception_used = False
        if allowed:
            demand, reason = True, R_QUIET_EXC
        elif rules.staged and s["quiet_mode"] == "stage1" and demand:
            cap_stage1 = True
            reason = R_QUIET_STAGE1
        else:
            if demand or inp.fan_on:
                reason = R_QUIET
            demand = False
            force_off = True
    else:
        st.exception_start = None
        st.exception_used = False

    if rules.door and inp.door_open and s["open_off"]:
        since = inp.door_open_since or now
        if _minutes(now, since) >= s["open_delay"]:
            demand, reason, force_off = False, R_DOOR, True

    if rules.dehumidify and frost and not (st.hum_active or st.aq_active):
        force_off = True

    # --- Laufzeiten ------------------------------------------------------
    runtime = _minutes(now, inp.fan_on_since) if inp.fan_on and inp.fan_on_since else 0.0
    extra["runtime_min"] = round(runtime, 1)

    if inp.fan_on and s["max_run"] > 0 and runtime >= s["max_run"] and demand:
        st.pause_until = now + timedelta(minutes=s["pause"])
        st.hum_active = st.dehum_active = st.aq_active = False
        return Decision(False, reason=R_MAX_RUN, extra=extra)

    # Lüfter mit eigener Automatik: läuft nicht mehr (Leistung niedrig) → Strom aus
    if rules.power and inp.fan_on and inp.power is not None:
        if inp.power >= s["power_threshold"]:
            st.power_seen = True
            st.power_low_since = None
        elif st.power_seen:
            if st.power_low_since is None:
                st.power_low_since = now
            if (s["power_stop"] and _minutes(now, st.power_low_since) >= s["power_stop_minutes"]
                    and runtime >= s["min_run"]):
                st.power_seen = False
                st.power_low_since = None
                st.done_lock = demand
                return Decision(False, reason=R_SELF_STOP, extra=extra)
    if not inp.fan_on:
        st.power_seen = False
        st.power_low_since = None

    if not demand and inp.fan_on:
        if inp.reconnected:
            return Decision(False, reason=R_RECONNECT, extra=extra)
        if not force_off and runtime < s["min_run"]:
            return Decision(True, stage=_stage(rules, s, st, inp, cap_stage1), reason=R_MIN_RUN, extra=extra)

    if not demand:
        return Decision(False, reason=reason, extra=extra)
    return Decision(True, stage=_stage(rules, s, st, inp, cap_stage1), reason=reason, extra=extra)


def _stage(rules: Rules, s: dict, st: RunState, inp: Inputs, cap_stage1: bool) -> int | None:
    if not rules.staged:
        return None
    top = max(1, rules.stages)
    if cap_stage1:
        return 1
    if s["stage_mode"] == "fixed":
        return min(top, max(1, int(s["fixed_stage"])))
    stage = 1
    if st.hum_active:
        stage = max(stage, int(s["hum_stage"]))
    if st.dehum_active:
        stage = max(stage, int(s["dehum_stage"]))
    if st.aq_active and inp.aq is not None:
        lo, hi = s["aq_on"], max(s["aq_very_bad"], s["aq_on"] + 1)
        frac = min(1.0, max(0.0, (inp.aq - lo) / (hi - lo)))
        stage = max(stage, 1 + round(frac * (top - 1)))
    return min(top, max(1, stage))
