"""Tests de bout en bout : installation, capteurs, statistiques, réauthentification."""

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.util import dt as dt_util

from custom_components.sogedo.api import SogedoApiError, SogedoAuthError
from custom_components.sogedo.const import (
    CONF_CONTRACT_NUMBER,
    CONF_METER_SERIAL,
    CONF_SUBSCRIPTION_ID,
    DOMAIN,
)
from custom_components.sogedo.coordinator import statistic_id

from .conftest import SUBSCRIPTION


def make_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=SUBSCRIPTION["id"],
        data={
            CONF_EMAIL: "user@example.com",
            CONF_PASSWORD: "secret",
            CONF_SUBSCRIPTION_ID: SUBSCRIPTION["id"],
            CONF_CONTRACT_NUMBER: SUBSCRIPTION["contractNumber"],
            CONF_METER_SERIAL: SUBSCRIPTION["serialNumberCompteur"],
        },
    )


async def test_setup_sensors_and_statistics(recorder_mock, hass, mock_client):
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    states = {s.entity_id: s for s in hass.states.async_all("sensor")}
    index = next(s for e, s in states.items() if e.endswith("index_compteur") or e.endswith("meter_index"))
    assert float(index.state) == 390.219
    assert index.attributes["date_releve"] == "2026-12-08"
    last_day = next(s for e, s in states.items() if "dernier_jour" in e or "last_day" in e)
    assert float(last_day.state) == 353  # 7 déc : 389.866 -> 390.219
    month = next(s for e, s in states.items() if "du_mois" in e or "month" in e)
    assert float(month.state) == 2.68  # 1er -> 8 déc

    await async_wait_recording_done(hass)
    sid = statistic_id(SUBSCRIPTION["contractNumber"])
    stats = await hass.async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.start_of_local_day(dt_util.parse_date("2026-11-29")),
        None,
        {sid},
        "day",
        None,
        {"sum", "state"},
    )
    rows = stats[sid]
    assert len(rows) == 8  # 30 nov (départ) -> 7 déc
    assert rows[0]["sum"] == 0
    assert round(rows[-1]["sum"], 3) == round(390.219 - 387.539, 3)
    # Journée du 2 déc (trou) : 0,380 m³
    assert round(rows[2]["sum"] - rows[1]["sum"], 3) == 0.38


async def test_auth_failure_starts_reauth(recorder_mock, hass, mock_client):
    mock_client.get_all_daily.side_effect = SogedoAuthError("expired")
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_outage_retries_without_reauth(recorder_mock, hass, mock_client):
    mock_client.get_all_daily.side_effect = SogedoApiError("HTTP 503")
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()


async def test_reauth_updates_password(recorder_mock, hass, mock_client):
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "nouveau"}
    )
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "nouveau"
