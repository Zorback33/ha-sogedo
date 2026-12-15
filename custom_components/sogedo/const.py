"""Constantes de l'intégration Sogedo."""

from datetime import timedelta

DOMAIN = "sogedo"
MANUFACTURER = "Sogedo"

CONF_SUBSCRIPTION_ID = "subscription_id"
CONF_CONTRACT_NUMBER = "contract_number"
CONF_METER_SERIAL = "meter_serial"

UPDATE_INTERVAL = timedelta(hours=12)
