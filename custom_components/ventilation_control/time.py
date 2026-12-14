"""Beginn und Ende der Ruhezeit."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, parse_time
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    add([VentilationTime(c, "quiet_start"), VentilationTime(c, "quiet_end")])


class VentilationTime(VentilationEntity, TimeEntity):
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator: VentilationCoordinator, key: str) -> None:
        super().__init__(coordinator, key, config=True)

    @property
    def native_value(self) -> time:
        return parse_time(self.coordinator.settings[self._key])

    async def async_set_value(self, value: time) -> None:
        self.coordinator.set_setting(self._key, value.strftime("%H:%M:%S"))
