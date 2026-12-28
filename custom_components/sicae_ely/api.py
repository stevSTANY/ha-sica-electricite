"""Client de l'espace client SICAE-ELY, en lecture seule.

Chaque lecture ouvre une session, lit, puis se déconnecte. Seuls les appels de READ_ONLY_PATHS
peuvent partir : aucune modification du compte n'est possible par ce code.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

import aiohttp

BASE_URL = "https://espaceclient.sicae-ely.fr/ael/api/"
READ_ONLY_PATHS = frozenset(
    {"connect/loginclient", "connect/logout", "user/clients", "contrat/releves"}
)
TIMEOUT = aiohttp.ClientTimeout(total=40)


class SicaeError(Exception):
    """Le site ne répond pas ou répond autre chose que prévu."""


class SicaeAuthError(SicaeError):
    """Identifiants refusés, ou action demandée sur le site (code PIN, mot de passe expiré)."""


class SicaeClient:
    def __init__(self, session: aiohttp.ClientSession, user: str, password: str) -> None:
        self._session = session
        self._user = user
        self._password = password

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        if path not in READ_ONLY_PATHS:
            raise SicaeError(f"Appel non autorisé : {path}")
        try:
            async with self._session.post(BASE_URL + path, json=body, timeout=TIMEOUT) as res:
                text = await res.text()
                status = res.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SicaeError(f"{path} : {type(err).__name__}") from err
        if status != 200:
            raise SicaeError(f"{path} : HTTP {status}")
        if path == "connect/logout":
            return None
        try:
            return json.loads(text)
        except ValueError as err:
            raise SicaeError(f"{path} : réponse illisible") from err

    async def fetch(self) -> list[dict[str, Any]]:
        """Contrats du compte, chacun avec factures, mensualisation et tout l'historique des relevés."""
        login = await self._post("connect/loginclient", {"user": self._user, "password": self._password})
        if not isinstance(login, dict) or not login.get("token"):
            raise SicaeAuthError((login or {}).get("error") or "Connexion refusée" if isinstance(login, dict) else "Connexion refusée")
        auth = {"user": login["user"], "token": login["token"]}
        try:
            if login.get("validationRequired") or login.get("passwordExpired"):
                raise SicaeAuthError("Le site demande une validation : connecte-toi une fois sur l'espace client")
            clients = await self._post("user/clients", {**auth, "full": True})
            if not isinstance(clients, list):
                raise SicaeError("user/clients : réponse inattendue")
            contracts = []
            for client in clients:
                for contract in client.get("contrats") or []:
                    readings = await self._post(
                        "contrat/releves",
                        {
                            **auth,
                            "referenceClient": client["reference"],
                            "referenceContrat": contract["reference"],
                            "debut": "2000-01-01T00:00:00.000Z",
                            "fin": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                        },
                    )
                    if not isinstance(readings, list):
                        raise SicaeError("contrat/releves : réponse inattendue")
                    contracts.append({**contract, "releves": readings})
            return contracts
        finally:
            try:
                await self._post("connect/logout", auth)
            except SicaeError:
                pass
