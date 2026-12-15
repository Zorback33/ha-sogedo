"""Transformation des relevés Sogedo en statistiques journalières.

Sans dépendance à Home Assistant : testable seul.

Principe :
- Seuls les jours avec un vrai index (relevé du compteur à minuit) font foi.
- Entre deux vrais index, l'écart est réparti uniformément (comme le fait Sogedo).
- Si l'index baisse (changement de compteur), on considère une conso nulle sur l'intervalle
  et on décale la suite pour garder un cumul croissant.
- La ligne du jour D porte la conso de D : index(D+1) - index(D). On ne produit donc
  rien pour le dernier jour relevé (sa journée n'est pas terminée).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Protocol


class _Reading(Protocol):
    day: date
    index_m3: float | None


@dataclass(frozen=True)
class DailyStat:
    """Statistique d'un jour : cumul depuis le premier relevé à la fin du jour D."""

    day: date
    state: float  # index (ajusté) du compteur à la fin du jour, en m³
    sum: float  # cumul consommé depuis le premier relevé, en m³
    consumption: float  # conso du jour, en m³
    interpolated: bool  # True si le jour tombe dans un trou de relevés


def adjusted_index_by_day(readings: Iterable[_Reading]) -> tuple[dict[date, float], set[date]]:
    """Index (ajusté, croissant) à minuit pour chaque jour du premier au dernier relevé.

    Retourne aussi l'ensemble des jours dont l'index est réel (non interpolé).
    """
    points = sorted(
        {r.day: r.index_m3 for r in readings if r.index_m3 is not None}.items()
    )
    result: dict[date, float] = {}
    real: set[date] = set()
    if not points:
        return result, real

    offset = 0.0
    prev_day, prev_raw = points[0]
    result[prev_day] = prev_raw
    real.add(prev_day)
    for day, raw in points[1:]:
        prev_adj = prev_raw + offset
        if raw < prev_raw:
            # Changement de compteur : conso inconnue dans l'intervalle -> 0
            offset = prev_adj - raw
        adj = raw + offset
        span = (day - prev_day).days
        for i in range(1, span):
            result[prev_day + timedelta(days=i)] = prev_adj + (adj - prev_adj) * i / span
        result[day] = adj
        real.add(day)
        prev_day, prev_raw = day, raw
    return result, real


def build_daily_stats(readings: Iterable[_Reading]) -> list[DailyStat]:
    """Construit les statistiques journalières à importer.

    Une première ligne (veille du premier relevé, conso 0) sert de point de départ au cumul.
    """
    index, real = adjusted_index_by_day(readings)
    if len(index) < 2:
        return []
    days = sorted(index)
    base = index[days[0]]
    stats = [
        DailyStat(
            day=days[0] - timedelta(days=1),
            state=round(base, 3),
            sum=0.0,
            consumption=0.0,
            interpolated=False,
        )
    ]
    for day, next_day in zip(days, days[1:]):
        end = index[next_day]
        stats.append(
            DailyStat(
                day=day,
                state=round(end, 3),
                sum=round(end - base, 3),
                consumption=round(end - index[day], 3),
                interpolated=not (day in real and next_day in real),
            )
        )
    return stats
