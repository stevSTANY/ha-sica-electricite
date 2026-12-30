"""Lecture complète avec un faux site : reprise après un blocage, statistiques par heure, rien relu pour rien."""
from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.sicae_ely import coordinator as coordinator_module
from custom_components.sicae_ely.api import SicaeClient, SicaeError
from custom_components.sicae_ely.const import DOMAIN
from custom_components.sicae_ely.portal import SicaePortal

TZ = ZoneInfo("Europe/Paris")
PRM = "00000000000000"
MONTHS = [(2026, m) for m in range(5, 13)]
TODAY = date(2026, 12, 30)


def page(view, month=None):
    y, m = month or MONTHS[-1]
    days = [d for n in range(31) if (d := date(y, m, 1) + timedelta(days=n)).month == m and d < TODAY]
    head = f"<p>Mon PRM : {PRM}</p>" + "".join(f'<option value="01/{b:02d}/{a}">' for a, b in MONTHS)
    if view == "CourbeMois":
        return head + "<th>Courbe (en W)</th><th>H + 0'</th><th>H + 30'</th>" + "".join(
            f'<tr><td class="TableauEnergieLabel">{d:%d/%m/%Y} {h:02d}:00</td><td>500,000</td><td>500,000</td></tr>'
            for d in days for h in range(24)
        )
    unit, value, hour = {
        "ConsoJour": ("(en kWh)", "12,000", ""), "MesureMax": ("(en kW)", "3,000", " 19:30:00"), "IndexJour": ("", "100", "")
    }[view]
    if view == "IndexJour" and m < 11:
        days = []
    return head + f"<th>x {unit}</th>" + "".join(
        f'<tr><td class="TableauEnergieLabel">{d:%d/%m/%Y}{hour}</td><td>{value}</td></tr>' for d in days
    )


CONTRACT = {
    "reference": "x", "referencePRM": PRM, "tarif": "Simple 6 KVA", "factures": [],
    "releves": [
        {"dateReleve": "2026-01-01T00:00:00", "index": [{"libelle": "Base", "valeur": 0, "conso": 0}]},
        {"dateReleve": "2026-11-01T00:00:00", "index": [{"libelle": "Base", "valeur": 3000, "conso": 3000}]},
    ],
}


@pytest.mark.freeze_time("2026-12-30 12:00:00+01:00")
async def test_read(recorder_mock, hass, hass_storage):
    await hass.config.async_set_time_zone("Europe/Paris")
    calls = []

    async def fake_page(self, view, month=None):
        calls.append((view, month))
        if len(calls) == 6:
            raise SicaeError("figé")
        return page(view, month)

    async def nothing(self):
        pass

    entry = MockConfigEntry(domain=DOMAIN, data={"username": "a", "password": "b"}, unique_id="a")
    entry.add_to_hass(hass)
    with (
        patch.object(SicaeClient, "fetch", return_value=[CONTRACT]),
        patch.object(SicaePortal, "login", nothing),
        patch.object(SicaePortal, "logout", nothing),
        patch.object(SicaePortal, "page", fake_page),
        patch.object(coordinator_module, "PORTAL_RETRY_SECONDS", 0),
        patch.object(coordinator_module, "SESSION_PAUSE_SECONDS", 0),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        # 4 vues récentes, 7 mois anciens pour chacune ; l'index s'arrête après deux mois vides ; un essai raté.
        assert calls[-1][1] == (2026, 5) and calls[7][1] == (2026, 11)
        assert len(calls) == 4 + 7 * 3 + 3 + 1
        calls.clear()
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert len(calls) == 4
    values = {k: hass.states.get(f"sensor.sica_electricite_{k}").state for k in ("this_month", "last_day_average_power", "last_day_index", "subscribed_power_used")}
    assert {k: float(v) for k, v in values.items()} == {
        "this_month": 348, "last_day_average_power": 500, "last_day_index": 100, "subscribed_power_used": 50
    }
    await async_wait_recording_done(hass)
    stat = f"{DOMAIN}:consommation_{PRM}"
    start = dt_util.as_utc(datetime(2026, 12, 24, tzinfo=TZ))
    rows = (await hass.async_add_executor_job(
        statistics_during_period, hass, start, start + timedelta(days=1), {stat}, "hour", None, {"state", "sum"}
    ))[stat]
    assert len(rows) == 24 and abs(sum(r["state"] for r in rows) - 12) < 0.001
    assert abs(rows[-1]["sum"] - rows[0]["sum"] - 11.5) < 0.001
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert not [k for k in hass_storage if k.startswith(DOMAIN)]
