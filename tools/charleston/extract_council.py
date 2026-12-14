"""Read zoning-map ordinances out of City of Charleston City Council minutes.

    python3 tools/charleston/extract_council.py            # writes data/charleston/council-events.json
    python3 tools/charleston/extract_council.py FILE.txt   # print what one file holds

Council rezones land by ordinance, read three times and then ratified. In the minutes each
appears as the ordinance title, often with its number once passed:

  2026-176   AN ORDINANCE TO AMEND THE ZONING ORDINANCE OF THE CITY OF CHARLESTON BY
             CHANGING THE ZONE MAP ... SO THAT A PORTION OF 1176 & 1180 SAM RITTENBERG
             BOULEVARD (WEST ASHLEY) (APPROX. 0.68 AC.) (TMS #3520800016 & 3520800012)
             (COUNCIL DISTRICT 9), BE REZONED FROM SINGLE-FAMILY RESIDENTIAL (SR-1)
             CLASSIFICATION TO GENERAL BUSINESS (GB) CLASSIFICATION. THE PROPERTY IS OWNED BY ...

Which reading it got comes from the nearest preceding motion: "give first reading",
"received second reading", "immediately ratified", "deferred". The owner sentence that
closes each title is never kept.
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "sources", "charleston")

ORD = re.compile(r"(?:^|\n)\s*(?:(\d{4}\s*[-–—]\s*\d{1,3})\s*[-–—]?\s+)?AN ORDINANCE TO AMEND THE ZONING ORDINANCE(.{0,1600}?)CLASSIFICATION\s*\.", re.S | re.I)
TMS10 = re.compile(r"(?<!\d)(\d{3})\s*-?\s*(\d{2})\s*-?\s*(\d{2})\s*-?\s*(\d{3})(?!\d)")  # numbers wrap across lines in the minutes
READING = [
    (re.compile(r"ratified", re.I), "Ratified"),
    (re.compile(r"third reading", re.I), "Third reading"),
    (re.compile(r"second reading", re.I), "Second reading"),
    (re.compile(r"first reading", re.I), "First reading"),
    (re.compile(r"\bdefer", re.I), "Deferred"),
    (re.compile(r"\b(denied|failed|voted (?:down|against))", re.I), "Denied"),
]
PAGE = re.compile(r"\n\s*City Council minutes\s*\n\s*[A-Z][a-z]+ \d{1,2}, \d{4}\s+Page \d+\s*\n", re.I)


def reading_before(text, pos):
    window = text[max(0, pos - 2500):pos]
    best, at = None, -1
    for rx, label in READING:
        for m in rx.finditer(window):
            if m.start() > at:
                best, at = label, m.start()
    return best


def parse(text, date, url):
    text = PAGE.sub("\n", text)
    out = []
    for m in ORD.finditer(text):
        body = re.sub(r"\s+", " ", m.group(2))
        tms = [f"{a}-{b}-{c}-{d}" for a, b, c, d in TMS10.findall(body)]
        if not tms:
            continue
        addr = re.search(r"SO THAT (?:A PORTION OF )?(?:THE PROPERTY (?:LOCATED )?AT )?(.+?)\s*\(", body, re.I)
        frm = re.search(r"FROM (.+?) CLASSIFICATION", body, re.I)
        to = re.search(r"\bTO (.+?)$", body, re.I) if frm else re.search(r"BE ZONED (.+?)$", body, re.I)
        reading = reading_before(text, m.start())
        out.append({
            "date": date, "ord": re.sub(r"\s|[–—]", lambda x: "" if x.group().isspace() else "-", m.group(1)) if m.group(1) else None, "tms": tms,
            "address": addr.group(1).strip(" ,").title() if addr else None,
            "from": frm.group(1).strip().title() if frm else None,
            "to": to.group(1).strip().title() if to else None,
            "reading": reading or "Read", "source": url,
        })
    return out


def main():
    if len(sys.argv) > 1:
        for e in parse(open(sys.argv[1]).read(), "?", ""):
            print(json.dumps(e))
        return
    idx = list(csv.DictReader(open(os.path.join(SRC, "index.csv"))))
    out = []
    for r in idx:
        if r["board"] == "council" and r["file"] and r["kind"] == "minutes":
            out += parse(open(os.path.join(SRC, r["file"])).read(), r["date"], r["url"])
    os.makedirs(os.path.join(ROOT, "data", "charleston"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "charleston", "council-events.json"), "w"), indent=0)
    print(f"{len(out)} zoning-map ordinance readings")


if __name__ == "__main__":
    main()
