"""Download decision records from the City of Charleston Agenda Center (CivicPlus).

    python3 tools/charleston/fetch.py [--from 2013] [--max-minutes 110]

Boards (Agenda Center category):
  bzaz     Board of Zoning Appeals, Zoning (3)
  bzasd    Board of Zoning Appeals, Site Design (2)
  pc       Planning Commission (5)
  council  City Council (7), minutes only

What is kept, as text (pdftotext -layout) in sources/charleston/<board>/:
  - the "Meeting Results" file (BZA, since about 2019) or, where a meeting has none,
    its agenda, which before 2019 was marked up with the results ("APPROVED XX")
  - posted minutes
Every row seen is listed in sources/charleston/index.csv (date, board, kind, title, url,
file), including files not downloaded (staff reports, image overviews, public comment),
so pages can link to the City's copy.

The City's robots.txt asks for a 10 second crawl delay; every request waits for it.
Files already present are never fetched again, so the script can be stopped and resumed.
Newest years first.
"""
import argparse
import csv
import datetime
import html
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

BASE = "https://www.charleston-sc.gov"
CATS = {"bzaz": 3, "bzasd": 2, "pc": 5, "council": 7}
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(ROOT, "sources", "charleston")
UA = {"User-Agent": "The Zoning Record (+https://zoningrecord.com/)"}
DELAY = 10
MAX_BYTES = 40_000_000  # Council packets can pass 100 MB; minutes are small
_last = [0.0]


def get(url, data=None, tries=5):
    for i in range(tries):
        wait = _last[0] + DELAY - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=180) as r:
                body = r.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise ValueError("file over size limit")
                return body
        except ValueError:
            raise
        except Exception as e:
            if i == tries - 1:
                raise
            print(f"  retry {i + 1} {url}: {e}", file=sys.stderr)
            time.sleep(10 * (i + 1))


def kind_of(title):
    t = title.lower()
    if "result" in t:
        return "results"
    if "staff" in t or "report" in t:
        return "staff"
    if "image" in t or "overview" in t:
        return "images"
    if "comment" in t:
        return "comment"
    if "slide" in t or "packet" in t or "appendi" in t:
        return "extra"
    return "agenda"


def year_rows(year, cat):
    body = urllib.parse.urlencode({"year": year, "catID": cat}).encode()
    page = get(f"{BASE}/AgendaCenter/UpdateCategoryList", data=body).decode("utf-8", "replace")
    for r in re.split(r'<tr id="row', page)[1:]:
        m = re.search(r'aria-label="Agenda for ([^"]+)"', r)
        if not m:
            continue
        date = datetime.datetime.strptime(m.group(1).strip(), "%B %d, %Y").strftime("%Y-%m-%d")
        t = re.search(r'href="/AgendaCenter/ViewFile/Agenda/[^"]+"[^>]*>\s*(.*?)\s*</a>', r, re.S)
        title = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t.group(1)))).strip() if t else ""
        ag = re.search(r'href="(/AgendaCenter/ViewFile/Agenda/_[^"?]+)"', r)
        mins = re.search(r'href="(/AgendaCenter/ViewFile/Minutes/_[^"?]+)"', r)
        if ag:
            yield {"date": date, "kind": kind_of(title), "title": title, "url": BASE + ag.group(1)}
        if mins:
            yield {"date": date, "kind": "minutes", "title": title, "url": BASE + mins.group(1)}


def to_text(pdf):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True).stdout


def load_index():
    path = os.path.join(OUT, "index.csv")
    if not os.path.exists(path):
        return {}
    with open(path, newline="") as f:
        return {r["url"]: r for r in csv.DictReader(f)}


def save_index(idx):
    rows = sorted(idx.values(), key=lambda r: (r["date"], r["board"], r["kind"], r["url"]), reverse=True)
    tmp = os.path.join(OUT, "index.csv.tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "board", "kind", "title", "url", "file"])
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, os.path.join(OUT, "index.csv"))


def wanted(board, rows):
    """Which rows of one meeting to download."""
    if board == "council":
        return [r for r in rows if r["kind"] == "minutes"]
    keep = [r for r in rows if r["kind"] in ("results", "minutes")]
    if board in ("bzaz", "bzasd") and not any(r["kind"] == "results" for r in rows):
        keep += [r for r in rows if r["kind"] == "agenda"]
    if board == "pc" and not any(r["kind"] == "minutes" for r in rows):
        keep += [r for r in rows if r["kind"] in ("results", "agenda")]
    return keep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="first", type=int, default=2013)
    ap.add_argument("--max-minutes", type=float, default=0, help="stop after this long (0: no limit)")
    a = ap.parse_args()
    stop = time.time() + a.max_minutes * 60 if a.max_minutes else None
    os.makedirs(OUT, exist_ok=True)
    idx = load_index()
    today = datetime.date.today()
    new = 0
    for year in range(today.year, a.first - 1, -1):
        for board, cat in CATS.items():
            if stop and time.time() > stop:
                save_index(idx)
                print(f"time limit: {new} new files")
                return
            try:
                rows = list(year_rows(year, cat))
            except Exception as e:
                print(f"{board} {year}: listing failed: {e}", file=sys.stderr)
                continue
            by_date = {}
            for r in rows:
                r["board"] = board
                old = idx.get(r["url"], {})
                r["file"] = old.get("file", "")
                idx[r["url"]] = r
                by_date.setdefault(r["date"], []).append(r)
            os.makedirs(os.path.join(OUT, board), exist_ok=True)
            for date, mrows in sorted(by_date.items(), reverse=True):
                if date > today.isoformat():
                    continue
                for r in wanted(board, mrows):
                    if r["file"] and os.path.exists(os.path.join(OUT, r["file"])):
                        continue
                    fid = r["url"].rsplit("-", 1)[1]
                    name = f"{board}/{date}-{r['kind']}-{fid}.txt"
                    if stop and time.time() > stop:
                        save_index(idx)
                        print(f"time limit: {new} new files")
                        return
                    try:
                        pdf = get(r["url"])
                    except Exception as e:
                        print(f"  skip {r['url']}: {e}", file=sys.stderr)
                        continue
                    if not pdf.startswith(b"%PDF"):
                        print(f"  not a PDF: {r['url']}", file=sys.stderr)
                        continue
                    text = to_text(pdf)
                    if len(text.strip()) < 200:
                        print(f"  no text layer: {r['url']}", file=sys.stderr)
                    with open(os.path.join(OUT, name), "w") as f:
                        f.write(text)
                    r["file"] = name
                    new += 1
                    if new % 10 == 0:
                        save_index(idx)
                        print(f"  {new} files ({board} {date})", flush=True)
            save_index(idx)
            print(f"{board} {year}: {len(by_date)} meetings", flush=True)
    save_index(idx)
    print(f"done: {new} new files")


if __name__ == "__main__":
    main()
