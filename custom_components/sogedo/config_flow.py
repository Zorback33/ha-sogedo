"""Configuration de l'intégration Sogedo depuis l'interface."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import create_client
from .api import SogedoAuthError, SogedoError
from .const import CONF_CONTRACT_NUMBER, CONF_METER_SERIAL, CONF_SUBSCRIPTION_ID, DOMAIN

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
        ),
    }
)


class SogedoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Flux de configuration Sogedo."""

    VERSION = 1

    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}
        self._subscriptions: list[dict[str, Any]] = []

    async def _validate(self, email: str, password: str) -> tuple[list[dict[str, Any]], str | None]:
        """Connexion + liste des abonnements. Retourne (abonnements, clé d'erreur)."""
        client = create_client(self.hass, email, password)
        try:
            await client.login()
            contact_id = await client.get_contact_id()
            subscriptions = await client.get_subscriptions(contact_id)
        except SogedoAuthError:
            return [], "invalid_auth"
        except SogedoError:
            return [], "cannot_connect"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Erreur inattendue pendant la connexion à Sogedo")
            return [], "unknown"
        if not subscriptions:
            return [], "no_subscription"
        return subscriptions, None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            subscriptions, error = await self._validate(email, user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                self._credentials = {CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]}
                self._subscriptions = subscriptions
                if len(subscriptions) == 1:
                    return await self._create(subscriptions[0])
                return await self.async_step_subscription()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_subscription(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choix du contrat quand le compte en a plusieurs."""
        if user_input is not None:
            sub = next(s for s in self._subscriptions if s["id"] == user_input[CONF_SUBSCRIPTION_ID])
            return await self._create(sub)
        options = [
            SelectOptionDict(
                value=s["id"],
                label=f"{s.get('contractNumber')} — {s.get('address', '')} {s.get('city', '')}".strip(),
            )
            for s in self._subscriptions
        ]
        return self.async_show_form(
            step_id="subscription",
            data_schema=vol.Schema(
                {vol.Required(CONF_SUBSCRIPTION_ID): SelectSelector(SelectSelectorConfig(options=options))}
            ),
        )

    async def _create(self, sub: dict[str, Any]) -> ConfigFlowResult:
        await self.async_set_unique_id(sub["id"])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=f"Sogedo {sub.get('contractNumber')}",
            data={
                **self._credentials,
                CONF_SUBSCRIPTION_ID: sub["id"],
                CONF_CONTRACT_NUMBER: str(sub.get("contractNumber")),
                CONF_METER_SERIAL: sub.get("serialNumberCompteur"),
            },
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Nouveau mot de passe (ex. après un changement sur le site Sogedo)."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            _, error = await self._validate(entry.data[CONF_EMAIL], user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
                    )
                }
            ),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )
