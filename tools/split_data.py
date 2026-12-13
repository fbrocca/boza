"""Write small per-page data files at deploy, so pages don't download the whole record.

    python3 tools/split_data.py <site_dir>

  <site_dir>/data/minutes/<property id>.json  minutes text for one property's hearings ({event id: text}),
                                             fetched by the map when someone opens a minutes excerpt
                                             (instead of the 3.3 MB data/minutes-text.json)
  <site_dir>/data/cases-lite.json            every case with only the fields the neighborhood pages use
                                             (instead of the 3.3 MB data/properties.json)
  <site_dir>/data/props-lite.json            what the map needs for pins, the list, filters and search;
                                             the heavy fields (zoning, sale, case facts, documents) are left out
  <site_dir>/data/prop/<property id>.json    one property in full, fetched when someone opens it on the map
"""
import collections
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data")
CASE_FIELDS = ("board", "kind", "status", "date", "first", "case", "units")
# Left out of props-lite.json; app.js fetches data/prop/<id>.json for them when a property is opened.
HEAVY_PROP = ("zoning", "sale")
HEAVY_CASE = ("facts", "status_evidence", "auto_status", "reviewed")
LITE_EVENT = ("date", "body", "decision", "ord")


def lite_prop(p):
    out = {k: v for k, v in p.items() if k not in HEAVY_PROP}
    out["cases"] = [{**{k: v for k, v in c.items() if k not in HEAVY_CASE and k != "events"},
                     "events": [{k: e[k] for k in LITE_EVENT if e.get(k) is not None} for e in c["events"]]}
                    for c in p["cases"]]
    return out


def main(site, data=DATA):
    texts = json.load(open(os.path.join(data, "minutes-text.json")))
    by_prop = collections.defaultdict(dict)
    for eid, t in texts.items():
        if t:
            by_prop[eid.split("~", 1)[0]][eid] = t
    out = os.path.join(site, "data", "minutes")
    os.makedirs(out, exist_ok=True)
    for pid, d in by_prop.items():
        with open(os.path.join(out, f"{pid}.json"), "w") as f:
            json.dump(d, f, separators=(",", ":"))
    full = json.load(open(os.path.join(data, "properties.json")))
    props = full["properties"]
    pdir = os.path.join(site, "data", "prop")
    os.makedirs(pdir, exist_ok=True)
    for p in props:
        with open(os.path.join(pdir, f"{p['id']}.json"), "w") as f:
            json.dump(p, f, separators=(",", ":"))
    with open(os.path.join(site, "data", "props-lite.json"), "w") as f:
        json.dump({"meta": full["meta"], "properties": [lite_prop(p) for p in props]}, f, separators=(",", ":"))
    lite = [{"id": p["id"], "address": p["address"], "lat": p.get("lat"), "lng": p.get("lng"),
             "cases": [{k: c[k] for k in CASE_FIELDS if c.get(k) is not None} for c in p["cases"]]} for p in props]
    with open(os.path.join(site, "data", "cases-lite.json"), "w") as f:
        json.dump({"properties": lite}, f, separators=(",", ":"))
    size = os.path.getsize(os.path.join(site, "data", "cases-lite.json"))
    lsize = os.path.getsize(os.path.join(site, "data", "props-lite.json"))
    print(f"split: minutes text for {len(by_prop)} properties; cases-lite.json {size / 1e6:.2f} MB; "
          f"props-lite.json {lsize / 1e6:.2f} MB; {len(props)} files in data/prop/")


if __name__ == "__main__":
    main(*sys.argv[1:])  # <site_dir> [<data_dir>]
