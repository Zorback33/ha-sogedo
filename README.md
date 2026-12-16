# Sogedo pour Home Assistant

Intégration non officielle qui importe la consommation d'eau de l'espace client
[mon-compte.sogedo.fr](https://mon-compte.sogedo.fr) dans Home Assistant, sur le modèle de
[ha-linky](https://github.com/bokub/ha-linky) : l'historique journalier est importé dans les
**statistiques long terme**, au bon jour, et s'affiche dans **Énergie → Eau**.

> Nécessite un **compteur télérelevé** (l'espace client affiche « Vous disposez d'un compteur TÉLÉRELEVÉ »).

![Consommation d'eau Sogedo dans le tableau Énergie de Home Assistant](docs/images/energie-eau.webp)

## Fonctionnement

- Connexion avec l'e-mail et le mot de passe de l'espace client (Azure AD B2C, sans navigateur).
- Toutes les 12 h : récupération de tout l'historique journalier, recalcul et (ré)import des statistiques.
- Les données ont **un jour de retard** : la consommation d'hier apparaît aujourd'hui.
- Les jours sans relevé sont lissés comme le fait Sogedo (écart d'index réparti uniformément) :
  les totaux restent exacts.
- Un changement de compteur (index qui repart de zéro) est géré.

<!-- ha-marketplace:exclude-start -->
## Installation

### Via le Marketplace (recommandé : mises à jour automatiques)

Depuis Home Assistant 2026.11, le **Marketplace** intégré remplace HACS.

[![Ouvrir dans le Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zorback33&repository=ha-sogedo&category=integration)

Ou à la main :

1. **Paramètres → Marketplace** (accepter l'avertissement la première fois).
2. En haut à droite : **Add from link** → `Zorback33/ha-sogedo` → **Add**.
   Le Marketplace demande de connecter GitHub (code à saisir sur github.com, accès en lecture seule).
3. Ouvrir **Sogedo** dans la liste → **Install**, puis redémarrer Home Assistant
   (une réparation le propose dans **Paramètres → Système → Réparations**).

Les nouvelles versions apparaissent ensuite dans **Paramètres → Mises à jour**.

### Via HACS (Home Assistant 2025.11 à 2026.10)

HACS → menu ⋮ → **Dépôts personnalisés** → `https://github.com/Zorback33/ha-sogedo`,
type **Intégration**, puis installer **Sogedo** et redémarrer.
Lors du passage à Home Assistant 2026.11 ou plus, l'installation est reprise automatiquement
par le Marketplace.

### Manuelle (sans mises à jour automatiques)

Copier le dossier `custom_components/sogedo` dans le dossier `config/custom_components/`
de Home Assistant, puis redémarrer.
<!-- ha-marketplace:exclude-end -->

## Configuration

1. **Paramètres → Appareils et services → Ajouter une intégration → Sogedo**.
2. Saisir l'e-mail et le mot de passe de l'espace client (choisir le contrat s'il y en a plusieurs).
3. **Paramètres → Tableaux de bord → Énergie → Consommation d'eau → Ajouter une source d'eau**,
   puis choisir la statistique **« Sogedo consommation d'eau &lt;n° de contrat&gt; »**.

Le premier import peut prendre quelques minutes à apparaître dans le tableau Énergie.

## Entités

| Entité | Description |
|---|---|
| Index compteur | Dernier index réel relevé (m³), avec sa date |
| Consommation dernier jour | Conso du dernier jour complet (L), attribut `lisse` si le jour tombait dans un trou |
| Consommation du mois | Cumul du mois en cours jusqu'au dernier jour complet (m³) |
| Alertes | Nombre d'alertes Sogedo (fuite, surconsommation) de l'année |

Ces capteurs servent à l'affichage et aux automatisations. Pour le tableau Énergie,
utiliser la **statistique** ci-dessus, datée au bon jour.

## Développement

- `test_sogedo.py` : test de connexion en ligne de commande, sans Home Assistant.
- `tests/` : tests automatiques (`pytest-homeassistant-custom-component`).
- `docs/analyse-api-sogedo.md` : analyse de l'API du site.

Publier une version : passer `version` dans `custom_components/sogedo/manifest.json`
(ex. `0.1.1`), pousser, puis créer une **Release** GitHub avec le tag `v0.1.1`.
Le Marketplace (ou HACS) la proposera alors en mise à jour.

Cette intégration n'est ni développée ni soutenue par Sogedo.
