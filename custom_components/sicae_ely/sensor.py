"""Capteurs SICAE-ELY."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import CURRENCY_EURO, PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import calc
from .const import DOMAIN
from .coordinator import SicaeConfigEntry, SicaeCoordinator


@dataclass(frozen=True, kw_only=True)
class SicaeSensorDescription(SensorEntityDescription):
    value: Callable[[dict[str, Any]], Any]
    attributes: Callable[[dict[str, Any]], dict[str, Any] | None] = lambda d: None


def _index(d: dict[str, Any]) -> float | None:
    reading = d["last_reading"]
    return sum(i.get("valeur") or 0 for i in reading["index"]) if reading else None


def _index_attributes(d: dict[str, Any]) -> dict[str, Any] | None:
    reading = d["last_reading"]
    if not reading:
        return None
    return {
        "date_releve": calc.day(reading["dateReleve"]),
        "type_releve": reading.get("libelleType"),
        **{f"index_{i['libelle'].lower().replace(' ', '_')}": i.get("valeur") for i in reading["index"]},
    }


def _payment(d: dict[str, Any]) -> dict[str, Any] | None:
    return calc.next_payment(d["contract"], dt_util.now().date())


def _payment_date(d: dict[str, Any]) -> date | None:
    payment = _payment(d)
    return calc.day(payment["datePrelevement"]) if payment else None


def _schedule(d: dict[str, Any]) -> dict[str, Any]:
    items = (d["contract"].get("mensualisation") or {}).get("echeances") or []
    return {
        "echeances": [
            {"date": e["datePrelevement"][:10], "montant": e.get("montant"), "statut": e.get("statut")}
            for e in items
            if e.get("datePrelevement")
        ]
    }


def _invoice_attributes(d: dict[str, Any]) -> dict[str, Any] | None:
    invoice = d["last_invoice"]
    if not invoice:
        return None
    return {
        "numero": invoice.get("numeroFacture"),
        "date": calc.day(invoice["dateFacture"]),
        "type": invoice.get("typeFacture"),
        "montant_ht": invoice.get("montantHT"),
        "acomptes_deja_payes": invoice.get("montantAcompte"),
    }


EURO = {"device_class": SensorDeviceClass.MONETARY, "native_unit_of_measurement": CURRENCY_EURO, "suggested_display_precision": 2}
KWH = {"device_class": SensorDeviceClass.ENERGY, "native_unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR, "suggested_display_precision": 0}


def _o(key: str) -> Callable[[dict[str, Any]], Any]:
    return lambda d: d["overview"].get(key)


def _on(key: str, **others: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Date du capteur : « jour » pour les calculs, « le » pour l'affichage."""
    return lambda d: {
        "jour": d["overview"].get(key),
        "le": calc.french(d["overview"].get(key)),
        **{name: d["overview"].get(k) for name, k in others.items()},
    }



def _fresh(key: str) -> Callable[[dict[str, Any]], Any]:
    """Valeur du moment : rien si le site n'a plus publié de jour depuis une semaine."""
    return lambda d: d["overview"].get(key) if d["fresh"] else None


def _estimate(kwh: Callable[[dict[str, Any]], float | None]) -> Callable[[dict[str, Any]], float | None]:
    """Coût au prix moyen des dernières factures, abonnement compris."""

    def cost(d: dict[str, Any]) -> float | None:
        used = kwh(d)
        return round(used * d["price"], 2) if used is not None and d["price"] else None

    return cost


def _used_power(d: dict[str, Any]) -> float | None:
    peak, limit = (d["today"] or {}).get("kw"), calc.power_kva(d["contract"].get("tarif"))
    return round(peak / limit * 100, 1) if peak is not None and limit else None


def _day_kwh(d: dict[str, Any]) -> float | None:
    return (d["today"] or {}).get("kwh")


WATT = {"device_class": SensorDeviceClass.POWER, "native_unit_of_measurement": UnitOfPower.WATT, "suggested_display_precision": 0}
PERCENT = {"native_unit_of_measurement": PERCENTAGE, "suggested_display_precision": 0}
KWH1 = {**KWH, "suggested_display_precision": 1}

SENSORS = (
    SicaeSensorDescription(
        key="index", state_class=SensorStateClass.TOTAL_INCREASING, value=_index, attributes=_index_attributes, **KWH
    ),
    SicaeSensorDescription(
        key="derniere_consommation",
        value=lambda d: d["last_period"] and d["last_period"]["kwh"],
        attributes=lambda d: d["last_period"]
        and {
            "du": d["last_period"]["start"],
            "au": d["last_period"]["end"],
            "moyenne_par_jour": round(
                d["last_period"]["kwh"] / max((d["last_period"]["end"] - d["last_period"]["start"]).days, 1), 1
            ),
        },
        **KWH,
    ),
    SicaeSensorDescription(
        key="consommation_jour",
        value=lambda d: (d["today"] or {}).get("kwh"),
        attributes=lambda d: {"jour": d["last_day"]} if d["today"] else None,
        **{**KWH, "suggested_display_precision": 1},
    ),
    SicaeSensorDescription(
        key="puissance_max",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value=lambda d: (d["today"] or {}).get("kw"),
        attributes=lambda d: {"jour": d["last_day"], "heure": d["today"].get("a")} if d["today"] else None,
    ),
    SicaeSensorDescription(
        key="dernier_jour_publie",
        device_class=SensorDeviceClass.DATE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda d: d["last_day"],
    ),
    SicaeSensorDescription(key="consommation_annuelle", value=lambda d: d["year_kwh"], **KWH),
    SicaeSensorDescription(
        key="prix_moyen",
        value=lambda d: d["price"],
        native_unit_of_measurement=f"{CURRENCY_EURO}/{UnitOfEnergy.KILO_WATT_HOUR}",
        suggested_display_precision=4,
    ),
    SicaeSensorDescription(
        key="derniere_facture",
        value=lambda d: d["last_invoice"] and d["last_invoice"].get("montantTTC"),
        attributes=_invoice_attributes,
        **EURO,
    ),
    SicaeSensorDescription(key="solde", value=lambda d: d["contract"].get("solde"), **EURO),
    SicaeSensorDescription(key="factures_a_regler", value=lambda d: d["to_pay"], **EURO),
    SicaeSensorDescription(
        key="prochaine_echeance",
        value=lambda d: (_payment(d) or {}).get("montant"),
        attributes=_schedule,
        **EURO,
    ),
    SicaeSensorDescription(key="date_prochaine_echeance", device_class=SensorDeviceClass.DATE, value=_payment_date),
    SicaeSensorDescription(
        key="date_prochaine_releve",
        device_class=SensorDeviceClass.DATE,
        value=lambda d: calc.day(d["contract"].get("dateProchaineReleve")),
    ),
    SicaeSensorDescription(
        key="date_prochaine_facture",
        device_class=SensorDeviceClass.DATE,
        value=lambda d: calc.day(d["contract"].get("dateProchaineFacture")),
    ),
    SicaeSensorDescription(
        key="tarif", entity_category=EntityCategory.DIAGNOSTIC, value=lambda d: d["contract"].get("tarif")
    ),
    SicaeSensorDescription(
        key="puissance_souscrite",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement="kVA",
        value=lambda d: calc.power_kva(d["contract"].get("tarif")),
    ),
    SicaeSensorDescription(key="jour_record", value=_o("record"), attributes=_on("record_day"), **KWH1),
    SicaeSensorDescription(
        key="puissance_record",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value=_o("peak"),
        attributes=_on("peak_day", heure="peak_hour"),
    ),
    SicaeSensorDescription(
        key="dernier_jour_detaille", value=_o("detail"), attributes=_on("detail_day", puissance_max="detail_kw"), **KWH1
    ),
    SicaeSensorDescription(
        key="moyenne_jour_mesure",
        value=_o("average_real"),
        attributes=_on("real_first", jours_mesures="real_count"),
        **KWH1,
    ),
    SicaeSensorDescription(key="moyenne_jour", value=_o("quarter_average"), **KWH1),
    SicaeSensorDescription(key="annee_en_cours", value=_o("year"), attributes=_on("known_until"), **KWH),
    SicaeSensorDescription(
        key="trimestre_compare",
        value=_o("quarter_versus"),
        attributes=lambda d: {"an_dernier_kwh": d["overview"].get("quarter_before")},
        **PERCENT,
    ),
    SicaeSensorDescription(
        key="annee_comparee",
        value=_o("year_versus"),
        attributes=lambda d: {"an_dernier_kwh": d["overview"].get("year_before")},
        **PERCENT,
    ),
    SicaeSensorDescription(key="prevision_annee", value=_o("forecast"), **KWH),
    SicaeSensorDescription(key="cout_trimestre", value=_o("quarter_cost"), **EURO),
    SicaeSensorDescription(key="cout_annee", value=_o("year_cost"), attributes=_on("billed_until"), **EURO),
    SicaeSensorDescription(key="cout_12_mois", value=_o("rolling_cost"), attributes=_on("billed_until"), **EURO),
    SicaeSensorDescription(
        key="index_debut", value=lambda d: d["readings_table"][0]["index_debut"] if d["readings_table"] else None, **KWH
    ),
    SicaeSensorDescription(
        key="nature_releve", value=lambda d: d["readings_table"][0]["nature"] if d["readings_table"] else None
    ),
    SicaeSensorDescription(
        key="index_jour",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=_o("index"),
        attributes=_on("index_day"),
        **KWH,
    ),
    SicaeSensorDescription(key="mois_en_cours", value=_fresh("month"), attributes=_on("known_until"), **KWH1),
    SicaeSensorDescription(
        key="mois_compare",
        value=_fresh("month_versus"),
        attributes=lambda d: {"an_dernier_kwh": d["overview"].get("month_before")},
        **PERCENT,
    ),
    SicaeSensorDescription(key="sept_jours", value=_fresh("week"), attributes=_on("known_until"), **KWH1),
    SicaeSensorDescription(
        key="sept_jours_compares",
        value=_fresh("week_versus"),
        attributes=lambda d: {"semaine_avant_kwh": d["overview"].get("week_before")},
        **PERCENT,
    ),
    SicaeSensorDescription(key="cout_estime_jour", value=_estimate(_day_kwh), attributes=_on("known_until"), **EURO),
    SicaeSensorDescription(
        key="cout_estime_mois", value=_estimate(_fresh("month")), attributes=_on("known_until"), **EURO
    ),
    SicaeSensorDescription(key="puissance_utilisee", value=_used_power, **PERCENT),
    SicaeSensorDescription(
        key="puissance_moyenne",
        value=_o("load_mean"),
        attributes=lambda d: {"jour": d["last_day"], "demi_heures": d["overview"].get("load_table", [])},
        **WATT,
    ),
    SicaeSensorDescription(
        key="puissance_mini",
        value=_o("load_min"),
        attributes=lambda d: {"heure": d["overview"].get("load_min_hour")},
        **WATT,
    ),
    SicaeSensorDescription(
        key="demi_heure_max",
        value=_o("load_max"),
        attributes=lambda d: {"heure": d["overview"].get("load_max_hour")},
        **WATT,
    ),
    SicaeSensorDescription(
        key="heure_chargee",
        value=_o("busy_hour"),
        attributes=lambda d: {
            "energie_kwh": d["overview"].get("busy_kwh"), "journee_type": d["overview"].get("typical", [])
        },
    ),
    SicaeSensorDescription(
        key="releves",
        native_unit_of_measurement="relevés",
        value=lambda d: len(d["readings_table"]),
        attributes=lambda d: {
            "releves": d["readings_table"],
            "jours": d["overview"].get("day_table", []),
            "mois": d["overview"].get("months", []),
            "annees": d["overview"].get("years", []),
            "saisons": d["overview"].get("seasons", []),
        },
    ),
    SicaeSensorDescription(
        key="factures",
        native_unit_of_measurement="factures",
        value=lambda d: len(d["invoices_table"]),
        attributes=lambda d: {"factures": d["invoices_table"]},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SicaeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(SicaeSensor(coordinator, prm, description) for prm in coordinator.data for description in SENSORS)


class SicaeSensor(CoordinatorEntity[SicaeCoordinator], SensorEntity):
    _attr_has_entity_name = True
    # Longs tableaux pour le tableau de bord : inutile de les recopier dans l'historique.
    _unrecorded_attributes = frozenset({"releves", "jours", "mois", "annees", "saisons", "factures", "echeances", "demi_heures", "journee_type"})
    entity_description: SicaeSensorDescription

    def __init__(self, coordinator: SicaeCoordinator, prm: str, description: SicaeSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._prm = prm
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{prm}_{description.key}"
        pds = coordinator.data[prm]["contract"].get("pds") or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, prm)},
            name="Sica Électricité",
            manufacturer="SICAE-ELY",
            model="Compteur Linky" if pds.get("linky") else "Compteur électrique",
            serial_number=pds.get("numeroCompteur"),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://espaceclient.sicae-ely.fr/ael/",
        )

    @property
    def available(self) -> bool:
        return super().available and self._prm in self.coordinator.data

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator.data[self._prm])

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.entity_description.attributes(self.coordinator.data[self._prm])
