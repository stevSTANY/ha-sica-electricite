"""Lecture périodique de l'espace client et historique dans les statistiques de Home Assistant."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta, tzinfo
import logging
from typing import Any

from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, CURRENCY_EURO, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import calc
from .api import SicaeAuthError, SicaeClient, SicaeError
from .const import DOMAIN, UPDATE_INTERVAL
from .portal import CURVE, INDEX, VIEWS, SicaePortal, parse_curve, parse_days, parse_months, parse_prm

_LOGGER = logging.getLogger(__name__)
PORTAL_TRIES = 6  # échecs de suite avant d'attendre la prochaine lecture
PORTAL_RETRY_SECONDS = 60  # puis 4, 9, 16 et 25 minutes
# Le site fige une session après une vingtaine de pages, et le compte entier après une centaine. L'historique est donc
# lu en plusieurs fois : au plus 60 pages par lecture, la suite à la lecture suivante.
PAGES_PER_SESSION = 12
SESSIONS_MAX = 5
SESSION_PAUSE_SECONDS = 10

type SicaeConfigEntry = ConfigEntry[SicaeCoordinator]


def stores(hass: HomeAssistant, entry_id: str) -> tuple[Store, Store]:
    """Fichiers gardés : les jours {prm: {jour ISO: {kwh, kw, a, idx}}}, puis {prm: {fait: [vue:mois], courbe: {début: W}}}."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}"), Store(hass, 1, f"{DOMAIN}.{entry_id}.courbe")


class SicaeCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Données par point de livraison (PRM)."""

    config_entry: SicaeConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SicaeConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.client = SicaeClient(
            async_create_clientsession(hass), entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
        self._store, self._curve_store = stores(hass, entry.entry_id)
        self._days: dict[str, dict[str, dict[str, Any]]] | None = None
        self._curves: dict[str, dict[str, Any]] = {}
        self._contracts: dict[str, dict[str, Any]] = {}
        self._portal_prm: str | None = None
        self._changed = False
        self._empty_indexes = 0
        self._tz: tzinfo = dt_util.UTC
        self._imported: dict[str, list[StatisticData]] = {}
        # Le site reste bloqué si les deux portails se connectent en même temps avec le même compte.
        self._lock = asyncio.Lock()

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            async with self._lock:
                contracts = await self.client.fetch()
        except SicaeAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SicaeError as err:
            raise UpdateFailed(str(err)) from err
        self._contracts = {
            c.get("referencePRM") or c["reference"]: c for c in contracts if not c.get("resilie")
        }
        if self._days is None:
            self._tz = await dt_util.async_get_time_zone("Europe/Paris") or dt_util.get_default_time_zone()
            self._curves = await self._curve_store.async_load() or {}
            self._days = await self._store.async_load() or {}
        # À part : la première lecture (tous les mois) est longue, et une panne du portail ne doit rien bloquer.
        self.config_entry.async_create_background_task(self.hass, self._async_read_portal(), f"{DOMAIN}_portail")
        return self._build()

    def _build(self) -> dict[str, dict[str, Any]]:
        out = {}
        for prm, contract in self._contracts.items():
            out[prm] = self._prepare(contract, self._days.get(prm, {}), self._curves.get(prm, {}).get("courbe", {}))
            self._import_history(prm, out[prm])
        return out

    async def _async_read_portal(self) -> None:
        """Quand le site se fige, garde les mois déjà lus et reprend un peu plus tard avec une nouvelle session."""
        failures = sessions = 0
        self._empty_indexes = 0
        months: dict[str, list[tuple[int, int]]] = {}  # vues déjà ouvertes pendant cette lecture
        while sessions < SESSIONS_MAX:
            try:
                async with self._lock:
                    if await self._async_read_portal_pages(months):
                        return
                failures = 0
                sessions += 1
                await asyncio.sleep(SESSION_PAUSE_SECONDS)
            except SicaeAuthError as err:
                _LOGGER.warning("Consommation par jour non lue : %s", err)
                return
            except SicaeError as err:
                failures += 1
                _LOGGER.info("Lecture par jour interrompue (échec %s) : %s", failures, err)
                if failures == PORTAL_TRIES:
                    break
                await asyncio.sleep(PORTAL_RETRY_SECONDS * failures**2)
        else:
            _LOGGER.debug("Suite de l'historique à la prochaine lecture")
            return
        _LOGGER.warning("Le suivi de consommation ne répond pas, nouvel essai à la prochaine lecture")

    async def _async_read_portal_pages(self, months: dict[str, list[tuple[int, int]]]) -> bool:
        """Une session sur le portail. Vrai quand tout est lu."""
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        portal = SicaePortal(session, self.config_entry.data[CONF_USERNAME], self.config_entry.data[CONF_PASSWORD])
        self._changed = False
        try:
            await portal.login()
            finished = await self._async_read_pages(portal, months)
            await portal.logout()
            return finished
        finally:
            session.detach()
            if self._changed:
                await self._store.async_save(self._days)
                await self._curve_store.async_save(self._curves)
                self.async_set_updated_data(self._build())

    async def _async_read_pages(self, portal: SicaePortal, months: dict[str, list[tuple[int, int]]]) -> bool:
        """Lit au plus PAGES_PER_SESSION pages : le mois récent de chaque vue, puis les anciens. Vrai quand tout est lu."""
        pages = 0
        for view in VIEWS:
            if view in months:
                continue
            html = await portal.page(view)
            pages += 1
            prm = parse_prm(html)
            if prm not in self._contracts:
                # Vue absente de ce compte, ou autre point de livraison : les autres vues restent utiles.
                months[view] = []
                continue
            self._changed |= self._keep(prm, view, html)
            months[view] = parse_months(html)
            self._portal_prm = prm
        if (prm := self._portal_prm) is None:
            return True
        # Un mois est définitif une dizaine de jours après sa fin ; d'ici là, il est relu.
        settled = (dt_util.now().date() - timedelta(days=10)).strftime("%Y-%m")
        done = self._curves[prm]["fait"]
        # Du plus récent au plus ancien, toutes les vues d'un mois ensemble.
        for month, view in sorted(
            ((m, v) for v in VIEWS for m in months[v][:-1]), key=lambda x: (x[0], -VIEWS.index(x[1])), reverse=True
        ):
            name = f"{month[0]}-{month[1]:02d}"
            key = f"{view}:{name}"
            if key in done or key in months:
                continue
            # Le site ne garde pas l'index d'avant le compteur actuel : inutile de lire tous les mois vides.
            if view == INDEX and self._empty_indexes == 2:
                done.append(key)
                self._changed = True
                continue
            if pages >= PAGES_PER_SESSION:
                return False
            html = await portal.page(view, month)
            pages += 1
            self._changed |= self._keep(prm, view, html)
            if view == INDEX:
                self._empty_indexes = 0 if parse_days(view, html) else self._empty_indexes + 1
            # Un mois de courbe proposé par le site a toujours des mesures : vide, la page était incomplète.
            if name < settled and (view != CURVE or parse_curve(html, self._tz)):
                done.append(key)
                self._changed = True
            else:
                months[key] = []
        return True

    def _keep(self, prm: str, view: str, html: str) -> bool:
        """Garde les mesures d'une page. Vrai si quelque chose a changé."""
        kept = self._curves.setdefault(prm, {"fait": [], "courbe": {}})
        if view == CURVE:
            new = parse_curve(html, self._tz)
            if all(kept["courbe"].get(k) == v for k, v in new.items()):
                return False
            kept["courbe"] |= new
            return True
        known = self._days.setdefault(prm, {})
        changed = False
        for day, values in parse_days(view, html).items():
            if any(known.get(day, {}).get(k) != v for k, v in values.items()):
                known[day] = known.get(day, {}) | values
                changed = True
        return changed

    def _prepare(
        self, contract: dict[str, Any], days: dict[str, dict[str, Any]], curve: dict[str, float]
    ) -> dict[str, Any]:
        days = calc.plausible(days, calc.power_kva(contract.get("tarif")))
        invoices = contract.get("factures") or []
        consumption = calc.periods(contract["releves"])
        costs = calc.invoice_costs(invoices, consumption)
        real = {date.fromisoformat(d): v["kwh"] for d, v in days.items() if "kwh" in v}
        daily_kwh = calc.blend(consumption, real)
        last_day = max(real, default=None)
        fresh = last_day is not None and last_day >= dt_util.now().date() - timedelta(days=7)
        daily_cost = calc.spread(costs, "cost")
        # Prix moyen : seulement les jours dont on connaît à la fois la consommation et le coût.
        common = {d: v for d, v in daily_cost.items() if d in daily_kwh}
        year_cost = calc.last_year(common)
        year_kwh = calc.last_year({d: daily_kwh[d] for d in common})
        price = year_cost / year_kwh if year_cost and year_kwh else None
        overview = calc.overview(daily_kwh, daily_cost, days, consumption, dt_util.now().date())
        if fresh:
            overview |= calc.load(curve, last_day, self._tz)
        readings = sorted(contract["releves"], key=lambda r: r["dateReleve"])
        return {
            "contract": contract,
            "last_reading": readings[-1] if readings else None,
            "last_period": consumption[-1] if consumption else None,
            "last_invoice": max(invoices, key=lambda i: i["dateFacture"]) if invoices else None,
            "last_day": last_day,
            # Le portail peut s'arrêter des mois : une vieille valeur ne doit pas passer pour celle d'hier.
            "today": days[last_day.isoformat()] if fresh else None,
            "to_pay": sum(i.get("montantARegler") or 0 for i in invoices),
            "daily_kwh": daily_kwh,
            "daily_cost": daily_cost,
            "year_kwh": calc.last_year(daily_kwh),
            "price": price,
            "hourly": {d: h for d, v in real.items() if (h := calc.hourly(d, v, curve, self._tz))},
            "readings_table": calc.readings_table(contract["releves"], consumption),
            "invoices_table": calc.invoices_table(invoices),
            "overview": overview,
            "fresh": fresh,
        }

    def _import_history(self, prm: str, data: dict[str, Any]) -> None:
        """Réécrit l'historique depuis la première valeur changée : une estimation corrigée se corrige aussi ici.

        Une ligne par heure les jours où la courbe de charge est connue, sinon une ligne par jour, à minuit.
        """
        if "recorder" not in self.hass.config.components:
            return
        for kind, name, unit, unit_class, daily, hourly in (
            ("consommation", "Sica consommation", UnitOfEnergy.KILO_WATT_HOUR, "energy", data["daily_kwh"], data["hourly"]),
            ("cout", "Sica coût TTC", CURRENCY_EURO, None, data["daily_cost"], {}),
        ):
            if not daily:
                continue
            total = 0.0
            rows = []
            for d in sorted(daily):
                hours = [(dt_util.utc_from_timestamp(start), kwh) for start, kwh in hourly.get(d, ())]
                for start, value in hours or [(_midnight(d), daily[d])]:
                    total += value
                    rows.append(StatisticData(start=start, state=round(value, 4), sum=round(total, 4)))
            statistic_id = f"{DOMAIN}:{kind}_{''.join(c for c in prm.lower() if c.isalnum())}"
            before = self._imported.get(statistic_id, [])
            same = next((n for n, (a, b) in enumerate(zip(before, rows)) if a != b), min(len(before), len(rows)))
            self._imported[statistic_id] = rows
            if same == len(rows):
                continue
            async_add_external_statistics(
                self.hass,
                StatisticMetaData(
                    source=DOMAIN,
                    statistic_id=statistic_id,
                    name=name,
                    unit_of_measurement=unit,
                    unit_class=unit_class,
                    has_sum=True,
                    mean_type=StatisticMeanType.NONE,
                ),
                rows[same:],
            )


def _midnight(d: date) -> datetime:
    return datetime.combine(d, time(), tzinfo=dt_util.get_default_time_zone())
