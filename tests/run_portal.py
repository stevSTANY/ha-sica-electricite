"""Lit le vrai site avec le code de l'intégration (sans Home Assistant). SU / SP = identifiants."""
import asyncio, importlib, os, sys, time, types
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo
root = Path(__file__).parents[1] / "custom_components" / "sicae_ely"
pkg = types.ModuleType("sicae_ely"); pkg.__path__ = [str(root)]; sys.modules["sicae_ely"] = pkg
api, portal, calc = (importlib.import_module(f"sicae_ely.{m}") for m in ("api", "portal", "calc"))
import aiohttp

async def main():
    u, p = os.environ["SU"], os.environ["SP"]; t = time.time()
    async with aiohttp.ClientSession() as a, aiohttp.ClientSession() as b:
        async def days():
            s = portal.SicaePortal(b, u, p); await s.login()
            try:
                html = await s.page("ConsoJour"); prm, months, out = portal.parse_prm(html), portal.parse_months(html), {}
                for month in months[-3:]:  # le site se fige après une vingtaine de pages
                    for view in portal.VIEWS:
                        html = await s.page(view, month)
                        if view == portal.CURVE: print(month, len(portal.parse_curve(html, ZoneInfo("Europe/Paris"))), "demi-heures"); continue
                        for k, v in portal.parse_days(view, html).items(): out.setdefault(k, {}).update(v)
                return prm, months, out
            finally: await s.logout()
        contracts = await api.SicaeClient(a, u, p).fetch()  # jamais en parallèle : le site bloque
        prm, months, d = await days()
    print(f"{time.time()-t:.0f} s", "PRM ok", prm == contracts[0]["referencePRM"], months[0], months[-1], len(months), "mois")
    real = {date.fromisoformat(k): v["kwh"] for k, v in d.items() if "kwh" in v}
    print(len(real), "jours", min(real), max(real), "kWh", round(sum(real.values())), "max kW", max((v.get("kw", 0), k, v.get("a")) for k, v in d.items()))
    per = calc.periods(contracts[0]["releves"]); mix = calc.blend(per, real)
    print("total releves", sum(x["kwh"] for x in per), "total melange", round(sum(mix.values()), 1), "min jour", min(mix.values()))
    for x in per:
        n = [k for k in real if x["start"] <= k < x["end"]]
        if n: print(x["start"], x["end"], x["kwh"], "jours reels", len(n), "/", (x["end"] - x["start"]).days, "somme reelle", round(sum(real[k] for k in n), 1))
    print("annee", round(calc.last_year(mix)))
asyncio.run(main())
