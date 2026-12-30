"""Portail « Suivi de consommation » (Linky) de SICAE-ELY : kWh, index et puissance maximum de chaque jour, courbe de charge.

Lecture seule : seules la page de connexion et Site_Energie.aspx sont appelées. Site_Linky.aspx, qui a des boutons
modifiant le compteur (mode TIC, courbe de charge), ne doit jamais être appelée.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone, tzinfo
from html import unescape
import re

import aiohttp

from .api import SicaeAuthError, SicaeError

BASE_URL = "https://espaceclient.sicae-ely.fr/sc/"
TIMEOUT = aiohttp.ClientTimeout(total=20)
PAUSE = 0.5  # secondes entre deux pages : le site se fige parfois quand on lit beaucoup de mois à la suite
LOGIN = "Login.aspx"
ENERGY = "Site_Energie.aspx"
ENERGY_DAY = "ConsoJour"
PEAK = "MesureMax"
INDEX = "IndexJour"
CURVE = "CourbeMois"
VIEWS = (ENERGY_DAY, PEAK, CURVE, INDEX)
SCALE = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0, "w": 0.001, "kw": 1.0, "mw": 1000.0}
FIELD = "ctl00$PHZonePrincipale$"

_INPUT = re.compile(r"<input\b[^>]*>", re.I)
_MONTH = re.compile(r'<option\b[^>]*value="01/(\d\d)/(\d{4})"')
_ROW = re.compile(r'<td class="TableauEnergieLabel">\s*(\d\d)/(\d\d)/(\d{4})(?:\s+(\d\d:\d\d)(?::\d\d)?)?\s*</td>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_PRM = re.compile(r"Mon PRM\D{0,40}?(\d{14})")


_UNIT = re.compile(r"<th\b[^>]*>[^<]*\(en\s+([kM]?Wh?)\)", re.I)
_OFFSET = re.compile(r"<th\b[^>]*>\s*H\s*\+\s*(\d+)\s*'")


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag, re.I)
    return unescape(m[1]) if m else None


def _number(cell: str) -> float | None:
    text = re.sub(r"[^\d,.-]", "", unescape(re.sub(r"<[^>]+>", "", cell))).replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_months(html: str) -> list[tuple[int, int]]:
    """Mois proposés par la page, du plus ancien au plus récent."""
    return sorted({(int(y), int(m)) for m, y in _MONTH.findall(html)})


def parse_rows(html: str) -> dict[str, tuple[str | None, list[float]]]:
    """Jour ISO → (heure, valeurs des colonnes)."""
    out = {}
    for d, m, y, hour, rest in _ROW.findall(html):
        values = [v for cell in _CELL.findall(rest) if (v := _number(cell)) is not None]
        if values:
            out[f"{y}-{m}-{d}"] = (hour or None, values)
    return out


def parse_scale(html: str) -> float:
    """Facteur vers kWh ou kW : le site passe tout un mois en MWh dès qu'un seul jour est très grand."""
    m = _UNIT.search(unescape(html))
    return SCALE[m[1].lower()] if m else 1.0


def parse_days(view: str, html: str) -> dict[str, dict]:
    """Jour ISO → {kwh}, {kw, a} (puissance maximum et son heure) ou {idx} (index du compteur)."""
    scale = parse_scale(html)
    out: dict[str, dict] = {}
    for day, (hour, values) in parse_rows(html).items():
        if view == ENERGY_DAY:
            out[day] = {"kwh": round(sum(values) * scale, 3)}
        elif view == PEAK:
            out[day] = {"kw": round(max(values) * scale, 3), "a": hour}
        else:
            out[day] = {"idx": sum(values)}
    return out


def parse_curve(html: str, tz: tzinfo) -> dict[str, float]:
    """Début de chaque demi-heure (secondes UTC, en texte pour le JSON) → puissance moyenne en W.

    Une ligne du tableau par heure, une colonne par mesure (H + 0', H + 30'). Le site note la fin de la mesure, à
    l'heure de Paris, et met 0 quand elle manque : ces points sont ignorés. Le graphique n'est pas lu, car le site ne
    l'envoie qu'aux navigateurs. La nuit du passage à l'heure d'hiver, la même heure revient sur deux lignes.
    """
    offsets = [int(m) for m in _OFFSET.findall(unescape(html))]
    if not offsets:
        return {}
    step = 60 // len(offsets)
    scale = parse_scale(html) * 1000
    seen: set[str] = set()
    slots: dict[int, list[float]] = {}
    for d, m, y, hour, rest in _ROW.findall(html):
        when = f"{y}-{m}-{d} {hour or '00:00'}"
        row = datetime.fromisoformat(when).replace(tzinfo=tz, fold=int(when in seen)).astimezone(timezone.utc)
        seen.add(when)
        for offset, cell in zip(offsets, _CELL.findall(rest)):
            if value := _number(cell):
                start = int((row + timedelta(minutes=offset - step)).timestamp())
                slots.setdefault(start - start % 1800, []).append(value)
    return {str(start): round(sum(v) / len(v) * scale, 1) for start, v in slots.items()}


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

    async def page(self, view: str, month: tuple[int, int] | None = None) -> str:
        """Une vue du site, pour un mois donné ou le plus récent."""
        params = {"Affichage": view}
        if view == INDEX:
            params["IndexesSepares"] = "true"
        if month:
            params |= {"Annee": str(month[0]), "Mois": str(month[1])}
        return await self._request(ENERGY, params)
