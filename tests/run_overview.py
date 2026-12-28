"""Comparaisons, records et tableaux, sur des données inventées."""
import importlib.util, sys
from datetime import date, timedelta
from pathlib import Path
s = importlib.util.spec_from_file_location("calc", Path(__file__).parents[1] / "custom_components/sicae_ely/calc.py")
calc = importlib.util.module_from_spec(s); s.loader.exec_module(calc)
def r(d, v, c): return {"dateReleve": d + "T00:00:00", "type": "R", "libelleType": "Relevé", "index": [{"libelle": "Base", "valeur": v, "conso": c}]}
R = [r("2024-01-01", 100, 0), r("2025-01-01", 3760, 3660), r("2025-07-01", 5570, 1810), r("2026-01-01", 7410, 1840), r("2026-07-01", 50, 905)]
P = calc.periods(R)
days = {"2025-03-01": {"kwh": 30.0, "kw": 5.0, "a": "19:30"}, "2025-03-02": {"kwh": 12.0, "kw": 5.9, "a": "08:00"}}
kwh = calc.blend(P, {date.fromisoformat(k): v["kwh"] for k, v in days.items()})
cost = {d: v * 0.2 for d, v in kwh.items() if d >= date(2026, 1, 1)}
o = calc.overview(kwh, cost, days, P, date(2026, 12, 28))
assert (o["record"], o["record_day"], o["peak"], o["peak_day"], o["peak_hour"]) == (30.0, date(2025, 3, 1), 5.9, date(2025, 3, 2), "08:00")
assert o["year"] == 905 and o["year_versus"] == -50.0 and o["year_before"] == 1810.0, o
assert o["forecast"] == 905 + 1840 and o["quarter_versus"] == -50.0
assert abs(o["year_cost"] - 181) < .01 and o["rolling_cost"] is None
assert [(y["periode"], y["energie_kwh"], y["cout"]) for y in o["years"]] == [("2026", 905, 181.0), ("2025", 3650, None), ("2024", 3660, None)]
assert o["years"][1]["jours_reels"] == 2 and o["years"][1]["puissance_max"] == 5.9
t = calc.readings_table(R, P)
assert t[0]["index_debut"] is None and t[1]["index_debut"] == 5570 and t[1]["index_fin"] == 7410 and t[-1]["du"] is None
assert calc.overview({}, {}, {}, [], date(2026, 1, 1)) == {}
assert calc.year_before(date(2024, 2, 29)) == date(2023, 2, 28)
assert calc.overview(kwh, cost, days, P, date(2027, 1, 5)).get("year") is None
print("OK")
