#!/usr/bin/env python3
"""Growth and traffic in Mount Pleasant: public numbers, one file.

  python3 tools/growth.py fetch          refresh data/growth.json from the sources below
  python3 tools/growth.py page <site>    write <site>/growth/index.html from data/growth.json

Sources (all public, no key):
  - US Census Bureau, Building Permits Survey, annual place files: new housing units permitted
  - SCDOT annual traffic count files: average daily traffic at count stations
  - US Census Bureau, American Community Survey 1-year: mean travel time to work
  - this site's own records: zoning approvals by year
A source that fails keeps its previous numbers.
"""
import csv
import datetime
import html
import io
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "growth.json")
UA = {"User-Agent": "zoningrecord.com growth page"}

BPS = "https://www2.census.gov/econ/bps/Place/South%20Region/so{y}a.txt"
BPS_PAGE = "https://www.census.gov/construction/bps/"
SCDOT = "https://www.scdot.org/content/dam/scdot-legacy/travel/pdf/trafficflow/traffic_count_data_{y}.{ext}"
SCDOT_PAGE = "https://www.scdot.org/travel/travel-trafficdata.aspx"
ACS = "https://data.census.gov/api/access/data/table?id=ACSDT1Y{y}.{t}&g=160XX00US4548535"
ACS_PAGE = "https://data.census.gov/table/ACSDT1Y2024.B08013?g=160XX00US4548535"

# SCDOT count stations in and around Mount Pleasant (Charleston County is county 10)
STATIONS = [
    (127, "US-17 on the Ravenel Bridge", "I-26 to Coleman Blvd"),
    (131, "US-17 (Johnnie Dodds Blvd)", "Houston Northcutt Blvd to I-526"),
    (133, "US-17 north", "Isle of Palms Connector to SC-41"),
    (135, "US-17 north of SC-41", "SC-41 to Fifteen Mile Landing Rd"),
    (193, "SC-41", "US-17 to Joe Rouse Rd"),
    (2519, "I-526", "Long Point Rd to Mathis Ferry Rd"),
    (339, "Long Point Rd", "I-526 to Whipple Rd"),
    (691, "Isle of Palms Connector", "Rifle Range Rd to US-17"),
    (141, "Coleman Blvd", "US-17 to Vincent Dr"),
    (309, "Rifle Range Rd", "Ben Sawyer Blvd to Bowman Rd"),
]


def get(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("latin-1")


def permits(last):
    """New housing units permitted per year, from the Census place files (1990 on)."""
    rows = []
    for y in range(1990, last + 1):
        try:
            text = get(BPS.format(y=y))
        except Exception as e:  # noqa: BLE001
            print(f"  permits {y}: {e}")
            continue
        for f in csv.reader(io.StringIO(text)):
            f = [x.strip() for x in f]
            if len(f) < 20 or f[1] != "45" or "Mount Pleasant town" not in f or "019" not in f[2:5]:
                continue
            i = f.index("Mount Pleasant town")
            n = [int(x or 0) for x in f[i + 1:i + 13]]
            rows.append({"year": y, "single": n[1], "multi": n[4] + n[7] + n[10],
                         "value": n[2] + n[5] + n[8] + n[11]})
            break
    return rows


def traffic(last):
    """Average daily traffic at each station, per year (2006 on: the first year SCDOT posts a file)."""
    found = {s[0]: [] for s in STATIONS}
    for y in range(2006, last + 1):
        text = None
        for ext in ("csv", "txt"):
            try:
                text = get(SCDOT.format(y=y, ext=ext))
                break
            except Exception:  # noqa: BLE001
                continue
        if text is None:
            print(f"  traffic {y}: no file")
            continue
        for f in csv.reader(io.StringIO(text)):
            f = [x.strip() for x in f]
            if len(f) < 8 or f[0] != "10" or not f[1].isdigit() or int(f[1]) not in found:
                continue
            try:
                found[int(f[1])].append({"year": y, "aadt": int(f[5]), "segment": " ".join(f[7].split())})
            except ValueError:
                continue
    return [{"station": n, "road": road, "where": where, "counts": found[n]} for n, road, where in STATIONS]


def commute(last):
    """Mean travel time to work, minutes: aggregate minutes / workers who travel (ACS 1-year)."""
    rows = []
    for y in range(2010, last + 1):
        if y == 2020:  # no 1-year release for 2020
            continue
        try:
            vals = {}
            for t, var in (("B08013", "B08013_001E"), ("B08303", "B08303_001E")):
                d = json.loads(get(ACS.format(y=y, t=t)))["response"]["data"]
                vals[var] = float(d[1][d[0].index(var)])
            rows.append({"year": y, "minutes": round(vals["B08013_001E"] / vals["B08303_001E"], 1)})
        except Exception as e:  # noqa: BLE001
            print(f"  commute {y}: {e}")
    return rows


def approvals():
    """Zoning approvals per year from this site's own records."""
    d = json.load(open(os.path.join(ROOT, "data", "properties.json")))
    ok = ("Approved", "Adopted", "Recommended approval")
    by = {}
    for p in d["properties"]:
        for c in p["cases"]:
            if not c["status"].startswith(ok):
                continue
            y = int(c["date"][:4])
            r = by.setdefault(y, {"year": y, "rezonings": 0, "subdivisions": 0, "commercial_design": 0})
            if c["kind"] in ("Rezoning", "Annexation and zoning", "PD / development agreement amendment"):
                r["rezonings"] += 1
            elif c["kind"] in ("Sketch plan", "Subdivision plat"):
                r["subdivisions"] += 1
            elif c["board"] == "design" and c["kind"] == "Final review" and c["events"] and c["events"][0]["body"] == "Design Review Board":
                r["commercial_design"] += 1
    return [by[y] for y in sorted(by)], d["meta"]["last"]


def fetch():
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    last = datetime.date.today().year - 1
    out = dict(old)
    for key, fn in (("permits", permits), ("traffic", traffic), ("commute", commute)):
        print(f"{key}...")
        try:
            rows = fn(last)
        except Exception as e:  # noqa: BLE001
            print(f"  {key} failed: {e}")
            rows = None
        ok = rows and (key != "traffic" or any(s["counts"] for s in rows))
        if ok:
            out[key] = rows
        else:
            print(f"  {key}: keeping previous numbers")
    out["approvals"], out["approvals_through"] = approvals()
    out["sources"] = {"permits": BPS_PAGE, "traffic": SCDOT_PAGE, "commute": ACS_PAGE}
    if out != old:
        out["updated"] = datetime.date.today().isoformat()
    json.dump(out, open(OUT, "w"), indent=1)
    p, t, c = out.get("permits", []), out.get("traffic", []), out.get("commute", [])
    print(f"growth: permits {p[0]['year'] if p else '-'}-{p[-1]['year'] if p else '-'}, "
          f"{sum(1 for s in t if s['counts'])} stations, commute {len(c)} years")


# ---------------------------------------------------------------- page

def fmt(n):
    return f"{n:,}"


def table(caption, head, rows):
    th = "".join(f"<th scope=\"col\">{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f'<details class="g-table"><summary>Show the numbers: {html.escape(caption)}</summary>'
            f'<div class="g-scroll"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div></details>')


def page(site):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from static_pages import shell, SITE  # noqa: E402

    g = json.load(open(OUT))
    P, T, C, A = g["permits"], g["traffic"], g["commute"], g["approvals"]
    peak = max(P, key=lambda r: r["single"] + r["multi"])
    lastp = P[-1]
    since19 = [r for r in P if r["year"] >= 2019]
    us17 = next(s for s in T if s["station"] == 131)["counts"]
    first16 = next((r for r in us17 if r["year"] == 2016), us17[0])
    lastt = us17[-1]
    c_first, c_last = C[0], C[-1]
    pct = round((lastt["aadt"] - first16["aadt"]) / first16["aadt"] * 100)

    tiles = f"""
<div class="g-tiles">
  <div class="g-tile"><p class="g-k">New homes permitted, {lastp['year']}</p><p class="g-n">{fmt(lastp['single'] + lastp['multi'])}</p>
    <p class="g-s">Peak: {fmt(peak['single'] + peak['multi'])} in {peak['year']}</p></div>
  <div class="g-tile"><p class="g-k">Cars a day on US-17 at Houston Northcutt, {lastt['year']}</p><p class="g-n">{fmt(lastt['aadt'])}</p>
    <p class="g-s">{fmt(first16['aadt'])} in {first16['year']} ({'+' if pct >= 0 else ''}{pct}%)</p></div>
  <div class="g-tile"><p class="g-k">Average commute, {c_last['year']}</p><p class="g-n">{c_last['minutes']} min</p>
    <p class="g-s">{c_first['minutes']} min in {c_first['year']}</p></div>
</div>"""

    t_permits = table("new housing units permitted", ["Year", "Single-family", "2+ units", "Total"],
                      [[r["year"], fmt(r["single"]), fmt(r["multi"]), fmt(r["single"] + r["multi"])] for r in reversed(P)])
    years = sorted({c["year"] for s in T for c in s["counts"]})
    t_traffic = table("average daily traffic by station", ["Year"] + [s["road"] for s in T],
                      [[y] + [next((fmt(c["aadt"]) for c in s["counts"] if c["year"] == y), "") for s in T] for y in reversed(years)])
    t_commute = table("mean travel time to work", ["Year", "Minutes"], [[r["year"], r["minutes"]] for r in reversed(C)])
    t_appr = table("zoning approvals", ["Year", "Rezonings, annexations, PD changes", "Subdivision plans", "Design Review Board final approvals"],
                   [[r["year"], r["rezonings"], r["subdivisions"], r["commercial_design"]] for r in reversed(A)])
    stations = "".join(f"<li><b>{html.escape(s['road'])}</b>: {html.escape(s['where'])} (SCDOT station {s['station']})</li>" for s in T)
    first_ap, last_ap = A[0]["year"], A[-1]["year"]
    built = sum(r["single"] + r["multi"] for r in since19)

    body = f"""
<article class="growth">
<p class="kicker">Guide · Growth and traffic</p>
<h1>How much Mount Pleasant is building, and how traffic has changed</h1>
<p class="lede">Public numbers from the Census Bureau and SCDOT, with this site's own record of zoning approvals. No forecasts, no scores: what was counted, year by year.</p>
{tiles}

<section class="g-sec">
<h2>New homes permitted each year</h2>
<p>Housing units the Town issued building permits for, {P[0]['year']} to {lastp['year']}. Since the Town's building permit allocation system began in 2019, {fmt(built)} units have been permitted in {len(since19)} years.</p>
<div class="g-chart" id="c-permits" role="img" aria-label="Bar chart of new housing units permitted per year"></div>
{t_permits}
<p class="g-src">Source: <a href="{g['sources']['permits']}">US Census Bureau, Building Permits Survey</a>, annual place files for Mount Pleasant town. Permits are issued before construction; some permitted units are never built.</p>
</section>

<section class="g-sec">
<h2>Daily traffic on main roads</h2>
<p>Average daily traffic at SCDOT count stations, {years[0]} to {years[-1]}. Every panel uses the same scale.</p>
<div class="g-chart g-multi" id="c-traffic" role="img" aria-label="Small line charts of average daily traffic at ten count stations"></div>
{t_traffic}
<ul class="g-stations">{stations}</ul>
<p class="g-src">Source: <a href="{g['sources']['traffic']}">SCDOT traffic count data</a>, annual statewide files. Average annual daily traffic is SCDOT's estimate from its counters; a station not counted in a year can repeat the previous figure, and SCDOT occasionally redefines a segment's end points.</p>
</section>

<section class="g-sec">
<h2>Average commute</h2>
<p>Mean travel time to work for Mount Pleasant residents who commute, in minutes.</p>
<div class="g-chart" id="c-commute" role="img" aria-label="Line chart of mean travel time to work"></div>
{t_commute}
<p class="g-src">Source: <a href="{g['sources']['commute']}">US Census Bureau, American Community Survey 1-year estimates</a> (tables B08013 and B08303). Survey estimates with a margin of error of about a minute; no 1-year release for 2020.</p>
</section>

<section class="g-sec">
<h2>Zoning approvals</h2>
<p>Rezonings, annexations and planned-development changes approved by the Town, {first_ap} to {last_ap}, from the minutes on this site. This site's records begin in {first_ap}; neighborhoods approved earlier, and still being built, are not counted here.</p>
<div class="g-chart" id="c-approvals" role="img" aria-label="Bar chart of zoning approvals per year"></div>
{t_appr}
<p class="g-src">Source: The Zoning Record, read from the Town's minutes. {last_ap} runs to the {html.escape(datetime.date.fromisoformat(g['approvals_through']).strftime('%B %-d'))} meeting. <a href="map/">See every case on the map</a>.</p>
</section>
</article>
<script>window.GROWTH = {json.dumps({k: g[k] for k in ('permits', 'traffic', 'commute', 'approvals')}, separators=(',', ':'))};</script>
<script src="growth/growth.js"></script>"""

    desc = (f"New homes permitted in Mount Pleasant, SC since {P[0]['year']}, daily traffic on US-17 and other main roads since {years[0]}, "
            f"average commute times and zoning approvals, from Census and SCDOT data.")
    doc = shell("../", "Growth and traffic in Mount Pleasant, SC · The Zoning Record", desc, SITE + "growth/", body,
                crumbs=[("Mount Pleasant", ""), ("Guides", "g/"), ("Growth and traffic", "growth/")])
    doc = doc.replace("</head>", '<link rel="stylesheet" href="growth/growth.css">\n</head>', 1)
    os.makedirs(os.path.join(site, "growth"), exist_ok=True)
    with open(os.path.join(site, "growth", "index.html"), "w") as f:
        f.write(doc)
    print(f"growth: page at {site}/growth/")


if __name__ == "__main__":
    if sys.argv[1:2] == ["fetch"]:
        fetch()
    elif sys.argv[1:2] == ["page"]:
        page(sys.argv[2])
    else:
        sys.exit(__doc__)
