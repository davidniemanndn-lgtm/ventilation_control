"""Schalter: Automatik, Ruhezeit, Ausnahme, Abschalten nach Leistung."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity

ICONS = {
    "automatik": "mdi:fan-auto",
    "quiet_enabled": "mdi:weather-night",
    "quiet_exception": "mdi:weather-night-partly-cloudy",
    "power_stop": "mdi:power-plug-off-outline",
    "open_off": "mdi:window-open-variant",
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    keys = ["automatik", "quiet_enabled"]
    if c.rules.humidity or c.rules.air_quality:
        keys.append("quiet_exception")
    if c.rules.door:
        keys.append("open_off")
    if c.rules.power:
        keys.append("power_stop")
    add(VentilationSwitch(c, k) for k in keys)


class VentilationSwitch(VentilationEntity, SwitchEntity):
    def __init__(self, coordinator: VentilationCoordinator, key: str) -> None:
        super().__init__(coordinator, key, config=key != "automatik")
        self._attr_icon = ICONS.get(key)

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.settings[self._key])

    async def async_turn_on(self, **kwargs) -> None:
        self.coordinator.set_setting(self._key, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.coordinator.set_setting(self._key, False)
