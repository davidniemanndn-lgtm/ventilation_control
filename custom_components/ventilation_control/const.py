"""Konstanten der Lüftersteuerung."""
from __future__ import annotations

from datetime import time

DOMAIN = "ventilation_control"
PLATFORMS = ["binary_sensor", "number", "select", "sensor", "switch", "time"]

# Einrichtung (Config Entry)
CONF_NAME = "name"
CONF_FAN_TYPE = "fan_type"
CONF_FAN_ENTITY = "fan_entity"
CONF_STAGES = "stages"
CONF_HUM_SENSOR = "humidity_sensor"
CONF_T_IN = "temp_in_sensor"
CONF_RH_IN = "humidity_in_sensor"
CONF_T_OUT = "temp_out_sensor"
CONF_RH_OUT = "humidity_out_sensor"
CONF_DOOR = "door_sensor"
CONF_AQ_SENSOR = "air_quality_sensor"
CONF_POWER_SENSOR = "power_sensor"

FAN_SIMPLE = "simple"   # Lüfter ohne eigene Automatik: nur Ein/Aus
FAN_SMART = "smart"     # Lüfter mit eigener Automatik: Strom wird geschaltet
FAN_STAGED = "staged"   # Lüfter mit Stufen (fan.* mit Prozent)
FAN_TYPES = [FAN_SIMPLE, FAN_SMART, FAN_STAGED]

# Einstellungen (vom Benutzer über Entitäten änderbar, gespeichert im Store)
DEFAULTS: dict = {
    "automatik": True,
    # Feuchte im Raum
    "hum_on": 70.0,
    "hum_off": 62.0,
    "hum_after": 5.0,          # Nachlauf in min
    "hum_exception": 80.0,     # Ausnahme in der Ruhezeit
    # Entfeuchten mit Außenluft (absolute Feuchte)
    "dehum_diff_on": 1.0,
    "dehum_diff_off": 0.4,
    "dehum_rh_min": 60.0,
    "dehum_rh_hyst": 3.0,
    "frost_in": 3.0,
    "frost_out": -10.0,
    # Luftgüte (CO2 in ppm oder VOC-Index)
    "aq_on": 1000.0,
    "aq_off": 800.0,
    "aq_very_bad": 1400.0,
    # Laufzeit
    "min_run": 10.0,
    "max_run": 90.0,           # 0 = unbegrenzt
    "pause": 30.0,
    # Fenster / Tür
    "open_off": True,          # bei offenem Fenster/Tür ausschalten
    "open_delay": 1.0,         # min, erst nach dieser Zeit ausschalten
    # Ruhezeit
    "quiet_enabled": False,
    "quiet_start": "21:00:00",
    "quiet_end": "07:00:00",
    "quiet_exception": False,
    "exception_minutes": 30.0,
    "quiet_mode": "off",       # off | stage1 (nur Stufen-Lüfter)
    # Leistungsmessung
    "power_threshold": 3.0,    # W, darüber läuft der Lüfter
    "power_stop": False,       # Ausschalten, wenn der Lüfter selbst stoppt
    "power_stop_minutes": 2.0,
    "power_running": 0.0,      # eingemessen: Leistung bei laufendem Lüfter
    "power_idle": 0.0,         # eingemessen: Lüfter steht, Steuerung hat Strom
    # Stufen
    "stage_mode": "auto",      # auto | fixed
    "fixed_stage": 1.0,
    "hum_stage": 2.0,
    "dehum_stage": 1.0,
}

QUIET_MODES = ["off", "stage1"]
STAGE_MODES = ["auto", "fixed"]


def parse_time(value: str) -> time:
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])
