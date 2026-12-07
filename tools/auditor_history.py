"""Older sales from the Charleston County Auditor's historic property record cards (1991 to about
October 2011), for parcels given on the command line or a neighborhood's parcels.

    python3 tools/auditor_history.py --hood old-village      # parcels in the record and in data/market.json
    python3 tools/auditor_history.py --market                 # every parcel in data/market.json
    python3 tools/auditor_history.py 517-15-00-074 ...

Site: https://prcweb.charlestoncounty.gov/ (search by parcel ID). It has no robots.txt and its legal
disclaimer sets no use restrictions; requests are paced at about one a second and identify the site.
Each parcel page lists deed transfers (deed book-page, deed date, sale date, sale price); the owner
columns on the same page are never stored. Writes data/auditor-sales.json:
    {TMS: [[sale date, price, deed book-page, deed date], ...]}   (an empty list: no transfer listed)
Already-fetched parcels are skipped, so the run can be stopped and resumed.
"""
import argparse
import datetime
import html
import http.cookiejar
import json
import os
import re
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(DATA, "auditor-sales.json")
URL = "https://prcweb.charlestoncounty.gov/Home/SearchByParcelID?ParcelID="
UA = "The Zoning Record (+https://zoningrecord.com/)"
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def iso(d):
    try:
        return datetime.datetime.strptime(d.strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def parse(page):
    m = re.search(r'<table id="myTable".*?<tbody>(.*?)</tbody>', page, re.S)
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", m.group(1) if m else "", re.S):
        c = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in CELL.findall(row)]
        if len(c) != 8:
            continue
        deed, deed_date, sale_date, price = c[4], c[5], c[6], c[7]  # c[0:4] are owner names: not kept
        p = re.sub(r"[^\d.]", "", price)
        out.append([iso(sale_date), round(float(p)) if p else None, deed if deed not in ("", "-") else None, iso(deed_date)])
    return out


def parcels_for(hood):
    nb = json.load(open(os.path.join(DATA, "neighborhoods.json")))
    props = {p["id"]: p for p in json.load(open(os.path.join(DATA, "properties.json")))["properties"]}
    tms = {props[pid]["tms"] for pid, h in nb["assign"].items() if h == hood and pid in props and props[pid].get("tms")}
    try:
        market = json.load(open(os.path.join(DATA, "market.json")))["parcels"]
        tms |= {t for t, r in market.items() if r.get("hood") == hood}
    except (OSError, ValueError, KeyError):
        pass
    return sorted(tms)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tms", nargs="*")
    ap.add_argument("--hood")
    ap.add_argument("--market", action="store_true", help="every parcel in data/market.json")
    args = ap.parse_args()
    if args.market:
        todo = sorted(json.load(open(os.path.join(DATA, "market.json")))["parcels"])
    else:
        todo = args.tms or parcels_for(args.hood)
    store = json.load(open(OUT)) if os.path.exists(OUT) else {}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [("User-Agent", UA)]
    done = failed = 0
    for t in todo:
        if t in store:
            continue
        try:
            with opener.open(URL + t.replace("-", ""), timeout=60) as r:
                store[t] = parse(r.read().decode("utf-8", "replace"))
            done += 1
        except Exception as e:
            failed += 1
            print(f"{t}: {e}")
        if done % 25 == 0:
            json.dump(dict(sorted(store.items())), open(OUT, "w"), separators=(",", ":"))
        time.sleep(1.0)
    json.dump(dict(sorted(store.items())), open(OUT, "w"), separators=(",", ":"))
    priced = sum(1 for v in store.values() for s in v if s[1] and s[1] >= 1000)
    print(f"auditor: {done} fetched, {failed} failed; {len(store)} parcels stored, {priced} transfers with a market price")


if __name__ == "__main__":
    main()
