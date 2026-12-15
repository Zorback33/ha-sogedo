"""Capteurs Sogedo.

Pour le tableau de bord Énergie, utiliser la statistique externe
« Sogedo consommation d'eau <contrat> » (journalière, datée au bon jour),
et non ces capteurs : leurs valeurs arrivent avec un jour de retard.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_METER_SERIAL, DOMAIN, MANUFACTURER
from .coordinator import SogedoConfigEntry, SogedoCoordinator, SogedoData

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SogedoSensorDescription(SensorEntityDescription):
    value_fn: Callable[[SogedoData], Any]
    attrs_fn: Callable[[SogedoData], dict[str, Any]] = lambda _: {}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


SENSORS: tuple[SogedoSensorDescription, ...] = (
    SogedoSensorDescription(
        key="index",
        translation_key="index",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=3,
        value_fn=lambda d: d.last_index,
        attrs_fn=lambda d: {"date_releve": _iso(d.last_index_day)},
    ),
    SogedoSensorDescription(
        key="last_day",
        translation_key="last_day",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value_fn=lambda d: round(d.last_day.consumption * 1000) if d.last_day else None,
        attrs_fn=lambda d: {
            "date": _iso(d.last_day.day) if d.last_day else None,
            "lisse": d.last_day.interpolated if d.last_day else None,
        },
    ),
    SogedoSensorDescription(
        key="month",
        translation_key="month",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=3,
        value_fn=lambda d: d.month_consumption,
        attrs_fn=lambda d: {
            "mois": d.last_day.day.strftime("%Y-%m") if d.last_day else None,
            "jusqu_au": _iso(d.last_day.day) if d.last_day else None,
        },
    ),
    SogedoSensorDescription(
        key="alerts",
        translation_key="alerts",
        value_fn=lambda d: len(d.alerts),
        attrs_fn=lambda d: {"alertes": d.alerts},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SogedoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(SogedoSensor(coordinator, desc) for desc in SENSORS)


class SogedoSensor(CoordinatorEntity[SogedoCoordinator], SensorEntity):
    """Capteur Sogedo."""

    _attr_has_entity_name = True
    entity_description: SogedoSensorDescription

    def __init__(self, coordinator: SogedoCoordinator, description: SogedoSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        sub_id = coordinator.subscription_id
        self._attr_unique_id = f"{sub_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sub_id)},
            name=f"Compteur d'eau {coordinator.contract_number}",
            manufacturer=MANUFACTURER,
            model="Compteur télérelevé",
            serial_number=coordinator.config_entry.data.get(CONF_METER_SERIAL),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://mon-compte.sogedo.fr/ma-consommation",
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.entity_description.attrs_fn(self.coordinator.data)
