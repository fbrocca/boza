"""Assemble the site for a city other than Mount Pleasant, reusing the Mount Pleasant front end.

    python3 tools/city_site.py <site_root> charleston

Writes <site_root>/<slug>/: the map (map/index.html with this city's text), app.js and the
shared assets, city.js (the settings app.js reads), a short home page, and the data the map
reads (props-lite.json, prop/<id>.json, minutes/<id>.json via tools/split_data.py) from
data/<slug>/properties.json and minutes-text.json.
"""
import html
import json
import os
import re
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import split_data  # noqa: E402

CITIES = {
    "charleston": {
        "name": "Charleston", "gov": "City of Charleston", "center": [32.80, -79.97],
        "boards": {"boza": "Zoning Appeals", "planning": "Planning", "design": "Design review"},
        "gisBase": "https://gis.charleston-sc.gov/arcgis2/rest/services/External",
        "layers": [["Zoning districts", "Zoning", 66, 15], ["Old and Historic District", "Zoning", 4, 0],
                   ["Old City Height Districts", "Zoning", 0, 0]],
        "addressCard": False, "follow": False, "plan": False, "pages": False, "parcelSource": "City", "excerptLabel": "Excerpt",
        "shortBoards": {"council": "City Council"},
        "agendas": "https://www.charleston-sc.gov/AgendaCenter",
        "boards_text": "the Board of Zoning Appeals (Zoning and Site Design), the Planning Commission and City Council",
        "since": None,  # filled from the data
    },
}
FRONT = ["app.js", "style.css", "shared.js", "suggest.js", "follow.js", "landing.css", "pages.css", "icons", "vendor"]


def page_map(city, cfg, since):
    s = open(os.path.join(ROOT, "map", "index.html")).read()
    name = cfg["name"]
    reps = [
        ("<title>Map · The Zoning Record · Mount Pleasant</title>", f"<title>Map · The Zoning Record · {name}</title>"),
        (re.search(r'<meta name="description" content="[^"]*">', s).group(0),
         f'<meta name="description" content="Every variance, special exception and rezoning heard in {name}, SC since {since}, on a map, from {html.escape(cfg["boards_text"])}, with each step and a link to the City\'s record.">'),
        ("https://zoningrecord.com/mount-pleasant/icons/og.png", f"https://zoningrecord.com/{city}/icons/og.png"),
        ("The Zoning Record<i>Mount Pleasant</i>", f"The Zoning Record<i>{name}</i>"),
        ("Zoning cases in Mount Pleasant", f"Zoning cases in {name}"),
        ('    <a class="btn btn-primary btn-sm plan-btn" href="plan.html">Plan a request</a>\n', ""),
        (re.search(r'    <button class="btn btn-outline btn-sm alerts-btn".*?</button>\n', s, re.S).group(0), ""),
        ('<button type="button" role="tab" id="tabHoods" data-tab="hoods" aria-selected="false">', '<button type="button" role="tab" id="tabHoods" data-tab="hoods" aria-selected="false" hidden>'),
        ('          <button type="button" role="radio" aria-checked="false" data-v="design">Design review</button>\n', ""),
        (re.search(r'      Independent project built from.*?\n', s).group(0),
         f'      Independent project built from the City\'s public <a href="{cfg["agendas"]}" target="_blank" rel="noopener">meeting results and minutes</a>. Not affiliated with the {cfg["gov"]}. Not legal advice. <a href="https://github.com/fbrocca/boza">Method</a>\n'),
        ('<script src="app.js"></script>', '<script src="city.js"></script>\n<script src="app.js"></script>'),
    ]
    for a, b in reps:
        if a not in s:
            raise SystemExit(f"map/index.html changed; cannot find: {a[:80]}")
        s = s.replace(a, b)
    return s


def page_home(city, cfg, meta, recent):
    name = cfg["name"]
    rows = "".join(
        f'<li><a href="map/#{html.escape(p["id"])}"><b>{html.escape(p["address"])}</b>'
        f'<span>{html.escape(c["kind"])} · {html.escape(c["status"])} · {html.escape(c["date"])}</span></a></li>'
        for p, c in recent)
    n = meta["cases"]["boza"] + meta["cases"]["planning"]
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Zoning Record · {name}, SC</title>
<meta name="description" content="Every zoning appeal and rezoning in {name}, SC since {meta['first'][:4]}, read from the City's own meeting records, on a map.">
<link rel="canonical" href="https://zoningrecord.com/{city}/">
<link rel="icon" href="icons/favicon.svg" type="image/svg+xml">
<link rel="icon" href="icons/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
<meta name="theme-color" content="#f5f2ea">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=Public+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<link rel="stylesheet" href="landing.css">
<style>
.recent {{ list-style: none; margin: 0; padding: 0; }}
.recent li {{ border-top: 1px solid var(--rule); }}
.recent a {{ display: block; padding: 12px 0; text-decoration: none; color: var(--ink); }}
.recent b {{ display: block; font: 500 18px var(--serif); }}
.recent span {{ font-size: 14px; color: var(--ink-3); }}
.cities {{ font-size: 14px; color: var(--ink-3); margin: 28px 0 0; }}
.cities a {{ color: var(--marsh); }}
</style>
</head>
<body>
<header class="mast"><div class="wrap">
  <a class="logo" href="./"><svg class="mark" viewBox="0 0 64 64" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="4"><path d="M8 8H56V56H8Z"/><path d="M8 30H56M30 8V56"/></g><path class="lot" d="M32 32H54V54H32Z" fill="#2e5b3f"/></svg><span>The Zoning Record</span><i>{name}</i></a>
  <nav aria-label="Main"><a href="map/">Map</a></nav>
</div></header>
<main class="wrap">
  <section class="hero">
    <div class="hero-main">
      <p class="kicker">The public record, made readable</p>
      <h1>Every zoning appeal and rezoning in {name}, in one place.</h1>
      <p class="lede">{n:,} cases from {html.escape(cfg["boards_text"])}, read from the City's own meeting records since {meta['first'][:4]}. See what was asked, what was decided, and where.</p>
      <form class="search" action="map/" role="search">
        <label class="label" for="q">Look up an address or case</label>
        <div class="field"><input id="q" name="q" type="search" placeholder="e.g. 35 Broad St" autocomplete="off"><button type="submit">Find</button></div>
      </form>
      <p class="cities">Also on The Zoning Record: <a href="../mount-pleasant/">Mount Pleasant</a></p>
    </div>
    <aside class="docket">
      <h2>Latest decisions</h2>
      <ul class="recent">{rows}</ul>
    </aside>
  </section>
</main>
<footer class="foot"><div class="wrap"><span>Independent project built from the City's public <a href="{cfg['agendas']}">meeting records</a>. Not affiliated with the {cfg['gov']}. Not legal advice.</span><span><a href="https://github.com/fbrocca/boza">Method and data</a></span></div></footer>
<script>window.goatcounter = {{ path: function () {{ return location.pathname; }} }};</script>
<script data-goatcounter="https://fbrocca.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def main(site_root, city):
    cfg = CITIES[city]
    data = os.path.join(ROOT, "data", city)
    full = json.load(open(os.path.join(data, "properties.json")))
    meta, props = full["meta"], full["properties"]
    out = os.path.join(site_root, city)
    os.makedirs(os.path.join(out, "map"), exist_ok=True)
    os.makedirs(os.path.join(out, "data"), exist_ok=True)
    for f in FRONT:
        src, dst = os.path.join(ROOT, f), os.path.join(out, f)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy(src, dst)
    since = (meta.get("first") or "2013")[:4]
    js = {k: v for k, v in cfg.items() if k not in ("agendas", "boards_text", "since")}
    js["slug"] = city
    with open(os.path.join(out, "city.js"), "w") as f:
        f.write("/* Settings for this city, read by app.js (written by tools/city_site.py). */\nwindow.CITY = "
                + json.dumps(js, indent=1) + ";\n")
    with open(os.path.join(out, "map", "index.html"), "w") as f:
        f.write(page_map(city, cfg, since))
    recent = sorted(((p, c) for p in props for c in p["cases"] if c["status"] not in ("Results not posted", "See minutes")),
                    key=lambda pc: pc[1]["date"], reverse=True)[:8]
    with open(os.path.join(out, "index.html"), "w") as f:
        f.write(page_home(city, cfg, meta, recent))
    split_data.main(out, data)
    # files the shared map asks for that this city does not have yet (no recordings,
    # neighborhood pages or upcoming agendas in the first release): empty, so no 404s
    for name, empty in (("videos", {}), ("video-moments", {}), ("neighborhoods", {"hoods": [], "assign": {}}),
                        ("upcoming", {"meetings": []})):
        with open(os.path.join(out, "data", name + ".json"), "w") as f:
            json.dump(empty, f)
    print(f"{city}: {meta['properties']} properties, {meta['mapped']} mapped, site at {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
