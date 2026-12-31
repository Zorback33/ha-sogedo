"""Client asynchrone pour l'espace client Sogedo (mon-compte.sogedo.fr).

Connexion : Azure AD B2C (politique B2C_1A_SIGNUP_SIGNIN), flux authorization code + PKCE,
rejoué sans navigateur. Voir docs/analyse-api-sogedo.md.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp
from multidict import CIMultiDictProxy

LOGIN_BASE = "https://login.mon-compte.sogedo.fr"
TENANT = "aelb2cprod.onmicrosoft.com"
POLICY = "B2C_1A_SIGNUP_SIGNIN"
CLIENT_ID = "f2889c1f-a3a8-486a-9465-9e279e83ae18"
SITE = "https://mon-compte.sogedo.fr"
REDIRECT_URI = f"{SITE}/auth"
API_BASE = f"{SITE}/api"
SCOPE = (
    "openid profile offline_access "
    f"https://{TENANT}/{CLIENT_ID}/read"
)

_POLICY_BASE = f"{LOGIN_BASE}/{TENANT}/{POLICY}"
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


class SogedoError(Exception):
    """Erreur générique Sogedo."""


class SogedoAuthError(SogedoError):
    """Identifiants ou refresh token réellement refusés par Sogedo."""


class SogedoApiError(SogedoError):
    """Sogedo injoignable ou réponse inattendue : à réessayer plus tard."""


@dataclass
class DailyReading:
    """Un jour de consommation."""

    day: date
    index_m3: float | None  # index réel du compteur, None si pas de relevé ce jour-là
    consumption_l: int  # conso du jour en litres (lissée par Sogedo si pas de relevé)


@dataclass
class _Response:
    """Réponse HTTP entièrement lue."""

    status: int
    headers: CIMultiDictProxy[str]
    text: str

    def json(self, what: str) -> Any:
        try:
            return json.loads(self.text)
        except ValueError as err:
            raise SogedoApiError(f"{what} : réponse non JSON (HTTP {self.status})") from err


async def _request(
    session: aiohttp.ClientSession, method: str, url: str, what: str, **kwargs: Any
) -> _Response:
    """Requête HTTP ; une panne (réseau, délai, 429, 5xx) lève SogedoApiError."""
    try:
        async with session.request(method, url, **kwargs) as resp:
            result = _Response(resp.status, resp.headers, await resp.text(errors="replace"))
    except (aiohttp.ClientError, TimeoutError) as err:
        raise SogedoApiError(f"{what} : {type(err).__name__} {err}".rstrip()) from err
    if result.status == 429 or result.status >= 500:
        raise SogedoApiError(f"{what} : HTTP {result.status}")
    return result


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return verifier, challenge


def _api_date(d: date) -> str:
    # Format attendu par l'API : "2026, 12, 14"
    return f"{d.year}, {d.month:02d}, {d.day:02d}"


def _parse_day(value: str) -> date:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).date()


class SogedoClient:
    """Client de l'API Sogedo. Ne journalise jamais le mot de passe ni les jetons.

    De préférence, fournir une session créée avec ``cookie_jar=aiohttp.DummyCookieJar()`` :
    les cookies de connexion B2C sont gérés à la main (voir ``login``).
    """

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._expires_at = 0.0
        self.refresh_token_expires_in: int | None = None

    # ------------------------------------------------------------------ auth

    async def login(self) -> None:
        """Connexion complète avec e-mail + mot de passe.

        SogedoAuthError uniquement si Sogedo refuse les identifiants ; tout autre
        échec (panne, maintenance, page inattendue) lève SogedoApiError.
        """
        verifier, challenge = _pkce_pair()
        state = secrets.token_urlsafe(16)

        # Les cookies B2C (x-ms-cpim-csrf, ...) contiennent des caractères que le
        # CookieJar d'aiohttp renvoie entre guillemets : le serveur ne reconnaît plus
        # le jeton CSRF ("AADB2C: An exception has occurred"). On les gère donc à la
        # main, dans une session dédiée sans cookie jar.
        cookies: dict[str, str] = {}

        def store(resp: _Response) -> None:
            for raw in resp.headers.getall("Set-Cookie", []):
                name, _, rest = raw.partition("=")
                cookies[name.strip()] = rest.split(";", 1)[0]

        def headers(**extra: str) -> dict[str, str]:
            h = {"User-Agent": _USER_AGENT, **extra}
            if cookies:
                h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
            return h

        if isinstance(self._session.cookie_jar, aiohttp.DummyCookieJar):
            session_cm: Any = contextlib.nullcontext(self._session)
        else:
            session_cm = aiohttp.ClientSession(
                connector=self._session.connector,
                connector_owner=False,
                cookie_jar=aiohttp.DummyCookieJar(),
            )
        async with session_cm as login_session:
            # 1. Page de connexion : récupérer csrf + transId
            params = {
                "client_id": CLIENT_ID,
                "scope": SCOPE,
                "redirect_uri": REDIRECT_URI,
                "response_type": "code",
                "response_mode": "query",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": state,
                "nonce": secrets.token_urlsafe(16),
            }
            authorize_url = f"{_POLICY_BASE}/oauth2/v2.0/authorize?{urlencode(params)}"
            resp = await _request(
                login_session, "GET", authorize_url, "Page de connexion", headers=headers()
            )
            store(resp)
            if resp.status != 200:
                raise SogedoApiError(f"Page de connexion : HTTP {resp.status}")
            csrf = re.search(r'"csrf":"([^"]+)"', resp.text)
            trans_id = re.search(r'"transId":"([^"]+)"', resp.text)
            if not csrf or not trans_id:
                raise SogedoApiError("csrf/transId introuvables dans la page de connexion")
            csrf_token, tx = csrf.group(1), trans_id.group(1)

            # 2. Envoi des identifiants
            resp = await _request(
                login_session,
                "POST",
                f"{_POLICY_BASE}/SelfAsserted",
                "Envoi des identifiants",
                params={"tx": tx, "p": POLICY},
                data={
                    "request_type": "RESPONSE",
                    "signInName": self._email,
                    "password": self._password,
                },
                headers=headers(
                    **{
                        "X-CSRF-TOKEN": csrf_token,
                        "X-Requested-With": "XMLHttpRequest",
                        "Origin": LOGIN_BASE,
                        "Referer": authorize_url,
                    }
                ),
            )
            store(resp)
            # B2C répond en HTTP 200 avec le vrai statut dans le JSON :
            # {"status": "400", "message": "..."} quand les identifiants sont refusés
            result = resp.json("Envoi des identifiants")
            status = str(result.get("status")) if isinstance(result, dict) else ""
            if status == "400":
                raise SogedoAuthError(f"Connexion refusée : {result.get('message', '')}")
            if status != "200":
                raise SogedoApiError(f"Envoi des identifiants : statut inattendu {status!r}")

            # 3. Confirmation -> redirection vers /auth?code=...
            resp = await _request(
                login_session,
                "GET",
                f"{_POLICY_BASE}/api/CombinedSigninAndSignup/confirmed",
                "Confirmation de connexion",
                params={"rememberMe": "false", "csrf_token": csrf_token, "tx": tx, "p": POLICY},
                headers=headers(Referer=authorize_url),
                allow_redirects=False,
            )
        # Les identifiants sont acceptés : un échec à partir d'ici n'est pas de leur fait
        parts = urlsplit(resp.headers.get("Location", ""))
        qs = parse_qs(parts.query) or parse_qs(parts.fragment)
        if "error" in qs:
            raise SogedoApiError(
                f"{qs['error'][0]} : {qs.get('error_description', [''])[0]}"
            )
        if "code" not in qs:
            raise SogedoApiError(f"Pas de code d'autorisation (HTTP {resp.status})")
        if qs.get("state", [None])[0] != state:
            raise SogedoApiError("state OAuth inattendu")

        # 4. Échange du code contre les jetons
        await self._token_request(
            {
                "grant_type": "authorization_code",
                "code": qs["code"][0],
                "code_verifier": verifier,
                "redirect_uri": REDIRECT_URI,
            }
        )

    async def refresh(self) -> None:
        """Renouvelle l'access token avec le refresh token."""
        if not self._refresh_token:
            raise SogedoAuthError("Aucun refresh token")
        await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": self._refresh_token}
        )

    async def _token_request(self, data: dict[str, str]) -> None:
        resp = await _request(
            self._session,
            "POST",
            f"{_POLICY_BASE}/oauth2/v2.0/token",
            "Demande de jeton",
            data={"client_id": CLIENT_ID, "scope": SCOPE, **data},
            # Client de type SPA : B2C exige un en-tête Origin
            headers={"User-Agent": _USER_AGENT, "Origin": SITE},
        )
        payload = resp.json("Demande de jeton")
        if not isinstance(payload, dict):
            raise SogedoApiError(f"Demande de jeton : réponse inattendue (HTTP {resp.status})")
        if resp.status != 200 or "access_token" not in payload:
            message = (
                f"Jeton refusé (HTTP {resp.status}) : "
                f"{payload.get('error')} {str(payload.get('error_description', ''))[:200]}"
            )
            # Refresh token expiré ou révoqué : _ensure_token refait une connexion complète
            if data["grant_type"] == "refresh_token" and "error" in payload:
                raise SogedoAuthError(message)
            raise SogedoApiError(message)
        self._access_token = payload["access_token"]
        self._refresh_token = payload.get("refresh_token", self._refresh_token)
        self._expires_at = time.time() + int(payload.get("expires_in", 3600))
        self.refresh_token_expires_in = payload.get("refresh_token_expires_in")

    async def _ensure_token(self) -> None:
        if self._access_token and time.time() < self._expires_at - 120:
            return
        if self._refresh_token:
            try:
                await self.refresh()
                return
            except SogedoAuthError:
                pass
        await self.login()

    # ------------------------------------------------------------------- API

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        await self._ensure_token()
        for attempt in range(2):
            resp = await _request(
                self._session,
                "GET",
                f"{API_BASE}{path}",
                f"GET {path}",
                params=params,
                headers={
                    "Authorization": f"Bearer {self._access_token}",
                    "Accept": "application/json",
                    "User-Agent": _USER_AGENT,
                },
            )
            if resp.status == 401 and attempt == 0:
                self._access_token = None
                await self._ensure_token()
                continue
            if resp.status != 200:
                raise SogedoApiError(f"GET {path} : HTTP {resp.status}")
            return resp.json(f"GET {path}")
        raise SogedoApiError(f"GET {path} : non autorisé")

    async def get_contact_id(self) -> str:
        contacts = await self._get(f"/Contacts/GetContactsByEmail/{self._email}")
        if not contacts:
            raise SogedoApiError("Aucun contact pour cet e-mail")
        return contacts[0]["contactId"]

    async def get_subscriptions(self, contact_id: str) -> list[dict[str, Any]]:
        return await self._get(f"/Contacts/getSubscriptions/{contact_id}")

    async def get_daily(self, subscription_id: str, start: date, end: date) -> list[DailyReading]:
        rows = await self._get(
            f"/Consumption/GetDailyMeterConsumption/{subscription_id}",
            {"startDate": _api_date(start), "endDate": _api_date(end)},
        )
        return [
            DailyReading(
                day=_parse_day(r["indexDate"]),
                index_m3=r["indexValue"] if r.get("isIndexValueAvailable") else None,
                consumption_l=int(r["consumptionLiterValue"]),
            )
            for r in rows
        ]

    async def get_all_daily(self, subscription_id: str) -> list[DailyReading]:
        rows = await self._get(f"/Consumption/GetAllConsumptionsMeter/{subscription_id}")
        return [
            DailyReading(
                day=_parse_day(r["indexDate"]),
                index_m3=r["indexValue"] or None,  # 0 = pas de relevé
                consumption_l=int(r["consumptionLiterValue"]),
            )
            for r in rows
        ]

    async def get_monthly(self, subscription_id: str, start: date, end: date) -> list[dict[str, Any]]:
        return await self._get(
            f"/Consumption/GetMonthlyMeterConsumption/{subscription_id}",
            {"startDate": _api_date(start), "endDate": _api_date(end)},
        )

    async def get_alerts(self, subscription_id: str) -> list[dict[str, Any]]:
        return await self._get(f"/Consumption/GetLastYearAlerts/{subscription_id}")
