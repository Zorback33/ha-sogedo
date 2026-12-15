"""Tests du calcul des statistiques (sans Home Assistant)."""

from datetime import date

import pytest

from custom_components.sogedo.api import DailyReading
from custom_components.sogedo.history import build_daily_stats

from .conftest import make_readings


def test_gap_is_spread_evenly_and_sum_is_exact():
    stats = build_daily_stats(make_readings())
    by_day = {s.day: s for s in stats}

    # Ligne de départ la veille du premier relevé
    assert stats[0].day == date(2026, 11, 30)
    assert stats[0].sum == 0
    # Trou 1→5 déc : 1,520 m³ sur 4 jours = 0,380 m³/jour, marqués lissés
    for d in range(1, 5):
        s = by_day[date(2026, 12, d)]
        assert s.consumption == pytest.approx(0.380)
        assert s.interpolated
    # Jours avec deux vrais index
    assert by_day[date(2026, 12, 5)].consumption == pytest.approx(0.400)
    assert not by_day[date(2026, 12, 5)].interpolated
    # Le dernier jour relevé (8 déc) n'est pas terminé : pas de ligne
    assert stats[-1].day == date(2026, 12, 7)
    assert stats[-1].sum == pytest.approx(390.219 - 387.539)
    assert stats[-1].state == pytest.approx(390.219)


def test_sum_is_monotonic_across_meter_change():
    readings = [
        DailyReading(date(2024, 1, 1), 950.0, 0),
        DailyReading(date(2024, 1, 2), 951.0, 0),
        DailyReading(date(2024, 1, 4), 0.5, 0),  # nouveau compteur
        DailyReading(date(2024, 1, 5), 1.0, 0),
    ]
    stats = build_daily_stats(readings)
    sums = [s.sum for s in stats]
    assert sums == sorted(sums)
    assert stats[-1].sum == pytest.approx(1.0 + 0.5)  # 1 m³ avant + 0,5 m³ après


def test_not_enough_data():
    assert build_daily_stats([]) == []
    assert build_daily_stats([DailyReading(date(2024, 1, 1), 10.0, 0)]) == []
