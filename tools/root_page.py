#!/usr/bin/env python3
"""zoningrecord.com/ : pick a city.

Usage: python3 tools/root_page.py <site_root>

Writes <site_root>/index.html with each city's counts read from its data. Links shared
before the cities split (/?q=... or /#tms-...) still forward to Mount Pleasant.
"""
import datetime
import html
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CITIES = [
    {"slug": "mount-pleasant", "name": "Mount Pleasant", "gov": "Town of Mount Pleasant",
     "data": "data/properties.json", "example": "e.g. 210 Klink Ln",
     "extra": '<a href="mount-pleasant/growth/">Growth and traffic</a>',
     "boards": "Board of Zoning Appeals, Planning Commission, Town Council, Design Review Board, "
               "Historic District Preservation Commission"},
    {"slug": "charleston", "name": "Charleston", "gov": "City of Charleston",
     "data": "data/charleston/properties.json", "example": "e.g. 35 Broad St",
     "boards": "Board of Zoning Appeals (Zoning and Site Design), Planning Commission, City Council"},
]


def when(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def card(c):
    meta = json.load(open(os.path.join(ROOT, c["data"])))["meta"]
    n = sum(meta["cases"].values())
    s = c["slug"]
    return f"""
    <article class="city">
      <h2><a href="{s}/">{c['name']}</a></h2>
      <p class="facts"><b>{n:,}</b> zoning cases since {meta['first'][:4]} · latest meeting {when(meta['last'])}</p>
      <p class="boards">{html.escape(c['gov'])}: {html.escape(c['boards'])}</p>
      <form class="search" action="{s}/map/" role="search">
        <label class="label" for="q-{s}">Look up an address or case in {c['name']}</label>
        <div class="field"><input id="q-{s}" name="q" type="search" placeholder="{c['example']}" autocomplete="off"><button type="submit">Find</button></div>
      </form>
      <p class="go"><a href="{s}/map/">Open the map</a><a href="{s}/">{c['name']} home</a>{c.get('extra', '')}</p>
    </article>"""


def page():
    cards = "".join(card(c) for c in CITIES)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>if (location.search || location.hash) location.replace('/mount-pleasant/' + location.search + location.hash);</script>
<title>The Zoning Record · Mount Pleasant and Charleston, SC</title>
<meta name="description" content="Every zoning appeal, rezoning and design review in Mount Pleasant and Charleston, SC, read from the governments' own meeting records, on a map.">
<link rel="canonical" href="https://zoningrecord.com/">
<meta property="og:site_name" content="The Zoning Record">
<meta property="og:title" content="The Zoning Record">
<meta property="og:url" content="https://zoningrecord.com/">
<link rel="icon" href="/mount-pleasant/icons/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="apple-touch-icon" href="/mount-pleasant/icons/apple-touch-icon.png">
<meta name="theme-color" content="#f5f2ea">
<script type="application/ld+json">{{"@context":"https://schema.org","@graph":[{{"@type":"WebSite","@id":"https://zoningrecord.com/#website","name":"The Zoning Record","alternateName":["Zoning Record","zoningrecord.com"],"url":"https://zoningrecord.com/","publisher":{{"@id":"https://zoningrecord.com/#org"}}}},{{"@type":"Organization","@id":"https://zoningrecord.com/#org","name":"The Zoning Record","url":"https://zoningrecord.com/","logo":{{"@type":"ImageObject","url":"https://zoningrecord.com/mount-pleasant/icons/icon-512.png","width":512,"height":512}}}}]}}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600&family=Public+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<link rel="stylesheet" href="/mount-pleasant/landing.css">
<style>
.intro {{ padding: 64px 0 40px; border-bottom: 1px solid var(--ink); }}
.intro .lede {{ margin: 0; }}
.cities {{ display: grid; grid-template-columns: 1fr 1fr; gap: 48px; padding: 40px 0 64px; }}
.city {{ border-top: 3px solid var(--ink); padding-top: 16px; }}
.city h2 {{ font: 500 40px/1.1 var(--serif); letter-spacing: -.02em; margin: 0 0 12px; }}
.city h2 a {{ color: var(--ink); text-decoration: none; }}
.city h2 a:hover {{ text-decoration: underline; text-underline-offset: 6px; }}
.facts {{ font-size: 16px; color: var(--ink-2); margin: 0 0 6px; }}
.facts b {{ color: var(--ink); font-weight: 600; }}
.boards {{ font-size: 14px; color: var(--ink-3); margin: 0 0 24px; }}
.go {{ display: flex; flex-wrap: wrap; gap: 8px 24px; margin: 20px 0 0; font-weight: 500; }}
.go a {{ color: var(--marsh); }}
@media (max-width: 760px) {{
  .intro {{ padding: 36px 0 24px; }}
  .cities {{ grid-template-columns: 1fr; gap: 36px; padding: 24px 0 40px; }}
  .city h2 {{ font-size: 32px; }}
  .go a {{ padding: 8px 0; }}
}}
</style>
</head>
<body>
<header class="mast"><div class="wrap">
  <a class="logo" href="/"><svg class="mark" viewBox="0 0 64 64" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="4"><path d="M8 8H56V56H8Z"/><path d="M8 30H56M30 8V56"/></g><path class="lot" d="M32 32H54V54H32Z" fill="#2e5b3f"/></svg><span>The Zoning Record</span></a>
</div></header>
<main class="wrap">
  <section class="intro">
    <p class="kicker">The public record, made readable</p>
    <h1>Zoning decisions, by address.</h1>
    <p class="lede">Variances, rezonings and design reviews: what was asked, what was decided and where. Read from each government's own minutes and meeting results.</p>
  </section>
  <section class="cities" aria-label="Cities">{cards}
  </section>
</main>
<footer class="foot"><div class="wrap"><span>Independent project built from public meeting records. Not affiliated with any government. Not legal advice.</span><span><a href="https://github.com/fbrocca/boza">Method and data</a></span></div></footer>
<script>window.goatcounter = {{ path: function () {{ return location.pathname; }} }};</script>
<script data-goatcounter="https://fbrocca.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def main(site_root):
    with open(os.path.join(site_root, "index.html"), "w") as f:
        f.write(page())
    print(f"root: city picker at {site_root}/index.html")


if __name__ == "__main__":
    main(*sys.argv[1:])
