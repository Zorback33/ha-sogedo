"""Coordinateur : récupère les relevés Sogedo et les importe en statistiques."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.models.statistics import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SogedoAuthError, SogedoClient, SogedoError
from .const import CONF_CONTRACT_NUMBER, CONF_SUBSCRIPTION_ID, DOMAIN, UPDATE_INTERVAL
from .history import DailyStat, build_daily_stats

_LOGGER = logging.getLogger(__name__)

type SogedoConfigEntry = ConfigEntry[SogedoCoordinator]


@dataclass
class SogedoData:
    """Données exposées aux capteurs."""

    last_index: float | None = None
    last_index_day: date | None = None
    last_day: DailyStat | None = None
    month_consumption: float | None = None  # m³, mois du dernier jour complet
    alerts: list[dict[str, Any]] = field(default_factory=list)


def statistic_id(contract_number: str) -> str:
    return f"{DOMAIN}:consommation_eau_{contract_number}"


class SogedoCoordinator(DataUpdateCoordinator[SogedoData]):
    """Interroge Sogedo deux fois par jour."""

    config_entry: SogedoConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SogedoConfigEntry, client: SogedoClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.subscription_id: str = entry.data[CONF_SUBSCRIPTION_ID]
        self.contract_number: str = entry.data[CONF_CONTRACT_NUMBER]

    async def _async_update_data(self) -> SogedoData:
        try:
            readings = await self.client.get_all_daily(self.subscription_id)
            alerts = await self.client.get_alerts(self.subscription_id)
        except SogedoAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SogedoError as err:
            raise UpdateFailed(str(err)) from err

        stats = build_daily_stats(readings)
        if stats:
            self._import_statistics(stats)

        data = SogedoData(alerts=alerts or [])
        real = [r for r in readings if r.index_m3 is not None]
        if real:
            last = max(real, key=lambda r: r.day)
            data.last_index, data.last_index_day = last.index_m3, last.day
        if len(stats) > 1:
            data.last_day = stats[-1]
            month = (stats[-1].day.year, stats[-1].day.month)
            data.month_consumption = round(
                sum(s.consumption for s in stats if (s.day.year, s.day.month) == month), 3
            )
        return data

    def _import_statistics(self, stats: list[DailyStat]) -> None:
        """(Ré)importe tout l'historique : l'opération écrase les lignes existantes."""
        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"Sogedo consommation d'eau {self.contract_number}",
            source=DOMAIN,
            statistic_id=statistic_id(self.contract_number),
            unit_class="volume",
            unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        )
        rows = [
            StatisticData(
                start=dt_util.start_of_local_day(s.day),
                state=s.state,
                sum=s.sum,
            )
            for s in stats
        ]
        async_add_external_statistics(self.hass, metadata, rows)
        _LOGGER.debug("%s jours importés dans %s", len(rows), metadata["statistic_id"])
