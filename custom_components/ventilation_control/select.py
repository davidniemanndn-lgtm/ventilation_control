"""Auswahl: Stufenmodus und Verhalten in der Ruhezeit (nur Stufen-Lüfter)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, QUIET_MODES, STAGE_MODES
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    if c.rules.staged:
        add([VentilationSelect(c, "stage_mode", STAGE_MODES), VentilationSelect(c, "quiet_mode", QUIET_MODES)])


class VentilationSelect(VentilationEntity, SelectEntity):
    def __init__(self, coordinator: VentilationCoordinator, key: str, options: list[str]) -> None:
        super().__init__(coordinator, key, config=True)
        self._attr_options = options

    @property
    def current_option(self) -> str:
        return self.coordinator.settings[self._key]

    async def async_select_option(self, option: str) -> None:
        self.coordinator.set_setting(self._key, option)
