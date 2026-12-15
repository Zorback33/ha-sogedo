"""Script de test : connexion à Sogedo et affichage de la consommation d'eau.

Usage :
    .venv/bin/python test_sogedo.py

Le mot de passe est demandé au clavier (masqué) ; il n'est ni affiché ni enregistré.
On peut aussi définir SOGEDO_EMAIL / SOGEDO_PASSWORD dans l'environnement.
"""

import asyncio
import getpass
import os
import ssl
import sys
from datetime import date, timedelta

import aiohttp
import certifi

# Le client vit dans l'intégration ; on l'importe sans charger Home Assistant
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "custom_components", "sogedo"))
from api import SogedoClient, SogedoError  # noqa: E402


async def main() -> int:
    email = os.environ.get("SOGEDO_EMAIL") or input("E-mail Sogedo : ").strip()
    password = os.environ.get("SOGEDO_PASSWORD") or getpass.getpass("Mot de passe : ")

    # Python python.org sur macOS n'a pas de magasin de certificats : on utilise certifi
    connector = aiohttp.TCPConnector(ssl=ssl.create_default_context(cafile=certifi.where()))
    async with aiohttp.ClientSession(connector=connector) as session:
        client = SogedoClient(session, email, password)

        print("\n1. Connexion (Azure AD B2C)…")
        try:
            await client.login()
        except SogedoError as err:
            print(f"   ÉCHEC : {err}")
            return 1
        print("   OK")
        print(f"   Durée de vie du refresh token : {client.refresh_token_expires_in} s")

        print("\n2. Abonnements")
        contact_id = await client.get_contact_id()
        subs = await client.get_subscriptions(contact_id)
        for s in subs:
            print(
                f"   - contrat {s.get('contractNumber')} | compteur {s.get('serialNumberCompteur')}"
                f" | relève : {s.get('modeReleve')} | id {s['id']}"
            )
        sub_id = subs[0]["id"]

        today = date.today()
        print("\n3. 14 derniers jours")
        for r in await client.get_daily(sub_id, today - timedelta(days=14), today):
            index = f"{r.index_m3:10.3f} m³" if r.index_m3 is not None else "   (pas de relevé)"
            print(f"   {r.day}  index {index}   conso {r.consumption_l:5d} L")

        print("\n4. 6 derniers mois")
        monthly = await client.get_monthly(sub_id, date(today.year - 1, 1, 1), today)
        for m in monthly[-7:]:
            print(f"   {m['date'][:7]}  {m['value']:7.3f} m³")

        print("\n5. Historique complet")
        history = await client.get_all_daily(sub_id)
        real = [r for r in history if r.index_m3 is not None]
        print(f"   {len(history)} jours, du {history[0].day} au {history[-1].day}")
        print(f"   dont {len(real)} jours avec un vrai relevé d'index ({len(real) * 100 // len(history)} %)")

        print("\n6. Alertes de l'année")
        print(f"   {await client.get_alerts(sub_id)}")

        print("\n7. Renouvellement du jeton (refresh token)…")
        try:
            await client.refresh()
            print("   OK")
        except SogedoError as err:
            print(f"   ÉCHEC : {err}")

    print("\nTerminé.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
