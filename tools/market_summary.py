"""Market summaries for the neighborhood pages, written at deploy.

    python3 tools/market_summary.py <site_dir>

Reads data/market.json (every market sale since 2017 per parcel, tools/market.py), data/auditor-sales.json
(1987-2011 transfers, tools/auditor_history.py) and data/properties.json, and writes
<site_dir>/data/market-summary.json:

  {"updated", "note",
   "town": summary, "hoods": {slug: summary}}
  summary = {"types": {type: {"n", "median"}} for the last 12 months,
             "year": this year's single-family figures (n, mean, median, lot acres, price per lot sq ft,
                     sale to appraisal ratio, share above appraisal),
             "years": [[year, n, median]] single-family, 2017 on,
             "recent": the latest sales (address, date, price, acres, type, link to our page if any),
             "streets": [[street, n, median]] single-family since 2023, 3+ sales,
             "growth": median yearly change for single-family homes sold before 2012 and again since 2017}

Only the latest transfer per parcel is in the county service, so earlier sales of homes that sold again are
missing until the daily history fills them in; the page says so.
"""
import collections
import datetime
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from static_pages import prop_slug  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data")
TYPES = {"101": "Single-family", "120": "Townhouse", "160": "Condo", "905": "Vacant lot"}


def kind(c):
    return TYPES.get(str(c or "")[:3])


def load(name, default):
    try:
        return json.load(open(os.path.join(DATA, name)))
    except (OSError, ValueError):
        return default


def summarize(parcels, auditor, links, today):
    sales = [(s[0], s[1], t, r) for t, r in parcels.items() for s in r["sales"] if s[0] and s[1] and kind(r.get("class"))]
    if not sales:
        return None
    year_ago = (today - datetime.timedelta(days=365)).isoformat()
    types = {}
    for ty in TYPES.values():
        p = [x[1] for x in sales if x[0] >= year_ago and kind(x[3]["class"]) == ty]
        if p:
            types[ty] = {"n": len(p), "median": round(st.median(p))}
    sfr = [x for x in sales if kind(x[3]["class"]) == "Single-family"]
    this = [x for x in sfr if x[0][:4] == str(today.year)]
    year = None
    if this:
        p = [x[1] for x in this]
        ac = [x[3]["acres"] for x in this if x[3].get("acres")]
        ratio = [x[1] / x[3]["appraisal"] for x in this if x[3].get("appraisal")]
        year = {"year": today.year, "n": len(p), "mean": round(st.mean(p)), "median": round(st.median(p)),
                "acres": round(st.median(ac), 3) if ac else None,
                "per_lot_sqft": round(st.median([x[1] / (x[3]["acres"] * 43560) for x in this if x[3].get("acres")])) if ac else None,
                "to_appraisal": round(st.median(ratio), 2) if ratio else None,
                "above_appraisal": sum(1 for v in ratio if v > 1), "with_appraisal": len(ratio)}
    by = collections.defaultdict(list)
    for x in sfr:
        by[x[0][:4]].append(x[1])
    years = [[int(y), len(v), round(st.median(v))] for y, v in sorted(by.items())]
    recent = sorted(sales, key=lambda x: x[0], reverse=True)[:12]
    recent = [{"address": x[3]["address"].title(), "date": x[0], "price": x[1], "acres": x[3].get("acres"),
               "type": kind(x[3]["class"]), "href": links.get(x[2])} for x in recent]
    streets = collections.defaultdict(list)
    for x in sfr:
        a = x[3]["address"].split()
        if x[0] >= "2023" and len(a) > 1 and a[0].isdigit():
            streets[" ".join(a[1:]).title()].append(x[1])
    streets = sorted(([k, len(v), round(st.median(v))] for k, v in streets.items() if len(v) >= 3), key=lambda r: -r[2])[:8]
    growth = []
    for t, r in parcels.items():
        if kind(r.get("class")) != "Single-family":
            continue
        old = [s for s in auditor.get(t, []) if s[0] and s[1] and s[1] >= 1000 and s[0] < "2012"]
        new = [s for s in r["sales"] if s[0] and s[1]]
        if old and new:
            o, n = max(old), max(new)
            yrs = (datetime.date.fromisoformat(n[0]) - datetime.date.fromisoformat(o[0])).days / 365.25
            if yrs >= 3:
                growth.append((n[1] / o[1]) ** (1 / yrs) - 1)
    g = None
    if len(growth) >= 10:
        s = sorted(growth)
        g = {"n": len(s), "median": round(st.median(s) * 100, 1), "low": round(s[len(s) // 4] * 100, 1), "high": round(s[3 * len(s) // 4] * 100, 1)}
    return {"types": types, "year": year, "years": years, "recent": recent, "streets": streets, "growth": g}


def main(site):
    market = load("market.json", {})
    parcels = market.get("parcels", {})
    auditor = load("auditor-sales.json", {})
    props = load("properties.json", {"properties": []})["properties"]
    links = {p["tms"]: f"p/{prop_slug(p)}/" for p in props if p.get("tms")}
    today = datetime.date.today()
    # Town-wide: inside the Town boundary, plus everything found inside a neighborhood outline (so a short
    # or failed town query can't shrink the figures).
    in_town = {t: r for t, r in parcels.items() if r.get("town") or (r.get("hood") and r.get("hood") != "other-areas")}
    hoods = collections.defaultdict(dict)
    for t, r in parcels.items():
        hoods[r.get("hood") or "other-areas"][t] = r
    out = {"updated": market.get("updated"),
           "note": "Recorded sales from Charleston County property records. The county keeps only each property's latest "
                   "sale, so homes that sold more than once since 2017 count only their latest sale.",
           "town": summarize(in_town, auditor, links, today),
           "hoods": {h: s for h, ps in hoods.items() if (s := summarize(ps, auditor, links, today))}}
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    with open(os.path.join(site, "data", "market-summary.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"market summary: town plus {len(out['hoods'])} neighborhoods")


if __name__ == "__main__":
    main(sys.argv[1])
