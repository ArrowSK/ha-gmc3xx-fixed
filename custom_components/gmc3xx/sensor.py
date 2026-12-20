"""Sensor entities for GMC3xx Radiation Monitor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfTemperature,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import entity_sources
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MIGRATE, DOMAIN
from .coordinator import GMCDataUpdateCoordinator
from .gmc_protocol import GMCSample


@dataclass(frozen=True, kw_only=True)
class GMCDescription:
    key: str
    name: str
    value_fn: Callable[[GMCSample], Any]
    native_unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = SensorStateClass.MEASUREMENT


CORE_SENSORS = (
    GMCDescription(
        key="cpm", name="GMC3xx CPM", value_fn=lambda data: data.cpm, native_unit="CPM"
    ),
    GMCDescription(
        key="voltage",
        name="GMC3xx Voltage",
        value_fn=lambda data: data.volt,
        native_unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
    ),
)
DIAGNOSTIC_MODEL_SENSORS = (
    GMCDescription(
        key="temperature",
        name="GMC3xx Temperature",
        value_fn=lambda data: data.temp,
        native_unit=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
    ),
    GMCDescription(
        key="gyro_x", name="GMC3xx Gyroscope X", value_fn=lambda data: data.x
    ),
    GMCDescription(
        key="gyro_y", name="GMC3xx Gyroscope Y", value_fn=lambda data: data.y
    ),
    GMCDescription(
        key="gyro_z", name="GMC3xx Gyroscope Z", value_fn=lambda data: data.z
    ),
)


LEGACY_KEYS = {"temperature": "temp", "gyro_x": "x", "gyro_y": "y", "gyro_z": "z"}
LEGACY_IDENTITY = (
    GMCDescription(
        key="version", name="GMC3xx Version", value_fn=lambda _: None, state_class=None
    ),
    GMCDescription(
        key="serial", name="GMC3xx Serial", value_fn=lambda _: None, state_class=None
    ),
)


def adopt_legacy_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: GMCDataUpdateCoordinator,
    descriptions: list[GMCDescription],
) -> None:
    """Move unloaded registry rows in place, preserving history."""
    registry = er.async_get(hass)
    sources = entity_sources(hass)
    pending = []
    for description in descriptions:
        key = LEGACY_KEYS.get(description.key, description.key)
        old_id = registry.async_get_entity_id("sensor", "mqtt", f"gmc3xx_{key}")
        if old_id is None:
            continue
        target = f"{coordinator.expected_serial}_{description.key}"
        if old_id in sources or registry.async_get_entity_id("sensor", DOMAIN, target):
            raise ValueError(
                "Unload legacy MQTT sensors and resolve duplicates before migration"
            )
        pending.append((old_id, target))
    for old_id, target in pending:
        registry.async_update_entity_platform(
            old_id, DOMAIN, new_config_entry_id=entry.entry_id, new_unique_id=target
        )


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GMCDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    descriptions = list(CORE_SENSORS)
    if entry.data.get(CONF_MIGRATE):
        descriptions.extend((*LEGACY_IDENTITY, *DIAGNOSTIC_MODEL_SENSORS))
        if not entry.data.get("migration_complete"):
            adopt_legacy_entities(hass, entry, coordinator, descriptions)
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "migration_complete": True}
            )
    elif coordinator.identity is not None and coordinator.identity.has_320_diagnostics:
        descriptions.extend(DIAGNOSTIC_MODEL_SENSORS)
    async_add_entities(
        GMC3xxSensor(coordinator, description) for description in descriptions
    )


class GMC3xxSensor(CoordinatorEntity[GMCDataUpdateCoordinator], SensorEntity):
    _attr_has_entity_name = False

    def __init__(
        self, coordinator: GMCDataUpdateCoordinator, description: GMCDescription
    ) -> None:
        super().__init__(coordinator)
        self._description = description
        self._attr_unique_id = f"{coordinator.expected_serial}_{description.key}"
        self._attr_name = description.name
        self._attr_native_unit_of_measurement = description.native_unit
        self._attr_device_class = description.device_class
        self._attr_state_class = description.state_class
        if coordinator.config_entry.data.get(CONF_MIGRATE):
            key = LEGACY_KEYS.get(description.key, description.key)
            self._attr_name = f"GMC3xx.{key}"
            if key in ("serial", "version", "x", "y", "z"):
                self._attr_entity_category = EntityCategory.DIAGNOSTIC
            if key in ("x", "y", "z"):
                self._attr_native_unit_of_measurement = key
                self._attr_state_class = None

    @property
    def native_value(self):
        if self._description.key == "serial":
            return self.coordinator.identity.serial_compat
        if self._description.key == "version":
            return self.coordinator.identity.version
        return self._description.value_fn(self.coordinator.data)

    @property
    def device_info(self) -> DeviceInfo:
        identity = self.coordinator.identity
        version = identity.version if identity else "GMC3xx"
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.expected_serial)},
            name="GMC3xx Radiation Monitor",
            manufacturer="GQ Electronics",
            model=version.split()[0],
            sw_version=version,
        )
