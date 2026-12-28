"""Lecture périodique de l'espace client et historique dans les statistiques de Home Assistant."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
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
from .portal import SicaePortal

_LOGGER = logging.getLogger(__name__)
PORTAL_TRIES = 6
PORTAL_RETRY_SECONDS = 60

type SicaeConfigEntry = ConfigEntry[SicaeCoordinator]


class SicaeCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Données par point de livraison (PRM)."""

    config_entry: SicaeConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SicaeConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=UPDATE_INTERVAL)
        self.client = SicaeClient(
            async_create_clientsession(hass), entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
        # Jours lus sur le portail « Suivi de consommation », gardés sur disque : {prm: {jour ISO: {kwh, kw, a}}}
        self._store: Store[dict[str, dict[str, dict[str, Any]]]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._days: dict[str, dict[str, dict[str, Any]]] | None = None
        self._contracts: dict[str, dict[str, Any]] = {}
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
            self._days = await self._store.async_load() or {}
        # À part : la première lecture (tous les mois) est longue, et une panne du portail ne doit rien bloquer.
        self.config_entry.async_create_background_task(self.hass, self._async_read_portal(), f"{DOMAIN}_portail")
        return self._build()

    def _build(self) -> dict[str, dict[str, Any]]:
        out = {}
        for prm, contract in self._contracts.items():
            out[prm] = self._prepare(contract, self._days.get(prm, {}))
            self._import_history(prm, out[prm])
        return out

    async def _async_read_portal(self) -> None:
        """Quand le site se fige, garde les mois déjà lus et reprend un peu plus tard avec une nouvelle session."""
        for attempt in range(PORTAL_TRIES):
            if attempt:
                await asyncio.sleep(PORTAL_RETRY_SECONDS)
            try:
                async with self._lock:
                    await self._async_read_portal_months()
                return
            except SicaeAuthError as err:
                _LOGGER.warning("Consommation par jour non lue : %s", err)
                return
            except SicaeError as err:
                _LOGGER.info("Lecture par jour interrompue (essai %s) : %s", attempt + 1, err)
        _LOGGER.warning("Consommation par jour incomplète, suite à la prochaine lecture")

    async def _async_read_portal_months(self) -> None:
        """Lit les mois à partir du dernier connu (tous la première fois)."""
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        portal = SicaePortal(session, self.config_entry.data[CONF_USERNAME], self.config_entry.data[CONF_PASSWORD])
        changed = False
        try:
            await portal.login()
            prm, months = await portal.latest()
            if prm in self._contracts:
                known = self._days.setdefault(prm, {})
                last = max(known, default="0000-00")[:7]
                for year, month in months:
                    if f"{year}-{month:02d}" < last:
                        continue
                    for day, values in (await portal.month(year, month)).items():
                        if known.get(day) != values:
                            known[day] = values
                            changed = True
            await portal.logout()
        finally:
            session.detach()
            if changed:
                await self._store.async_save(self._days)
                self.async_set_updated_data(self._build())

    def _prepare(self, contract: dict[str, Any], days: dict[str, dict[str, Any]]) -> dict[str, Any]:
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
            "price": year_cost / year_kwh if year_cost and year_kwh else None,
            "readings_table": calc.readings_table(contract["releves"], consumption),
            "invoices_table": calc.invoices_table(invoices),
            "overview": calc.overview(daily_kwh, daily_cost, days, consumption, dt_util.now().date()),
        }

    def _import_history(self, prm: str, data: dict[str, Any]) -> None:
        """Tout l'historique est réécrit à chaque lecture : une estimation corrigée se corrige aussi ici."""
        if "recorder" not in self.hass.config.components:
            return
        for kind, name, unit, unit_class, daily in (
            ("consommation", "SICAE consommation", UnitOfEnergy.KILO_WATT_HOUR, "energy", data["daily_kwh"]),
            ("cout", "SICAE coût TTC", CURRENCY_EURO, None, data["daily_cost"]),
        ):
            if not daily:
                continue
            total = 0.0
            rows = []
            for d in sorted(daily):
                total += daily[d]
                rows.append(StatisticData(start=_midnight(d), state=round(daily[d], 4), sum=round(total, 4)))
            async_add_external_statistics(
                self.hass,
                StatisticMetaData(
                    source=DOMAIN,
                    statistic_id=f"{DOMAIN}:{kind}_{''.join(c for c in prm.lower() if c.isalnum())}",
                    name=name,
                    unit_of_measurement=unit,
                    unit_class=unit_class,
                    has_sum=True,
                    mean_type=StatisticMeanType.NONE,
                ),
                rows,
            )


def _midnight(d: date) -> datetime:
    return datetime.combine(d, time(), tzinfo=dt_util.get_default_time_zone())
