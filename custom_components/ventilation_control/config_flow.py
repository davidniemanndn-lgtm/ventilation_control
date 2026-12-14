"""Einrichtung eines Lüfters in zwei Schritten (Lüfter, dann Sensoren)."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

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
    DOMAIN,
    FAN_STAGED,
    FAN_TYPES,
)

SENSOR_KEYS = (CONF_HUM_SENSOR, CONF_T_IN, CONF_RH_IN, CONF_T_OUT, CONF_RH_OUT,
               CONF_DOOR, CONF_AQ_SENSOR, CONF_POWER_SENSOR)


def _ent(domain: str | list[str], device_class: str | list[str] | None = None,
         multiple: bool = False) -> selector.EntitySelector:
    cfg: dict = {"domain": domain}
    if device_class:
        cfg["device_class"] = device_class
    return selector.EntitySelector(selector.EntitySelectorConfig(filter=[cfg], multiple=multiple))


def _fan_schema(d: dict, with_name: bool) -> vol.Schema:
    fields: dict = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=d.get(CONF_NAME, ""))] = str
    fields[vol.Required(CONF_FAN_TYPE, default=d.get(CONF_FAN_TYPE, "simple"))] = selector.SelectSelector(
        selector.SelectSelectorConfig(options=FAN_TYPES, translation_key="fan_type",
                                      mode=selector.SelectSelectorMode.LIST)
    )
    fields[vol.Required(CONF_FAN_ENTITY, default=d.get(CONF_FAN_ENTITY, vol.UNDEFINED))] = _ent(
        ["switch", "fan", "light", "input_boolean"]
    )
    fields[vol.Required(CONF_STAGES, default=int(d.get(CONF_STAGES, 4)))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=2, max=10, step=1, mode=selector.NumberSelectorMode.BOX)
    )
    return vol.Schema(fields)


def _sensor_schema(d: dict) -> vol.Schema:
    def opt(key: str):
        return vol.Optional(key, description={"suggested_value": d.get(key)})

    return vol.Schema({
        opt(CONF_HUM_SENSOR): _ent("sensor", "humidity"),
        opt(CONF_T_IN): _ent("sensor", "temperature"),
        opt(CONF_RH_IN): _ent("sensor", "humidity"),
        opt(CONF_T_OUT): _ent("sensor", "temperature"),
        opt(CONF_RH_OUT): _ent("sensor", "humidity"),
        opt(CONF_DOOR): _ent("binary_sensor", multiple=True),
        opt(CONF_AQ_SENSOR): _ent("sensor"),
        opt(CONF_POWER_SENSOR): _ent("sensor", "power"),
    })


def _power_threshold(running: float, idle: float | None) -> float:
    """Schwelle „Lüfter läuft“: Mitte zwischen Stillstand (Eigenverbrauch der Steuerung)
    und Lauf. Ohne Stillstand-Wert: halbe Laufleistung."""
    if idle is not None and 0 <= idle < running:
        return round(idle + (running - idle) / 2, 2)
    return round(running / 2, 2)


def _check_sensors(data: dict) -> dict:
    errors: dict = {}
    dehum = [data.get(k) for k in (CONF_T_IN, CONF_RH_IN, CONF_T_OUT, CONF_RH_OUT)]
    if any(dehum) and not all(dehum):
        errors["base"] = "dehum_incomplete"
    return errors


class VentilationConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_STAGES] = int(user_input[CONF_STAGES])
            await self.async_set_unique_id(user_input[CONF_FAN_ENTITY])
            self._abort_if_unique_id_configured()
            self._data = user_input
            return await self.async_step_sensors()
        return self.async_show_form(step_id="user", data_schema=_fan_schema({}, True))

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict = {}
        if user_input is not None:
            errors = _check_sensors(user_input)
            if not errors:
                return self.async_create_entry(title=self._data[CONF_NAME],
                                               data={**self._data, **user_input})
        return self.async_show_form(step_id="sensors", data_schema=_sensor_schema(user_input or {}),
                                    errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> OptionsFlow:
        return VentilationOptionsFlow()


class VentilationOptionsFlow(OptionsFlow):
    def __init__(self) -> None:
        self._data: dict = {}

    @property
    def _current(self) -> dict:
        return {**self.config_entry.data, **self.config_entry.options}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._current.get(CONF_POWER_SENSOR):
            return self.async_show_menu(step_id="init", menu_options=["fan", "power"])
        return await self.async_step_fan()

    async def async_step_fan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_STAGES] = int(user_input[CONF_STAGES])
            self._data = user_input
            return await self.async_step_sensors()
        return self.async_show_form(step_id="fan", data_schema=_fan_schema(self._current, False))

    # --- Leistung einmessen (Live-Messwert) ---------------------------------
    def _power_now(self) -> float | None:
        state = self.hass.states.get(self._current.get(CONF_POWER_SENSOR) or "")
        try:
            return round(float(state.state), 2) if state else None
        except ValueError:
            return None

    async def async_step_power(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        coord = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        settings = coord.settings if coord else {}
        now_w = self._power_now()
        running = settings.get("power_running") or None
        idle = settings.get("power_idle") or None
        errors: dict = {}
        if user_input is not None:
            running = user_input.get("running_w")
            idle = user_input.get("idle_w")
            action = user_input.get("action", "refresh")
            if action == "take_running" and now_w is not None:
                running = now_w
            elif action == "take_idle" and now_w is not None:
                idle = now_w
            elif action == "save":
                if not running or running <= 0:
                    errors["running_w"] = "running_required"
                elif idle is not None and idle >= running:
                    errors["idle_w"] = "idle_too_high"
                elif coord:
                    threshold = _power_threshold(running, idle)
                    coord.set_setting("power_running", float(running))
                    coord.set_setting("power_idle", float(idle or 0))
                    coord.set_setting("power_threshold", threshold)
                    return self.async_create_entry(data=dict(self.config_entry.options))
        fan = self.hass.states.get(self._current.get(CONF_FAN_ENTITY) or "")
        schema = vol.Schema({
            vol.Optional("running_w", description={"suggested_value": running}): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=5000, step=0.1, unit_of_measurement="W",
                                              mode=selector.NumberSelectorMode.BOX)),
            vol.Optional("idle_w", description={"suggested_value": idle}): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=5000, step=0.1, unit_of_measurement="W",
                                              mode=selector.NumberSelectorMode.BOX)),
            vol.Required("action", default="refresh"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=["refresh", "take_running", "take_idle", "save"],
                                              translation_key="power_action",
                                              mode=selector.SelectSelectorMode.LIST)),
        })
        return self.async_show_form(
            step_id="power", data_schema=schema, errors=errors,
            description_placeholders={
                "now": "–" if now_w is None else f"{now_w:g}",
                "relay": fan.state if fan else "–",
                "threshold": f"{settings.get('power_threshold', 0):g}",
                "preview": "–" if not running else f"{_power_threshold(running, idle):g}",
            },
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict = {}
        if user_input is not None:
            errors = _check_sensors(user_input)
            if not errors:
                # Nicht ausgefüllte Sensoren werden entfernt
                data = {**self._data, **{k: user_input.get(k) for k in SENSOR_KEYS}}
                return self.async_create_entry(data=data)
        return self.async_show_form(step_id="sensors",
                                    data_schema=_sensor_schema(user_input or self._current),
                                    errors=errors)
