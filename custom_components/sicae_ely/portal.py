"""Portail « Suivi de consommation » (Linky) de SICAE-ELY : kWh et puissance maximum de chaque jour.

Lecture seule : seules la page de connexion et Site_Energie.aspx sont appelées. Site_Linky.aspx, qui a des boutons
modifiant le compteur (mode TIC, courbe de charge), ne doit jamais être appelée.
"""
from __future__ import annotations

import asyncio
from html import unescape
import re

import aiohttp

from .api import SicaeAuthError, SicaeError

BASE_URL = "https://espaceclient.sicae-ely.fr/sc/"
TIMEOUT = aiohttp.ClientTimeout(total=20)
PAUSE = 0.5  # secondes entre deux pages : le site se fige parfois quand on lit beaucoup de mois à la suite
LOGIN = "Login.aspx"
ENERGY = "Site_Energie.aspx"
FIELD = "ctl00$PHZonePrincipale$"

_INPUT = re.compile(r"<input\b[^>]*>", re.I)
_MONTH = re.compile(r'<option\b[^>]*value="01/(\d\d)/(\d{4})"')
_ROW = re.compile(r'<td class="TableauEnergieLabel">\s*(\d\d)/(\d\d)/(\d{4})(?:\s+(\d\d:\d\d)(?::\d\d)?)?\s*</td>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_PRM = re.compile(r"Mon PRM\D{0,40}?(\d{14})")


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag, re.I)
    return unescape(m[1]) if m else None


def parse_months(html: str) -> list[tuple[int, int]]:
    """Mois proposés par la page, du plus ancien au plus récent."""
    return sorted({(int(y), int(m)) for m, y in _MONTH.findall(html)})


def parse_rows(html: str) -> dict[str, tuple[str | None, list[float]]]:
    """Jour ISO → (heure, valeurs des colonnes)."""
    out = {}
    for d, m, y, hour, rest in _ROW.findall(html):
        values = []
        for cell in _CELL.findall(rest):
            text = re.sub(r"[^\d,.-]", "", unescape(re.sub(r"<[^>]+>", "", cell))).replace(",", ".")
            try:
                values.append(float(text))
            except ValueError:
                continue
        if values:
            out[f"{y}-{m}-{d}"] = (hour or None, values)
    return out


def parse_prm(html: str) -> str | None:
    m = _PRM.search(re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))))
    return m[1] if m else None


class SicaePortal:
    """À utiliser avec une session aiohttp à elle (cookies), une instance par lecture."""

    def __init__(self, session: aiohttp.ClientSession, user: str, password: str) -> None:
        self._session = session
        self._user = user
        self._password = password

    async def _request(self, page: str, params: dict[str, str] | None = None, form: dict[str, str] | None = None) -> str:
        if page not in (LOGIN, ENERGY) or (form is not None and page != LOGIN):
            raise SicaeError(f"Appel non autorisé : {page}")
        if page == ENERGY:
            await asyncio.sleep(PAUSE)
        try:
            async with self._session.request(
                "POST" if form else "GET", BASE_URL + page, params=params, data=form, timeout=TIMEOUT, allow_redirects=not form
            ) as res:
                if form:
                    # Connexion acceptée = redirection ; refusée = la page de connexion revient.
                    if res.status != 302:
                        raise SicaeAuthError("Suivi de consommation : connexion refusée")
                    return ""
                html = await res.text()
                if res.status != 200:
                    raise SicaeError(f"Suivi de consommation : HTTP {res.status}")
                if page == ENERGY and LOGIN.lower() in res.url.path.lower():
                    raise SicaeAuthError("Suivi de consommation : connexion refusée")
                return html
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SicaeError(f"Suivi de consommation : {type(err).__name__}") from err

    async def login(self) -> None:
        back = {"ReturnUrl": "/sc/Site.aspx"}
        html = await self._request(LOGIN, back)
        form = {
            name: _attr(tag, "value") or ""
            for tag in _INPUT.findall(html)
            if (_attr(tag, "type") or "").lower() == "hidden" and (name := _attr(tag, "name"))
        }
        form |= {
            f"{FIELD}TextBoxIdentifiant": self._user,
            f"{FIELD}TextBoxMotDePasse": self._password,
            f"{FIELD}HiddenResolution": "1920x1080",
            f"{FIELD}ButtonConnexion": "Connexion",
        }
        await self._request(LOGIN, back, form)

    async def logout(self) -> None:
        try:
            await self._request(LOGIN)  # le lien « Déconnexion » du site
        except SicaeError:
            pass

    async def latest(self) -> tuple[str | None, list[tuple[int, int]]]:
        """Point de livraison affiché et mois disponibles."""
        html = await self._request(ENERGY, {"Affichage": "ConsoJour"})
        return parse_prm(html), parse_months(html)

    async def month(self, year: int, month: int) -> dict[str, dict]:
        """Jour ISO → {kwh, kw, a} (kWh du jour, puissance maximum et son heure)."""
        when = {"Annee": str(year), "Mois": str(month)}
        out: dict[str, dict] = {}
        for day, (_, values) in parse_rows(await self._request(ENERGY, {"Affichage": "ConsoJour", **when})).items():
            out.setdefault(day, {})["kwh"] = round(sum(values), 3)
        for day, (hour, values) in parse_rows(await self._request(ENERGY, {"Affichage": "MesureMax", **when})).items():
            out.setdefault(day, {}).update(kw=max(values), a=hour)
        return out
