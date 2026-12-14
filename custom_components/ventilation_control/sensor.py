"""Status, Stufe und absolute Feuchte."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import VentilationCoordinator
from .entity import VentilationEntity
from .logic import REASONS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    c: VentilationCoordinator = hass.data[DOMAIN][entry.entry_id]
    ents: list[SensorEntity] = [StatusSensor(c)]
    if c.rules.staged:
        ents.append(StageSensor(c))
    if c.rules.dehumidify:
        ents += [
            MirrorSensor(c, "t_in", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
            MirrorSensor(c, "rh_in", SensorDeviceClass.HUMIDITY, PERCENTAGE),
            MirrorSensor(c, "t_out", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
            MirrorSensor(c, "rh_out", SensorDeviceClass.HUMIDITY, PERCENTAGE),
            AbsHumSensor(c, "ah_in"), AbsHumSensor(c, "ah_out"), AbsHumSensor(c, "ah_diff"),
        ]
    if c.rules.humidity:
        ents.append(MirrorSensor(c, "rh", SensorDeviceClass.HUMIDITY, PERCENTAGE))
    if c.rules.air_quality:
        ents.append(MirrorSensor(c, "aq", None, None))
    if c.rules.power:
        ents.append(MirrorSensor(c, "power", SensorDeviceClass.POWER, UnitOfPower.WATT))
    add(ents)


class MirrorSensor(VentilationEntity, SensorEntity):
    """Zeigt einen verwendeten Messwert am Lüftergerät (Diagnose)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: VentilationCoordinator, key: str, device_class, unit) -> None:
        super().__init__(coordinator, f"in_{key}")
        self._field = key
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self) -> float | None:
        return getattr(self.coordinator.inputs, self._field)


class StatusSensor(VentilationEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = REASONS
    _attr_icon = "mdi:fan-alert"

    def __init__(self, coordinator: VentilationCoordinator) -> None:
        super().__init__(coordinator, "status")

    @property
    def native_value(self) -> str:
        return self.coordinator.decision.reason

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.decision
        st = self.coordinator.state
        return {
            "soll_an": d.on,
            "laufzeit_min": d.extra.get("runtime_min"),
            "pause_bis": st.pause_until.isoformat() if st.pause_until else None,
        }


class StageSensor(VentilationEntity, SensorEntity):
    _attr_icon = "mdi:fan-speed-3"

    def __init__(self, coordinator: VentilationCoordinator) -> None:
        super().__init__(coordinator, "stage")

    @property
    def native_value(self) -> int:
        d = self.coordinator.decision
        return d.stage if d.on and d.stage else 0


class AbsHumSensor(VentilationEntity, SensorEntity):
    _attr_native_unit_of_measurement = "g/m³"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:water"

    def __init__(self, coordinator: VentilationCoordinator, key: str) -> None:
        super().__init__(coordinator, key)

    @property
    def native_value(self) -> float | None:
        return self.coordinator.decision.extra.get(self._key)
