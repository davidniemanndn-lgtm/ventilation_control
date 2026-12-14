"""Bedarf: Soll der Lüfter gerade laufen?"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    add([DemandSensor(c)])


class DemandSensor(VentilationEntity, BinarySensorEntity):
    _attr_icon = "mdi:fan-chevron-up"

    def __init__(self, coordinator: VentilationCoordinator) -> None:
        super().__init__(coordinator, "demand")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.decision.on)
