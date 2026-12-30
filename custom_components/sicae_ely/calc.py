"""Calculs purs (sans Home Assistant) sur les relevés et les factures."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, tzinfo
import re
from typing import Any


def day(value: str | None) -> date | None:
    return datetime.fromisoformat(value).date() if value else None


def periods(readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Consommation entre deux relevés, du plus ancien au plus récent. Le premier relevé n'a pas de début."""
    out = []
    previous = None
    for r in sorted(readings, key=lambda r: r["dateReleve"]):
        end = day(r["dateReleve"])
        start = day(r.get("dateRelevePrec")) or previous
        previous = end
        kwh = sum(i.get("conso") or 0 for i in r.get("index") or [])
        if start is None or (start == end and not kwh):
            continue
        out.append({"start": start, "end": end, "kwh": kwh, "estimated": r.get("type") == "E"})
    return out


def invoice_costs(invoices: list[dict[str, Any]], consumption: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Coût TTC de chaque période facturée.

    Les factures « Relevé d'information » (I) valent un trimestre ; la « Régularisation » (G) vaut l'année
    entière : on lui retire les I depuis la régularisation d'avant. Sans régularisation d'avant, on ne sait
    pas ce que la première couvre : elle est ignorée.
    """
    out: list[dict[str, Any]] = []
    since_g: float | None = None
    last_end: date | None = None
    for inv in sorted(invoices, key=lambda i: i["dateFacture"]):
        amount = inv.get("montantTTC") or 0
        # La facture suit le relevé d'une dizaine de jours.
        ends = [p["end"] for p in consumption if p["end"] <= day(inv["dateFacture"])]
        end = max(ends) if ends else None
        kind = inv.get("typeFacture") or ""
        if kind == "G" or "gularisation" in kind:
            cost = amount - since_g if since_g is not None else None
            since_g = 0.0
        else:
            cost = amount
            if since_g is not None:
                since_g += amount
        if end and last_end and end > last_end and cost is not None and cost >= 0:
            out.append({"start": last_end, "end": end, "cost": round(cost, 2)})
        if end:
            last_end = max(end, last_end or end)
    return out


def spread(items: list[dict[str, Any]], key: str) -> dict[date, float]:
    """Répartit chaque période à parts égales sur ses jours (le site ne donne aucun détail par jour)."""
    out: dict[date, float] = {}
    for p in items:
        days = max((p["end"] - p["start"]).days, 1)
        for n in range(days):
            d = p["start"] + timedelta(days=n)
            out[d] = out.get(d, 0.0) + p[key] / days
    return out


def last_year(daily: dict[date, float]) -> float | None:
    """Total des 365 derniers jours connus."""
    if not daily:
        return None
    end = max(daily)
    return sum(v for d, v in daily.items() if d > end - timedelta(days=365))


def power_kva(tariff: str | None) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*KVA", tariff or "", re.I)
    return float(m[1].replace(",", ".")) if m else None


def next_payment(contract: dict[str, Any], today: date) -> dict[str, Any] | None:
    """Prochaine échéance de la mensualisation."""
    items = (contract.get("mensualisation") or {}).get("echeances") or []
    todo = [e for e in items if e.get("datePrelevement") and day(e["datePrelevement"]) >= today]
    return min(todo, key=lambda e: e["datePrelevement"]) if todo else None


def blend(consumption: list[dict[str, Any]], real: dict[date, float]) -> dict[date, float]:
    """kWh par jour : la vraie valeur quand elle est connue ; le reste de chaque relevé est réparti sur les autres jours."""
    out: dict[date, float] = {}
    for p in consumption:
        days = [p["start"] + timedelta(days=n) for n in range(max((p["end"] - p["start"]).days, 1))]
        missing = [d for d in days if d not in real]
        rest = p["kwh"] - sum(real[d] for d in days if d in real)
        for d in missing:
            # Deux relevés le même jour (changement de compteur) s'ajoutent.
            out[d] = out.get(d, 0.0) + (max(rest, 0.0) if p["kwh"] >= 0 else rest) / len(missing)
    return out | real


def plausible(days: dict[str, dict[str, Any]], kva: float | None) -> dict[str, dict[str, Any]]:
    """Retire les kWh impossibles, comme le jour d'un changement de compteur où le site compte tout l'ancien index."""
    limit = (kva or 36) * 1.5 * 24
    return {
        d: v if 0 <= v.get("kwh", 0) <= limit else {k: x for k, x in v.items() if k != "kwh"} for d, v in days.items()
    }


HALF_HOUR = 1800


def half_hours(d: date, tz: tzinfo) -> list[int]:
    """Début (secondes UTC) des demi-heures d'un jour : 48, ou 46 et 50 les jours de changement d'heure."""
    first, end = (int(datetime.combine(x, time(), tzinfo=tz).timestamp()) for x in (d, d + timedelta(days=1)))
    return list(range(first, end, HALF_HOUR))


def hourly(d: date, kwh: float, curve: dict[str, float], tz: tzinfo) -> list[tuple[int, float]]:
    """kWh de chaque heure, dont la somme est exactement celle du jour. Rien si la courbe de ce jour n'est pas connue."""
    slots = half_hours(d, tz)
    known = {s: curve[str(s)] / 2000 for s in slots if str(s) in curve}
    # Avec trop de trous, la répartition serait inventée.
    if len(known) < len(slots) * 0.75:
        return []
    missing = len(slots) - len(known)
    used = sum(known.values())
    fill = max(kwh - used, 0.0) / missing if missing else 0.0
    values = [known.get(s, fill) for s in slots]
    if not (whole := sum(values)):
        return []
    values = [v * kwh / whole for v in values]
    return [(slots[i], values[i] + values[i + 1]) for i in range(0, len(slots), 2)]


def load(curve: dict[str, float], last: date, tz: tzinfo) -> dict[str, Any]:
    """Courbe du dernier jour et journée type des 30 derniers jours."""
    slots = [s for s in half_hours(last, tz) if str(s) in curve]
    if not slots:
        return {}
    watts = [curve[str(s)] for s in slots]
    hour = lambda s: datetime.fromtimestamp(s, tz).strftime("%H:%M")
    by: dict[str, list[float]] = {}
    for n in range(30):
        for s in half_hours(last - timedelta(days=n), tz):
            if str(s) in curve:
                by.setdefault(hour(s)[:2], []).append(curve[str(s)])
    typical = [{"heure": f"{h}:00", "energie_kwh": round(sum(v) / len(v) / 1000, 3)} for h, v in sorted(by.items())]
    top = max(typical, key=lambda t: t["energie_kwh"])
    return {
        "load_min": min(watts),
        "load_min_hour": hour(slots[watts.index(min(watts))]),
        "load_mean": round(sum(watts) / len(watts)),
        "load_max": max(watts),
        "load_max_hour": hour(slots[watts.index(max(watts))]),
        "load_table": [{"heure": hour(s), "puissance_w": w} for s, w in zip(slots, watts)],
        "typical": typical,
        "busy_hour": top["heure"],
        "busy_kwh": top["energie_kwh"],
    }


def seasons(kwh: dict[date, float]) -> list[dict[str, Any]]:
    """Totaux par saison (hiver = décembre à février), de la plus récente à la plus ancienne."""
    by: dict[tuple[int, int], list[float]] = {}
    for d, v in kwh.items():
        by.setdefault((d.year - (d.month < 3), d.month % 12 // 3 or 4), []).append(v)
    names = {1: "Printemps", 2: "Été", 3: "Automne", 4: "Hiver"}
    return [
        {
            "saison": f"{names[n]} {y}/{y + 1}" if n == 4 else f"{names[n]} {y}",
            "energie_kwh": round(sum(by[y, n])),
            "moyenne_jour": round(sum(by[y, n]) / len(by[y, n]), 1),
            "jours": len(by[y, n]),
        }
        for y, n in sorted(by, reverse=True)
    ]


def total(daily: dict[date, float], first: date, last: date) -> float:
    return sum(v for d, v in daily.items() if first <= d <= last)


def year_before(d: date) -> date:
    return d.replace(year=d.year - 1, day=28) if (d.month, d.day) == (2, 29) else d.replace(year=d.year - 1)


def versus(daily: dict[date, float], first: date, last: date) -> tuple[float | None, float | None]:
    """(écart en %, total de l'an dernier) sur les mêmes dates, ou rien si l'an dernier n'est pas connu."""
    before_first, before_last = year_before(first), year_before(last)
    if last < first or min(daily) > before_first:
        return None, None
    before = total(daily, before_first, before_last)
    if not before:
        return None, None
    return round((total(daily, first, last) / before - 1) * 100, 1), round(before, 1)


def groups(
    kwh: dict[date, float], cost: dict[date, float], days: dict[str, dict[str, Any]], length: int
) -> list[dict[str, Any]]:
    """Totaux par mois (length=7) ou par année (length=4), du plus récent au plus ancien."""
    by: dict[str, list[date]] = {}
    for d in kwh:
        by.setdefault(d.isoformat()[:length], []).append(d)
    out = []
    for key in sorted(by, reverse=True):
        used = sum(kwh[d] for d in by[key])
        # Un coût partiel serait trompeur : il n'est donné que si tous les jours sont facturés.
        paid = sum(cost[d] for d in by[key]) if all(d in cost for d in by[key]) else None
        real = [days[d.isoformat()] for d in by[key] if "kwh" in days.get(d.isoformat(), {})]
        peaks = [v["kw"] for v in real if v.get("kw") is not None]
        out.append({
            "periode": key,
            "energie_kwh": round(used),
            "moyenne_jour": round(used / len(by[key]), 1),
            "cout": round(paid, 2) if paid is not None else None,
            "prix_kwh": round(paid / used, 4) if paid is not None and used > 0 else None,
            "puissance_max": max(peaks, default=None),
            "jours": len(by[key]),
            "jours_reels": len(real),
        })
    return out


def readings_table(readings: list[dict[str, Any]], consumption: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tous les relevés, du plus récent au plus ancien."""
    starts = {p["end"]: p["start"] for p in consumption}
    out = []
    previous: float | None = None
    for r in sorted(readings, key=lambda r: r["dateReleve"]):
        end = day(r["dateReleve"])
        index = r.get("index") or []
        value = sum(i.get("valeur") or 0 for i in index)
        kwh = sum(i.get("conso") or 0 for i in index)
        start = starts.get(end)
        days = (end - start).days if start else 0
        out.append({
            "du": start.isoformat() if start else None,
            "au": end.isoformat(),
            # Après un changement de compteur, l'index repart d'ailleurs : l'index d'avant ne serait pas le bon.
            "index_debut": previous if previous is not None and abs(value - previous - kwh) < 1 else None,
            "index_fin": value,
            "energie_kwh": kwh,
            "moyenne_jour": round(kwh / days, 1) if days else None,
            "nature": r.get("libelleType"),
        })
        previous = value
    return out[::-1]


def invoices_table(invoices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "date": day(i["dateFacture"]).isoformat(),
            "numero": i.get("numeroFacture"),
            "type": i.get("typeFacture"),
            "ht": i.get("montantHT"),
            "ttc": i.get("montantTTC"),
            "acomptes": i.get("montantAcompte"),
            "a_regler": i.get("montantARegler"),
        }
        for i in sorted(invoices, key=lambda i: i["dateFacture"], reverse=True)
    ]


def french(d: date | None) -> str | None:
    return d.strftime("%d/%m/%Y") if d else None


def overview(
    kwh: dict[date, float], cost: dict[date, float], days: dict[str, dict[str, Any]],
    consumption: list[dict[str, Any]], today: date,
) -> dict[str, Any]:
    """Comparaisons et records. Les comparaisons s'arrêtent au dernier relevé, pas à aujourd'hui."""
    out: dict[str, Any] = {}
    real = {d: v for d, v in days.items() if "kwh" in v}
    if real:
        # Les records ne valent que sur les jours vraiment mesurés, pas sur les moyennes entre deux relevés.
        best = max(sorted(real, reverse=True), key=lambda d: real[d]["kwh"])
        out |= {"record": real[best]["kwh"], "record_day": date.fromisoformat(best)}
        newest = max(real)
        out |= {"detail": real[newest]["kwh"], "detail_day": date.fromisoformat(newest), "detail_kw": real[newest].get("kw")}
        out["average_real"] = round(sum(v["kwh"] for v in real.values()) / len(real), 1)
        out["day_table"] = [
            {"jour": d, "energie_kwh": days[d].get("kwh"), "puissance_max": days[d].get("kw"), "heure": days[d].get("a"),
             "index": days[d].get("idx")}
            for d in sorted(days, reverse=True)[:62]
        ]
        out["real_first"], out["real_count"] = date.fromisoformat(min(real)), len(real)
    peaks = {d: v for d, v in days.items() if v.get("kw") is not None}
    if peaks:
        best = max(sorted(peaks, reverse=True), key=lambda d: peaks[d]["kw"])
        out |= {"peak": peaks[best]["kw"], "peak_day": date.fromisoformat(best), "peak_hour": peaks[best].get("a")}
    indexes = [d for d, v in days.items() if v.get("idx") is not None]
    if indexes:
        out |= {"index": days[max(indexes)]["idx"], "index_day": date.fromisoformat(max(indexes))}
    if not kwh:
        return out
    last = max(kwh)
    out["seasons"] = seasons(kwh)
    month = last.replace(day=1)
    out["month"], out["month_first"] = round(total(kwh, month, last), 1), month
    out["month_versus"], out["month_before"] = versus(kwh, month, last)
    out["week"] = round(total(kwh, last - timedelta(days=6), last), 1)
    week_before = total(kwh, last - timedelta(days=13), last - timedelta(days=7))
    out["week_before"] = round(week_before, 1)
    out["week_versus"] = round((out["week"] / week_before - 1) * 100, 1) if week_before else None
    year = today.replace(month=1, day=1)
    out["known_until"] = last
    out["months"], out["years"] = groups(kwh, cost, days, 7)[:36], groups(kwh, cost, days, 4)
    if consumption:
        period = consumption[-1]
        first, end = period["start"], period["end"] - timedelta(days=1)
        out["quarter_versus"], out["quarter_before"] = versus(kwh, first, end)
        out["quarter_average"] = round(period["kwh"] / max((period["end"] - period["start"]).days, 1), 1)
        out["quarter_cost"] = round(total(cost, first, end), 2) if all(d in cost for d in kwh if first <= d <= end) else None
    if last >= year:
        out["year"] = round(total(kwh, year, last))
        out["year_versus"], out["year_before"] = versus(kwh, year, last)
        if out["year_before"] is not None:
            out["forecast"] = round(
                total(kwh, year, last)
                + total(kwh, year_before(last) + timedelta(days=1), date(year.year - 1, 12, 31))
            )
    # Les factures ont des semaines de retard sur la consommation : les coûts s'arrêtent au dernier jour facturé.
    billed = max((d for d in cost if d in kwh), default=None)
    if billed is None:
        return out
    out["billed_until"] = billed
    if billed >= year and all(d in cost for d in kwh if year <= d <= billed):
        out["year_cost"] = round(total(cost, year, billed), 2)
    rolling = [d for d in kwh if billed - timedelta(days=365) < d <= billed]
    out["rolling_cost"] = round(sum(cost[d] for d in rolling), 2) if all(d in cost for d in rolling) else None
    return out
