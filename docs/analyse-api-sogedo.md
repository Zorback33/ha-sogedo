# Analyse de l'API mon-compte.sogedo.fr

Relevé le 15/12/2026 à partir de l'espace client (compteur télérelevé).

## Architecture du site

- Front : application Vue.js 3 (Vite), Axios pour les appels HTTP.
- Back : API REST JSON sous `https://mon-compte.sogedo.fr/api/...`.
- Authentification : **Azure AD B2C** via MSAL.js (`@azure/msal-browser`, msal-common v14.12).

## Authentification (Azure AD B2C)

| Élément | Valeur |
|---|---|
| Tenant B2C | `aelb2cprod.onmicrosoft.com` |
| Domaine de connexion | `login.mon-compte.sogedo.fr` (domaine personnalisé B2C) |
| Politique (custom policy) | `B2C_1A_signup_signin` |
| Client ID (application SPA) | `f2889c1f-a3a8-486a-9465-9e279e83ae18` |
| Scope API | `https://aelb2cprod.onmicrosoft.com/f2889c1f-a3a8-486a-9465-9e279e83ae18/read` (+ `openid offline_access`) |
| Découverte OIDC | `https://login.mon-compte.sogedo.fr/aelb2cprod.onmicrosoft.com/b2c_1a_signup_signin/v2.0/.well-known/openid-configuration` (répond 200) |
| Appels API | En-tête `Authorization: Bearer <access_token>` (401 + `WWW-Authenticate: Bearer` sans jeton) |
| Durée de l'access token | ~60 min |
| Refresh token | Oui, délivré (stocké par MSAL dans `localStorage`) |

Flux utilisé par le site : authorization code + PKCE (SPA). La page de connexion est affichée
dans une iframe (`/auth`) qui renvoie le résultat au parent via `postMessage`.

### Stratégie de connexion pour Home Assistant

Reproduire le flux B2C « custom policy » sans navigateur (méthode classique, aiohttp) :

1. `GET /authorize` (client_id, scope, redirect_uri du site, PKCE `code_challenge`, `response_type=code`)
   → récupérer dans le HTML `csrf` et `transId` (objet `SETTINGS`).
2. `POST /SelfAsserted?tx=...&p=B2C_1A_signup_signin` avec e-mail + mot de passe + en-tête `X-CSRF-TOKEN`.
3. `GET /api/CombinedSigninAndSignup/confirmed?...` → redirection 302 vers `redirect_uri?code=...`.
4. `POST /token` (code + `code_verifier`) → `access_token` + `refresh_token`.
5. Ensuite : renouveler avec `grant_type=refresh_token`; refaire 1–4 seulement si le refresh échoue.

À vérifier lors du script de test : noms exacts des champs du formulaire (`signInName`/`email`, `password`),
`redirect_uri` exact, absence de captcha / MFA, origine requise pour le token endpoint (SPA → en-tête `Origin`).

## Identifiants métier

- Contact : `GET /api/Contacts/GetContactsByEmail/{email}` → id contact.
- Abonnements : `GET /api/Contacts/getSubscriptions/{contactId}` → liste des `subscriptionId` (GUID).
- Toutes les routes de consommation prennent le **`subscriptionId`**.

## Routes de consommation

### `GET /api/Consumption/GetDailyMeterConsumption/{subscriptionId}?startDate=YYYY, MM, DD&endDate=YYYY, MM, DD`

Format de date atypique : `2026, 12, 14` (encodé `2026%2C%2012%2C%2014`).

```json
[{"isIndexValueAvailable":true,"indexValue":392.467,"consumptionValue":0.402,"consumptionLiterValue":402,"indexDate":"2026-12-14T00:00:00Z"},
 {"isIndexValueAvailable":true,"indexValue":392.869,"consumptionValue":0,"consumptionLiterValue":0,"indexDate":"2026-12-15T00:00:00Z"},
 {"isIndexValueAvailable":false,"indexValue":0,"consumptionValue":0,"consumptionLiterValue":0,"indexDate":"2026-12-16T00:00:00Z"}]
```

- `indexValue` en m³ (index du compteur à minuit UTC), `consumptionValue` en m³, `consumptionLiterValue` en L.
- La consommation du jour J = index(J+1) − index(J) ; le dernier jour n'a pas encore de conso.
- Les jours futurs ou sans relevé ont `isIndexValueAvailable:false`.

### `GET /api/Consumption/GetAllConsumptionsMeter/{subscriptionId}`

Tout l'historique journalier (depuis **février 2024** sur ce compte). Même format, sans `isIndexValueAvailable` :
- `indexValue: 0` = **pas de relevé ce jour-là** ; la conso affichée est alors une **moyenne lissée** répartie
  sur les jours manquants (valeur répétée).
- Idéal pour l'import initial de l'historique.

### `GET /api/Consumption/GetMonthlyMeterConsumption/{subscriptionId}?startDate=...&endDate=...`

```json
[{"value":12.221,"literValue":12221,"date":"2026-11-01T00:00:00Z"}]
```

### `GET /api/Consumption/GetInvoicedConsumption/{subscriptionId}`

Consommations facturées par semestre (`consumption` en m³, `startDate`, `endDate`, `isEstimated`).

### `GET /api/Consumption/GetLastYearAlerts/{subscriptionId}`

Alertes (fuites / surconsommation) de l'année. Vide sur ce compte → format à découvrir.

### Autres routes utiles

- `GET /api/Invoice/GetSolde/{subscriptionId}` : solde du compte.
- `GET /api/Invoice/GetPayableInvoices/{subscriptionId}` : factures à payer.

## Conséquences pour l'intégration

- Données **journalières**, disponibles avec ~1 jour de retard → import en **statistiques externes**
  (comme ha-linky), `statistic_id` du type `sogedo:<subscriptionId>`, unité m³, `has_sum=True`.
- Utiliser les **index** (cumul) quand ils existent ; pour les jours sans relevé, soit répartir l'écart
  d'index uniformément (ce que fait Sogedo), soit regrouper sur le jour du relevé suivant.
- Rafraîchissement : 2 fois par jour suffit.
- Capteurs bonus : dernier index (m³, `total_increasing`), solde, alerte fuite.

## Validation par le script de test (15/12/2026)

`test_sogedo.py` + `sogedo/api.py` : **toutes les étapes fonctionnent** (connexion B2C sans navigateur,
abonnements, journalier, mensuel, historique complet, alertes, refresh token).

- **Piège aiohttp** : le CookieJar renvoie `x-ms-cpim-csrf` entre guillemets → B2C répond par une page
  « AADB2C: An exception has occurred ». Solution : session dédiée avec `DummyCookieJar` et en-tête
  `Cookie` construit à la main pendant la connexion.
- **Python python.org sur macOS** : pas de magasin de certificats → utiliser `certifi` (HA le fait déjà).
- **Refresh token valable 24 h** (`refresh_token_expires_in: 86400`, limite B2C pour les clients SPA) :
  l'intégration doit garder e-mail + mot de passe et refaire une connexion complète chaque jour.
- **Abonnement** : `modeReleve: "T"` = télérelève.
- **Historique** : 1048 jours (02/2024 → aujourd'hui), dont **554 avec un vrai index (52 %)**.
- **Lissage des trous vérifié** : index 387,539 (01/12) → 389,059 (05/12) = 1,520 m³ sur 4 jours
  → Sogedo affiche 380 L/jour pour 01–04/12. Conso(J) = index(J+1) − index(J) (ex. 14/12 : 402 L).
- **Le jour courant** a déjà un index (minuit) mais une conso de 0 : ne pas l'importer avant le lendemain.
