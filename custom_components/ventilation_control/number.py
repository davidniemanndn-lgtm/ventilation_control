"""Regler für Schwellen und Zeiten."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfPower, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity
from .logic import Rules


@dataclass(frozen=True)
class NumberDef:
    key: str
    min: float
    max: float
    step: float
    unit: str | None
    enabled: Callable[[Rules], bool]
    icon: str | None = None


ALWAYS = lambda r: True  # noqa: E731

NUMBERS: list[NumberDef] = [
    NumberDef("hum_on", 40, 95, 1, PERCENTAGE, lambda r: r.humidity, "mdi:water-percent-alert"),
    NumberDef("hum_off", 30, 90, 1, PERCENTAGE, lambda r: r.humidity, "mdi:water-percent"),
    NumberDef("hum_after", 0, 60, 1, UnitOfTime.MINUTES, lambda r: r.humidity, "mdi:timer-sand"),
    NumberDef("hum_exception", 50, 100, 1, PERCENTAGE, lambda r: r.humidity, "mdi:water-alert"),
    NumberDef("dehum_diff_on", 0.2, 5, 0.1, "g/m³", lambda r: r.dehumidify, "mdi:water-minus"),
    NumberDef("dehum_diff_off", 0, 4, 0.1, "g/m³", lambda r: r.dehumidify, "mdi:water-minus-outline"),
    NumberDef("dehum_rh_min", 30, 90, 1, PERCENTAGE, lambda r: r.dehumidify, "mdi:water-percent"),
    NumberDef("dehum_rh_hyst", 0, 10, 1, PERCENTAGE, lambda r: r.dehumidify, "mdi:arrow-expand-vertical"),
    NumberDef("frost_in", -10, 15, 0.5, UnitOfTemperature.CELSIUS, lambda r: r.dehumidify, "mdi:snowflake-thermometer"),
    NumberDef("frost_out", -30, 10, 1, UnitOfTemperature.CELSIUS, lambda r: r.dehumidify, "mdi:snowflake-thermometer"),
    NumberDef("aq_on", 0, 5000, 10, None, lambda r: r.air_quality, "mdi:air-filter"),
    NumberDef("aq_off", 0, 5000, 10, None, lambda r: r.air_quality, "mdi:air-filter"),
    NumberDef("aq_very_bad", 0, 5000, 10, None, lambda r: r.air_quality, "mdi:alert-octagon-outline"),
    NumberDef("open_delay", 0, 30, 0.5, UnitOfTime.MINUTES, lambda r: r.door, "mdi:window-open"),
    NumberDef("min_run", 0, 120, 1, UnitOfTime.MINUTES, ALWAYS, "mdi:timer-outline"),
    NumberDef("max_run", 0, 720, 5, UnitOfTime.MINUTES, ALWAYS, "mdi:timer-alert-outline"),
    NumberDef("pause", 0, 240, 5, UnitOfTime.MINUTES, ALWAYS, "mdi:timer-pause-outline"),
    NumberDef("exception_minutes", 5, 240, 5, UnitOfTime.MINUTES,
              lambda r: r.humidity or r.air_quality, "mdi:timer-play-outline"),
    NumberDef("power_threshold", 0, 200, 0.5, UnitOfPower.WATT, lambda r: r.power, "mdi:flash"),
    NumberDef("power_stop_minutes", 0, 30, 1, UnitOfTime.MINUTES, lambda r: r.power, "mdi:timer-stop-outline"),
    NumberDef("fixed_stage", 1, 10, 1, None, lambda r: r.staged, "mdi:fan-speed-1"),
    NumberDef("hum_stage", 1, 10, 1, None, lambda r: r.staged and r.humidity, "mdi:fan-speed-2"),
    NumberDef("dehum_stage", 1, 10, 1, None, lambda r: r.staged and r.dehumidify, "mdi:fan-speed-1"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    add(VentilationNumber(c, d) for d in NUMBERS if d.enabled(c.rules))


class VentilationNumber(VentilationEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: VentilationCoordinator, d: NumberDef) -> None:
        super().__init__(coordinator, d.key, config=True)
        self._attr_native_min_value = d.min
        self._attr_native_max_value = min(d.max, coordinator.rules.stages) if "stage" in d.key else d.max
        self._attr_native_step = d.step
        self._attr_native_unit_of_measurement = d.unit
        if d.icon:
            self._attr_icon = d.icon
        if d.key in ("hum_on", "hum_off", "aq_on", "aq_off"):
            self._attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> float:
        return float(self.coordinator.settings[self._key])

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.set_setting(self._key, float(value))
