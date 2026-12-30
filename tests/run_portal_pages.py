"""Pages du suivi de consommation et répartition par heure, sur des données inventées."""
import importlib, sys, types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
root = Path(__file__).parents[1] / "custom_components" / "sicae_ely"
pkg = types.ModuleType("sicae_ely"); pkg.__path__ = [str(root)]; sys.modules["sicae_ely"] = pkg
calc, portal = (importlib.import_module(f"sicae_ely.{m}") for m in ("calc", "portal"))
TZ = ZoneInfo("Europe/Paris")

def table(head, rows):
    cells = "".join(f'<tr><td class="TableauEnergieLabel">{d}</td>' + "".join(f"<td align='right'><span>{v}</span></td>" for v in vs) + "</tr>" for d, *vs in rows)
    return f'<table><tr><th class="x">Jour</th><th class="x">{head}</th></tr>{cells}</table>'

def curve(points, unit="W"):
    """Une ligne par heure ; 0 quand la mesure manque, comme sur le site."""
    rows = []
    for t, v in points:
        when, minute = f"{t[8:10]}/{t[5:7]}/{t[:4]} {t[11:13]}:00", t[14:16]
        if not rows or rows[-1][0] != when or minute == "00":
            rows.append([when, "0,000", "0,000"])
        rows[-1][1 if minute == "00" else 2] = f"{v:,.3f}".replace(",", " ").replace(".", ",")
    body = "".join(f'<tr><td class="TableauEnergieLabel">{d}</td><td><span>{a}</span></td><td><span>{b}</span></td><td></td></tr>' for d, a, b in rows)
    return f"<table><tr><th>Horaire</th><th>Courbe de charge (en {unit})</th></tr><tr><th>H</th><th>H + 0'</th><th>H + 30'</th></tr>{body}</table>"

day = portal.parse_days
assert day("ConsoJour", table("Consommation Base (en kWh)", [("01/12/2026", "17,622")])) == {"2026-12-01": {"kwh": 17.622}}
# Un mois affiché en MWh, avec le jour du changement de compteur.
feb = day("ConsoJour", table("Consommation Base (en MWh)", [("04/02/2025", "0,017"), ("05/02/2025", "12,292")]))
assert feb == {"2025-02-04": {"kwh": 17.0}, "2025-02-05": {"kwh": 12292.0}}
assert calc.plausible(feb, 6.0) == {"2025-02-04": {"kwh": 17.0}, "2025-02-05": {}}
assert day("IndexJour", table("Index Base Fournisseur", [("01/12/2026", "11 182"), ("02/12/2026", "-")])) == {"2026-12-01": {"idx": 11182.0}}
assert day("MesureMax", table("Puissance maximum (en kW)", [("02/12/2026 21:33:00", "3,570")])) == {"2026-12-02": {"kw": 3.57, "a": "21:33"}}

# L'heure affichée est la fin de la demi-heure : minuit appartient au jour d'avant.
c = portal.parse_curve(curve([("2026-12-02 00:00", 440)]), TZ)
assert c == {str(int(datetime(2026, 12, 1, 22, 30, tzinfo=timezone.utc).timestamp())): 440.0}
assert portal.parse_curve(curve([("2026-12-02 00:00", 0.44)], "kW"), TZ) == c
assert portal.parse_curve("<html></html>", TZ) == {}
# Passage à l'heure d'hiver : 50 demi-heures ; à l'heure d'été : 46.
wall = lambda d, n: [(datetime.fromtimestamp(s + 1800, TZ).strftime("%Y-%m-%d %H:%M"), 1000) for s in calc.half_hours(d, TZ)][:n]
for d, n in ((date(2025, 10, 26), 50), (date(2026, 3, 29), 46), (date(2026, 12, 2), 48)):
    c = portal.parse_curve(curve(wall(d, None)), TZ)
    assert len(c) == n and sorted(map(int, c)) == calc.half_hours(d, TZ), (d, len(c))
    h = calc.hourly(d, n / 2, c, TZ)
    assert len(h) == n / 2 and abs(sum(v for _, v in h) - n / 2) < 1e-9
# Trous : le reste du jour y est réparti ; trop de trous : pas de détail.
d = date(2026, 12, 2)
h = calc.hourly(d, 30.0, portal.parse_curve(curve(wall(d, 40)), TZ), TZ)
assert abs(h[0][1] - 1) < 1e-9 and abs(h[-1][1] - 2.5) < 1e-9 and abs(sum(v for _, v in h) - 30) < 1e-9
assert calc.hourly(d, 30.0, portal.parse_curve(curve(wall(d, 30)), TZ), TZ) == []
points = wall(d, None); points[37] = (points[37][0], 2500); points[6] = (points[6][0], 200)
o = calc.load(portal.parse_curve(curve(points), TZ), d, TZ)
assert (o["load_min"], o["load_min_hour"], o["load_max"], o["load_max_hour"], o["busy_hour"]) == (200, "03:00", 2500, "18:30", "18:00")
assert len(o["load_table"]) == 48 and len(o["typical"]) == 24
s = calc.seasons({date(2026, 1, 15) + timedelta(days=n): 1.0 for n in range(60)})
assert [(x["saison"], x["energie_kwh"]) for x in s] == [("Printemps 2026", 15), ("Hiver 2025/2026", 45)]
print("OK")
