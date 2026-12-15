"""Intégration Sogedo : consommation d'eau depuis mon-compte.sogedo.fr."""

from __future__ import annotations

import aiohttp

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import SogedoClient
from .coordinator import SogedoConfigEntry, SogedoCoordinator

PLATFORMS = [Platform.SENSOR]


def create_client(hass: HomeAssistant, email: str, password: str) -> SogedoClient:
    """Client avec une session sans cookie jar (cookies B2C gérés à la main)."""
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    return SogedoClient(session, email, password)


async def async_setup_entry(hass: HomeAssistant, entry: SogedoConfigEntry) -> bool:
    client = create_client(hass, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    coordinator = SogedoCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SogedoConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
