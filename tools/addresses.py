"""Every street address in Mount Pleasant, for search suggestions.

Source: the Town's address points (MPSC_Base_New layer 0), about 43,500 records,
each with its county parcel number (PID) and location. Address points exist only
for built addresses, so lots with a site address but no point (vacant lots such
as 210 Klink Lane) are added from the Town's parcel layer (layer 2), placed at
the middle of the lot. Only PID and site address fields are requested there,
never owner fields. Unit, suite and apartment
records collapse into one entry per house number and street; a building with up
to 8 unit parcels keeps them all (space-separated), a larger one keeps the first.

Writes data/addresses.json, kept small because the browser downloads it whole:
  {"updated", "base": [lat, lng],
   "streets": ["Ann Edwards Lane", ...],
   "a": [[street index, "100", "5320600001", dlat, dlng, outside], ...]}
dlat/dlng are 1e-5 degree offsets from base; outside is 1 when the address is
outside town limits (Charleston County), else omitted.
"""
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

URL = "https://maps.tompsc.com/arcgis/rest/services/Parcel_Search_New/MPSC_Base_New/MapServer/0/query"
OUT = Path(__file__).resolve().parent.parent / "data" / "addresses.json"
BASE = (32.70, -80.00)
TYPES = {
    "ALY": "Alley", "AV": "Avenue", "BEND": "Bend", "BLF": "Bluff", "BLVD": "Boulevard", "CIR": "Circle",
    "CRES": "Crescent", "CRSG": "Crossing", "CRST": "Crest", "CT": "Court", "CV": "Cove", "DR": "Drive",
    "EXT": "Extension", "LDG": "Landing", "LN": "Lane", "LOOP": "Loop", "PARK": "Park", "PASS": "Pass",
    "PATH": "Path", "PKWY": "Parkway", "PL": "Place", "PT": "Point", "RD": "Road", "ROW": "Row", "RST": "Rest",
    "RUN": "Run", "ST": "Street", "TER": "Terrace", "TR": "Trail", "TRC": "Trace", "VW": "View", "WALK": "Walk",
    "WAY": "Way",
}
# The parcel layer's own abbreviations, on top of TYPES.
PARCEL_TYPES = {"AVE": "Avenue", "BND": "Bend", "CLE": "Circle", "CRK": "Creek", "LNDG": "Landing", "PKY": "Parkway",
                "SQ": "Square", "TERR": "Terrace", "TRCE": "Trace", "TRL": "Trail", "XING": "Crossing"}
FULL_TYPES = {v.lower() for v in TYPES.values()} | {v.lower() for v in PARCEL_TYPES.values()}
DIRS = {"north": "n", "south": "s", "east": "e", "west": "w"}
FIELDS = "HOUSE_NUMBER,HOUSE_SUFFIX,PRE_DIR,ST_NAME,ST_TYPE,SUF_DIR,PID,Jurisdiction"
PARCELS = URL.replace("/MapServer/0/", "/MapServer/2/")
PARCEL_FIELDS = "PID,PROP_ST_NO,PROP_ST_NAME,PROP_TYPE"


def word(w):
    if re.fullmatch(r"\d+(ST|ND|RD|TH)", w):
        return w.lower()
    if w.startswith("MC") and len(w) > 3:
        return "Mc" + w[2:].capitalize()
    return w.capitalize()


def street(a):
    name = " ".join(word(w) for w in (a["ST_NAME"] or "").split())
    parts = [(a["PRE_DIR"] or "").strip(), name, TYPES.get((a["ST_TYPE"] or "").strip(), (a["ST_TYPE"] or "").strip().title()),
             (a["SUF_DIR"] or "").strip()]
    return " ".join(p for p in parts if p)


def street_key(st, keep_type=True):
    """Lowercase words, directions as N/S/E/W, abbreviations expanded; without the type word if keep_type is False."""
    w = [DIRS.get(x, x) for x in st.lower().split()]
    w = [(TYPES.get(x.upper()) or PARCEL_TYPES.get(x.upper()) or x).lower() if i == len(w) - 1 else x for i, x in enumerate(w)]
    if not keep_type and len(w) > 1 and w[-1] in FULL_TYPES:
        w = w[:-1]
    return " ".join(w)


def parcel_street(name, typ, full, base):
    """The Town address list's spelling of a parcel-layer street, or the parcel's own name cleaned up."""
    words = name.split()
    t = (typ or "").strip().upper()
    t = TYPES.get(t) or PARCEL_TYPES.get(t) or t.title()
    last = words[-1].upper() if words else ""
    if t and (TYPES.get(last) or PARCEL_TYPES.get(last) or last.title()) == t:
        t = ""  # the name already ends in its type ("FORT PALMETTO CIRCLE" + "CIR")
    st = " ".join([word(x) for x in words] + ([t] if t else []))
    k = street_key(st)
    if k in full:
        return full[k]
    b = base.get(street_key(st, keep_type=False))
    return b if b else street_key(st) and " ".join(x if x.upper() not in TYPES and x.upper() not in PARCEL_TYPES else (TYPES.get(x.upper()) or PARCEL_TYPES[x.upper()]) for x in st.split())


def fetch(url=URL, fields=FIELDS, **extra):
    out, off = [], 0
    while True:
        for attempt in range(3):
            try:
                r = requests.get(url, params={"where": "1=1", "outFields": fields, "outSR": 4326, "orderByFields": "OBJECTID",
                                              "resultOffset": off, "resultRecordCount": 10000, "f": "json", **extra}, timeout=180)
                d = r.json()
                if "features" in d:
                    break
                raise RuntimeError(str(d.get("error", d))[:200])
            except Exception as e:  # noqa: BLE001 - retry any network or server error
                print(f"addresses: offset {off} attempt {attempt + 1}: {e}", file=sys.stderr)
                time.sleep(10 * (attempt + 1))
        else:
            raise SystemExit(f"addresses: {url.split('/')[-3]} layer unreachable; keeping the old file")
        out += d["features"]
        off += len(d["features"])
        if not d.get("exceededTransferLimit") and len(d["features"]) < 10000:
            return out


def main():
    feats = fetch()
    if len(feats) < 30000:  # a partial answer must not replace a good file
        raise SystemExit(f"addresses: only {len(feats)} records; keeping the old file")
    seen, rows, streets = {}, [], {}
    for f in feats:
        a, g = f["attributes"], f.get("geometry") or {}
        num = f"{a['HOUSE_NUMBER'] or ''}{(a['HOUSE_SUFFIX'] or '').strip()}"
        st = street(a)
        if not num or num == "0" or not st or "x" not in g:
            continue
        pid = str(a["PID"] or "")
        pid = pid if re.fullmatch(r"\d{10}", pid) else ""
        key = (st, num)
        if key in seen:
            pids = seen[key][2].split()
            if pid and pid not in pids:
                seen[key][2] = " ".join(pids + [pid])
            continue
        row = [st, num, pid, round((g["y"] - BASE[0]) * 1e5), round((g["x"] - BASE[1]) * 1e5)]
        if (a["Jurisdiction"] or "") != "MOUNT PLEASANT":
            row.append(1)
        seen[key] = row
        rows.append(row)
    # Lots with a site address but no address point.
    added = 0
    try:
        parcels = fetch(PARCELS, PARCEL_FIELDS, maxAllowableOffset=0.0001, geometryPrecision=6)
    except SystemExit as e:
        print(e, "(parcel addresses skipped)", file=sys.stderr)
        parcels = []
    full = {street_key(r[0]): r[0] for r in rows}
    base = {}
    for r in rows:
        b = street_key(r[0], keep_type=False)
        base[b] = r[0] if base.get(b, r[0]) == r[0] else None  # None: two streets share the name (5th Avenue, 5th Street)
    for f in parcels:
        a, g = f["attributes"], f.get("geometry") or {}
        num = (a["PROP_ST_NO"] or "").strip()
        name = " ".join((a["PROP_ST_NAME"] or "").split())
        if not re.fullmatch(r"\d+[A-Z]?", num) or num == "0" or not name or not g.get("rings"):
            continue
        st = parcel_street(name, a["PROP_TYPE"], full, base)
        if (st, num) in seen:
            continue
        pts = [p for ring in g["rings"][:1] for p in ring[:-1]]
        lat, lng = sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)
        pid = str(a["PID"] or "")
        row = [st, num, pid if re.fullmatch(r"\d{10}", pid) else "", round((lat - BASE[0]) * 1e5), round((lng - BASE[1]) * 1e5)]
        seen[(st, num)] = row
        rows.append(row)
        added += 1
    for s in sorted({r[0] for r in rows}):
        streets[s] = len(streets)
    lead = lambda n: int(re.match(r"\d*", n).group() or 0)  # noqa: E731
    rows.sort(key=lambda r: (r[0], lead(r[1]), r[1]))
    for r in rows:
        r[0] = streets[r[0]]
        if r[2].count(" ") >= 8:
            r[2] = r[2].split()[0]
    OUT.write_text(json.dumps({"updated": date.today().isoformat(), "base": list(BASE), "streets": list(streets), "a": rows},
                              separators=(",", ":")))
    print(f"addresses: {len(rows)} addresses on {len(streets)} streets ({added} from lots without an address point)")


if __name__ == "__main__":
    main()
