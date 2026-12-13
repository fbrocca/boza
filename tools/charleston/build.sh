#!/bin/sh
# City of Charleston: new meeting records, then the map data (data/charleston/).
set -e
cd "$(dirname "$0")/../.."
python3 tools/charleston/fetch.py --from "${CHS_FROM:-2013}" --max-minutes "${CHS_MINUTES:-45}"
python3 tools/charleston/extract.py
python3 tools/charleston/extract_pc.py
python3 tools/charleston/extract_council.py
python3 - <<'PY'
import json
d = "data/charleston/"
b, p, c = (json.load(open(d + f)) for f in ("bza-cases.json", "pc-cases.json", "council-events.json"))
t = {x["tms"] for x in b + p if x["tms"]} | {t for x in p for t in x["other_tms"]} | {t for e in c for t in e["tms"]}
json.dump([{"tms": x} for x in sorted(t)], open(d + "tms.json", "w"))
PY
PARCELS=city-of-charleston REVERSE=0 python3 tools/parcels.py data/charleston/parcels.json data/charleston/tms.json
rm -f data/charleston/tms.json
python3 tools/charleston/build.py
