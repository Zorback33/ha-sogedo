"""Fixtures communes."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.sogedo.api import DailyReading

pytest_plugins = ["pytest_homeassistant_custom_component"]

SUBSCRIPTION = {
    "id": "00000000-0000-0000-0000-000000000001",
    "contractNumber": "28000000000000001",
    "serialNumberCompteur": "76500000",
    "address": "1 rue de l'Eau",
    "city": "VILLE",
    "modeReleve": "T",
}


def make_readings() -> list[DailyReading]:
    """1er au 8 déc : trou du 2 au 4, puis relevés quotidiens ; le 8 est le jour courant."""
    idx = {
        date(2026, 12, 1): 387.539,
        date(2026, 12, 5): 389.059,
        date(2026, 12, 6): 389.459,
        date(2026, 12, 7): 389.866,
        date(2026, 12, 8): 390.219,
    }
    out = []
    for day_num in range(1, 9):
        d = date(2026, 12, day_num)
        out.append(DailyReading(day=d, index_m3=idx.get(d), consumption_l=0))
    return out


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """L'enregistreur doit exister avant hass : c'est une dépendance de l'intégration."""
    yield


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.get_contact_id.return_value = "contact-1"
    client.get_subscriptions.return_value = [SUBSCRIPTION]
    client.get_all_daily.return_value = make_readings()
    client.get_alerts.return_value = []
    with (
        patch("custom_components.sogedo.create_client", return_value=client),
        patch("custom_components.sogedo.config_flow.create_client", return_value=client),
    ):
        yield client
