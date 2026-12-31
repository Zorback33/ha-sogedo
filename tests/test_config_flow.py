"""Tests du flux de configuration."""

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.data_entry_flow import FlowResultType

from custom_components.sogedo.api import SogedoApiError, SogedoAuthError
from custom_components.sogedo.const import CONF_CONTRACT_NUMBER, CONF_SUBSCRIPTION_ID, DOMAIN

from .conftest import SUBSCRIPTION

CREDS = {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "secret"}


async def test_user_flow_single_contract(recorder_mock, hass, mock_client):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Sogedo {SUBSCRIPTION['contractNumber']}"
    assert result["data"][CONF_SUBSCRIPTION_ID] == SUBSCRIPTION["id"]
    assert result["data"][CONF_CONTRACT_NUMBER] == SUBSCRIPTION["contractNumber"]
    assert result["result"].unique_id == SUBSCRIPTION["id"]


async def test_user_flow_invalid_auth_then_ok(recorder_mock, hass, mock_client):
    mock_client.login.side_effect = SogedoAuthError("bad")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    mock_client.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_outage_shows_cannot_connect(recorder_mock, hass, mock_client):
    mock_client.login.side_effect = SogedoApiError("HTTP 503")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_multiple_contracts(recorder_mock, hass, mock_client):
    other = {**SUBSCRIPTION, "id": "other-id", "contractNumber": "999"}
    mock_client.get_subscriptions.return_value = [SUBSCRIPTION, other]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDS)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "subscription"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUBSCRIPTION_ID: "other-id"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CONTRACT_NUMBER] == "999"
