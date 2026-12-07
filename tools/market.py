"""Every recorded home sale in each neighborhood, not only lots with a zoning case.

    python3 tools/market.py

For the Town boundary (data/town-boundary.json) and each neighborhood outline (data/neighborhood-shapes.json), asks Charleston County's ProVal parcel
map service (the same one tools/sales.py and the Plan page use) for every parcel inside it whose last
recorded transfer was a market sale ($1,000 or more) since 2017, and writes data/market.json:

  {"updated": date, "fields": [house-size fields the service offers, if any],
   "parcels": {TMS: {"hood", "address", "class", "acres", "size"?, "appraisal", "land", "building",
                     "sales": [[date, price, deed book-page], ...]}}}

The service holds only the latest transfer per parcel, so each run adds what it sees to the parcel's
"sales": a full history builds up from the first run. Owner names and mailing addresses in the same
table are never requested. The county blocks some networks; this runs in GitHub Actions.
"""
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data")
LAYER = "https://gisccapps.charlestoncounty.org/arcgis/rest/services/ProVal/ParcelMap/MapServer/0"
BASE = ["PID", "ACRES_CAL", "PROP_ST_NO", "PROP_ST_NAME", "SALE_PRICE", "DOC_DATE", "DEED_BOOK_PAGE",
        "CLASS_CODE", "APPRAISAL", "LAND_APPR", "IMP_APPR"]
SINCE = "2017-01-01"
SIZE_WORDS = ("HEAT", "SQFT", "SQ_FT", "LIV", "FLR_AREA", "BLDG_AREA", "FIN_AREA")


def q(f):
    return ("SDE.P_POLY_PARCEL." if f in ("PID", "ACRES_CAL") else "SDE.CAMA.") + f


def call(url, params, tries=2):
    body = urllib.parse.urlencode({**params, "f": "json"}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "The Zoning Record (+https://zoningrecord.com/)"})
            with urllib.request.urlopen(req, timeout=45) as r:
                d = json.load(r)
            if "error" in d:
                raise RuntimeError(d["error"])
            return d
        except Exception as e:
            if i == tries - 1:
                print("county lookup failed:", e, file=sys.stderr)
                return None
            time.sleep(4 * (i + 1))


def day(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).date().isoformat() if isinstance(ms, (int, float)) else None


def main():
    meta = call(LAYER, {}) or {}
    names = [f["name"] for f in meta.get("fields", [])]
    size_fields = [n.split(".")[-1] for n in names if n.startswith("SDE.CAMA.") and any(w in n.upper() for w in SIZE_WORDS)]
    print("house-size fields offered by the county:", size_fields or "none")
    fields = [q(f) for f in BASE] + [q(f) for f in size_fields]
    shapes = json.load(open(os.path.join(DATA, "neighborhood-shapes.json")))
    path = os.path.join(DATA, "market.json")
    try:
        prev = json.load(open(path))["parcels"]
    except (OSError, ValueError, KeyError):
        prev = {}
    out, failed = dict(prev), []
    def query(rings=None, envelope=None):
        """Every parcel intersecting the outline (or envelope) with a market sale since SINCE; None if the county failed."""
        geom = json.dumps({"rings": rings, "spatialReference": {"wkid": 4326}}) if rings else envelope
        feats, offset = [], 0
        while True:  # the service caps each answer; page until it says there is no more
            d = call(LAYER + "/query", {"where": f"{q('SALE_PRICE')} >= 1000 AND {q('DOC_DATE')} >= DATE '{SINCE}'",
                                        "geometry": geom, "geometryType": "esriGeometryPolygon" if rings else "esriGeometryEnvelope", "inSR": 4326,
                                        "spatialRel": "esriSpatialRelIntersects", "outFields": ",".join(fields),
                                        "returnGeometry": "false", "orderByFields": q("PID"),
                                        "resultOffset": offset, "resultRecordCount": 1000})
            if d is None:
                return None
            page = d.get("features", [])
            feats += page
            # Keep paging while pages come back full: this service doesn't always set exceededTransferLimit
            # (the first town-wide run stopped at 995 parcels).
            if not page or (len(page) < 1000 and not d.get("exceededTransferLimit")):
                return feats
            offset += len(page)

    def keep(f, hood, in_town):
        a = {k.split(".")[-1]: v for k, v in f["attributes"].items()}
        pid = str(a.get("PID") or "")
        if len(pid) < 10:
            return
        t = f"{pid[:3]}-{pid[3:5]}-{pid[5:7]}-{pid[7:]}"
        sale = [day(a.get("DOC_DATE")), round(a["SALE_PRICE"]), a.get("DEED_BOOK_PAGE")]
        rec = out.get(t, {"sales": []})
        if hood or not rec.get("hood"):
            rec["hood"] = hood or "other-areas"
        if in_town:
            rec["town"] = True
        rec.update({"address": " ".join(str(x) for x in (a.get("PROP_ST_NO"), a.get("PROP_ST_NAME")) if x).strip(),
                    "class": a.get("CLASS_CODE"), "acres": round(a["ACRES_CAL"], 3) if a.get("ACRES_CAL") else None,
                    "appraisal": a.get("APPRAISAL"), "land": a.get("LAND_APPR"), "building": a.get("IMP_APPR")})
        sizes = [a.get(s) for s in size_fields if isinstance(a.get(s), (int, float)) and a.get(s) > 0]
        if sizes:
            rec["size"] = max(sizes)
        if sale[0] and sale not in rec["sales"]:
            rec["sales"] = sorted(rec["sales"] + [sale])
        out[t] = rec

    # Town-wide first. Sending the county the whole Town boundary as one shape came back cut short (995
    # parcels, no "more" flag), so ask in ~2 km rectangles over the town's extent and keep parcels on the
    # Town's own list of zoned parcels (data/town-parcels.json, from its zoning layer: every parcel in town
    # limits, unincorporated pockets excluded). Then each neighborhood outline sets the neighborhood.
    town_pids = set(json.load(open(os.path.join(DATA, "town-parcels.json")))["pids"])
    pts = [pt for r in json.load(open(os.path.join(DATA, "town-boundary.json")))["rings"] for pt in r]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    # The county often refuses connections from GitHub; give the town pass 15 minutes and keep earlier data
    # for whatever it can't reach (the next run tries again).
    step, town_ok, cells, missed = 0.02, True, 0, 0
    budget = time.time() + 15 * 60
    x = x0
    while x < x1:
        y = y0
        while y < y1:
            if time.time() > budget:
                town_ok, missed = False, missed + 1
                y += step
                continue
            feats = query(envelope=f"{x},{y},{min(x + step, x1)},{min(y + step, y1)}")
            cells += 1
            if feats is None:
                town_ok, missed = False, missed + 1
            for f in feats or []:
                pid = str(f["attributes"].get(q("PID")) or "")[:10]
                if pid in town_pids:
                    keep(f, None, True)
            time.sleep(0.5)
            y += step
        x += step
    print(f"town: {cells} rectangles queried, {missed} not reached")
    hood_budget = time.time() + 20 * 60
    for hood, rings in sorted(shapes.items()):
        if time.time() > hood_budget:  # out of time: keep this neighborhood's earlier data
            failed.append(hood)
            continue
        feats = query(rings)
        if feats is None:
            failed.append(hood)
            continue
        for f in feats:
            keep(f, hood, False)
        time.sleep(1)
    with open(path, "w") as fh:
        json.dump({"updated": datetime.date.today().isoformat(), "fields": size_fields,
                   "parcels": dict(sorted(out.items()))}, fh, separators=(",", ":"))
    n = sum(len(r["sales"]) for r in out.values())
    print(f"market: {len(out)} parcels with a market sale since {SINCE}, {n} sales; "
          f"{sum(1 for r in out.values() if r.get('town'))} inside the Town boundary" + ("" if town_ok else " (town query partly failed)") + "; "
          f"{len(shapes) - len(failed)} of {len(shapes)} neighborhoods queried" + (f"; failed: {failed}" if failed else ""))


if __name__ == "__main__":
    main()
