"""Tests du client : une panne Sogedo ne doit jamais passer pour un mauvais mot de passe."""

import json
from urllib.parse import parse_qs, urlsplit

import aiohttp
from multidict import CIMultiDict
import pytest

from custom_components.sogedo.api import SogedoApiError, SogedoAuthError, SogedoClient

LOGIN_PAGE = '{"csrf":"csrf-token","transId":"StateProperties=abc"}'
TOKENS = json.dumps({"access_token": "a", "refresh_token": "r", "expires_in": 3600})
REJECTED = json.dumps({"status": "400", "message": "mot de passe non valide"})
INVALID_GRANT = json.dumps({"error": "invalid_grant", "error_description": "expired"})

OUTAGES = [
    pytest.param((500, "<html>"), id="500"),
    pytest.param((503, '{"error":"server_error"}'), id="503-json"),
    pytest.param((429, "{}"), id="429"),
    pytest.param((200, "<html>maintenance</html>"), id="non-json"),
    pytest.param((200, ""), id="vide"),
    pytest.param(aiohttp.ClientConnectionError("down"), id="connexion"),
    pytest.param(TimeoutError(), id="timeout"),
]


class FakeResponse:
    def __init__(self, status, text, headers=None):
        self.status = status
        self.headers = CIMultiDict(headers or {})
        self._text = text

    async def text(self, **_):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None


class FakeSession:
    """Site Sogedo simulé ; chaque étape peut être remplacée par une panne."""

    def __init__(self, **steps):
        self.cookie_jar = aiohttp.DummyCookieJar()
        self.steps = {
            "authorize": (200, LOGIN_PAGE),
            "SelfAsserted": (200, '{"status":"200"}'),
            "confirmed": None,
            "token": (200, TOKENS),
            "refresh": (200, TOKENS),
            "api": (200, "[]"),
            **steps,
        }
        self.calls = []

    def request(self, method, url, **kwargs):
        step = urlsplit(url).path.rsplit("/", 1)[-1]
        if step not in self.steps:
            step = "api"
        if step == "token" and kwargs["data"]["grant_type"] == "refresh_token":
            step = "refresh"
        self.calls.append(step)
        if step == "authorize":
            self.state = parse_qs(urlsplit(url).query)["state"][0]
        answer = self.steps[step]
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            location = f"https://mon-compte.sogedo.fr/auth?code=c&state={self.state}"
            return FakeResponse(302, "", {"Location": location})
        return FakeResponse(*answer)


def make_client(**steps):
    session = FakeSession(**steps)
    return SogedoClient(session, "user@example.com", "secret"), session


async def test_login_ok():
    client, session = make_client()
    await client.login()
    assert session.calls == ["authorize", "SelfAsserted", "confirmed", "token"]


async def test_rejected_credentials():
    client, _ = make_client(SelfAsserted=(200, REJECTED))
    with pytest.raises(SogedoAuthError):
        await client.login()


@pytest.mark.parametrize("step", ["authorize", "SelfAsserted", "confirmed", "token"])
@pytest.mark.parametrize("outage", OUTAGES)
async def test_outage_during_login_is_not_auth_error(step, outage):
    client, _ = make_client(**{step: outage})
    with pytest.raises(SogedoApiError):
        await client.login()


@pytest.mark.parametrize("outage", OUTAGES)
async def test_outage_during_refresh_or_api_is_not_auth_error(outage):
    client, session = make_client(refresh=outage)
    await client.login()
    client._expires_at = 0
    with pytest.raises(SogedoApiError):
        await client.get_alerts("sub")

    client, session = make_client(api=outage)
    with pytest.raises(SogedoApiError):
        await client.get_alerts("sub")


async def test_expired_refresh_token_logs_in_again():
    client, session = make_client(refresh=(400, INVALID_GRANT))
    await client.login()
    client._expires_at = 0
    assert await client.get_alerts("sub") == []
    assert session.calls[4:] == [
        "refresh", "authorize", "SelfAsserted", "confirmed", "token", "api"
    ]


async def test_expired_refresh_token_then_rejected_password():
    client, session = make_client(refresh=(400, INVALID_GRANT))
    await client.login()
    client._expires_at = 0
    session.steps["SelfAsserted"] = (200, REJECTED)
    with pytest.raises(SogedoAuthError):
        await client.get_alerts("sub")
