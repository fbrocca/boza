"""Build data/charleston/properties.json (the map's format) from the extracted Charleston records.

    python3 tools/charleston/build.py

Inputs (data/charleston/): bza-cases.json (extract.py), pc-cases.json (extract_pc.py),
council-events.json (extract_council.py), parcels.json (tools/parcels.py, Charleston County GIS).
Also writes minutes-text.json: for each hearing, the text of its item in the City's file with
owner and applicant lines removed, shown under "Minutes" on the map.

Grouping:
  - BZA: one case per application number; a deferral and the later decision share it.
  - Planning Commission items for the same parcel and the same kind within 18 months are one
    case; City Council zoning-map ordinances naming one of the case's parcels within 18 months
    after the Commission join it as later steps. Ordinances with no Commission item become a
    case of their own.
"""
import collections
import csv
import datetime
import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA = os.path.join(ROOT, "data", "charleston")
SRC = os.path.join(ROOT, "sources", "charleston")
BODY = {"bzaz": "BZA (Zoning)", "bzasd": "BZA (Site Design)", "pc": "Planning Commission", "council": "City Council"}
PARTY = re.compile(r"^\s*(Owners?|Applicants?|Appellants?|Property Owners?)(?:\b|(?=Applicant)).*$", re.I | re.M)


def load(name, default):
    p = os.path.join(DATA, name)
    return json.load(open(p)) if os.path.exists(p) else default


OWNED = re.compile(r"[^.]*\bowned\s+by\s+(?!the\s+City\b)[^.]*(?:\.|$)", re.I)
HONORIFIC = re.compile(r"\b(?:Mr|Mrs|Ms|Miss)\.?\s+[A-Z][A-Za-z'’-]+(?:\s+[A-Z][A-Za-z'’-]+)?")


def scrub_names(s):
    """Owner sentences ("This property is owned by ...") and named private individuals ("Mr. X") go."""
    s = re.sub(r"“[^”]*(?:”|$)", "", s or "")  # quoted speech, possibly over several lines
    s = re.sub(r"[^\n]*[A-Za-z.,!?]\s*[”\"][^\n]*", "", s)  # stray closing quotes (inch marks follow digits)
    s = re.sub(r"\b(?:Owner|Applicant|Appellant|Agent)s?(?:\s*/?\s*Applicants?)?\s*[-–:][^\n]*", "", s)  # 2015 "Owner-X/Applicant-Y"
    return HONORIFIC.sub("[name]", OWNED.sub("", s)).strip()


def days(a, b):
    return abs((datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days)


def fix_codes(s):
    return re.sub(r"\(([^)]*)\)", lambda m: "(" + m.group(1).upper() + ")", s) if s else s


def strip_parties(text):
    """Drop owner/applicant lines and the lines they wrap onto (up to the next blank line)."""
    out, skipping = [], False
    for ln in text.split("\n"):
        if PARTY.match(ln):
            skipping = True
            continue
        if skipping:
            if ln.strip() and not re.match(r"\s*(DECISION|MOTION|Request|On a motion|Mr\.|Ms\.|APPROVED|DISAPPROVED)\b", ln):
                continue
            skipping = False
        out.append(ln)
    return "\n".join(out)


_text_cache = {}


def source_text(url):
    if url not in _text_cache:
        _text_cache[url] = None
        f = FILES.get(url)
        if f and os.path.exists(os.path.join(SRC, f)):
            _text_cache[url] = open(os.path.join(SRC, f)).read()
    return _text_cache[url]


def excerpt_and_page(url, needle, length=1600):
    t = source_text(url)
    if not t or not needle:
        return None, 1
    i = t.find(needle)
    if i < 0:
        i = t.upper().find(needle.upper())
    if i < 0:
        return None, 1
    page = t.count("\f", 0, i) + 1
    start = t.rfind("\n", 0, i)
    back = start
    for _ in range(4):  # back up to the item's numbered first line
        prev = t.rfind("\n", 0, back)
        if prev < 0:
            break
        if re.match(r"\s*\d{1,2}\.\s", t[prev + 1: back]):
            start = prev
            break
        back = prev
    chunk = t[max(0, start): i + length]
    chunk = chunk.replace("\f", "\n")
    # "... in Charleston County. Owner: <names>" mid-line: put the party on its own line so it is dropped
    chunk = re.sub(r"(?<=\S)[ \t]+((?:Property )?(?:Owners?|Applicants?|Appellants?)\s*:)", r"\n\1", chunk)
    chunk = scrub_names(chunk)
    chunk = re.sub(r"\n[^\n]*\bminutes\b[^\n]*\bPage \d+[^\n]*", "", chunk)  # running page headers
    chunk = strip_parties(chunk)
    # Keep the item and its motion, never the discussion (speakers at public comment are residents).
    lines, kept, notes, seen_ord = chunk.split("\n"), [], False, False
    for k, ln in enumerate(lines):
        st = ln.strip()
        if k and re.match(r"^\S", ln) and not re.match(r"^(DECISION|MOTION|MADE BY|VOTE|NOTES|APPROVED|DISAPPROVED)", st):
            break
        if any(x.strip() for x in kept) and re.match(r"\d{1,2}\.\s", st):  # the next agenda item
            break
        is_ord = re.match(r"(\d{4}\s*[-–—]\s*\d{1,3}\s*[-–—]?\s+)?An ordinance\b", st, re.I)
        if is_ord and seen_ord:  # the next ordinance
            break
        if re.search(r"\bsaid\b\s*,?\s*[“\"]", st):  # Council floor discussion
            break
        if seen_ord and not st and re.search(r"classification\.|reading\)", "\n".join(kept[-4:]), re.I):
            break  # end of the ordinance paragraph
        seen_ord = seen_ord or bool(is_ord) or "ordinance" in st.lower()
        if st.startswith("NOTES"):  # discussion notes can name audience members
            notes = True
            continue
        if notes:
            if st and not re.match(r"(DECISION|MOTION|MADE BY|VOTE)\b", st):
                continue
            notes = False
        kept.append(ln)
    item = "\n".join(kept).strip()
    if seen_ord or re.search(r"\bbe\s+(?:re)?zoned\b|\bannex", item, re.I):  # Council titles end "... CLASSIFICATION. <OWNER NAMES>.": stop at the classification
        m = re.search(r"(?:classification|district\s+\d+)\s*\.", item, re.I)
        if m:
            item = item[:m.end()]
    mot = re.search(r"On a motion of [^.]*?Planning Commission[^.]*\.", t[i:i + 20000].replace("\n", " "))
    if mot and "DECISION:" not in item and "APPROVED" not in item:
        item += "\n\n" + re.sub(r"\s+", " ", mot.group(0))
    chunk = item
    chunk = re.sub(r"\n\s*\n\s*\n+", "\n\n", chunk).strip()
    return chunk, page


def main():
    global FILES
    FILES = {r["url"]: r["file"] for r in csv.DictReader(open(os.path.join(SRC, "index.csv"))) if r["file"]}
    bza, pc, council = load("bza-cases.json", []), load("pc-cases.json", []), load("council-events.json", [])
    since = os.environ.get("CHS_FROM", "2013")  # years before this are not published (formats not yet checked)
    bza, pc, council = ([x for x in lst if x["date"][:4] >= since] for lst in (bza, pc, council))
    parcels = load("parcels.json", {})
    texts = {}
    props = {}

    def prop_for(tms, address):
        pid = f"tms-{tms}"
        p = props.get(pid)
        if not p:
            p = props[pid] = {"id": pid, "tms": tms, "address": address, "cases": [], "hood": None}
            par = parcels.get(tms)
            if par:
                p.update({"lat": par["lat"], "lng": par["lng"], "acres": par.get("acres"), "rings": par["rings"], "geo": "parcel"})
                if not address and par.get("address"):
                    p["address"] = par["address"]
        if address and (not p["address"] or p["address"][0].isalpha()) and address[0].isdigit():
            p["address"] = address
        return p

    def event(board, date, decision, url, needle, ord_=None):
        eid_n = sum(1 for k in texts if k.startswith(f"{board}~{date}~"))
        text, page = excerpt_and_page(url, needle)
        return {"body": BODY[board], "date": date, "decision": decision, "town": url, "page": page,
                **({"ord": ord_} if ord_ else {}), "_text": text}

    # ---- BZA: group by application number
    by_case = collections.OrderedDict()
    open_by_req = {}  # files without application numbers (early 2026): same parcel and request within a year
    for c in sorted(bza, key=lambda c: c["date"]):
        if c["case"]:
            key = c["case"]
        else:
            rk = (c["tms"], re.sub(r"\W", "", c["request"].lower())[:80])
            prev = open_by_req.get(rk)
            key = prev[0] if prev and days(prev[1], c["date"]) <= 365 else f"{c['tms']}~{c['date']}"
            open_by_req[rk] = (key, c["date"])
        by_case.setdefault(key, []).append(c)
    for key, hs in by_case.items():
        last = hs[-1]
        tms = next((h["tms"] for h in reversed(hs) if h["tms"]), None)
        if not tms:
            continue
        p = prop_for(tms, last["address"])
        if last.get("hood") and not p["hood"]:
            p["hood"] = last["hood"]
        evs = []
        for h in hs:
            dec = h["status"] + (f" ({h['vote'][0]}-{h['vote'][1]})" if h.get("vote") and h["status"] not in ("Deferred", "Withdrawn") else "")
            if h["status"] == "See minutes" and h["source"] and FILES.get(h["source"], "").find("-agenda-") > 0 and h["date"] >= "2026-01-01":
                dec = "Heard; results not posted yet"
            evs.append(event(h["board"], h["date"], dec, h["source"], h["case"] or h["address"]))
        status = last["status"]
        if evs[-1]["decision"].startswith("Heard;"):
            status = "Results not posted"
        p["cases"].append({"board": "boza", "case": last["case"], "kind": last["kind"], "request": last["request"],
                           "status": status, "date": last["date"], "first": hs[0]["date"], "events": evs,
                           **({"zoned": last["zoned"]} if last.get("zoned") else {})})

    # ---- Planning Commission + Council
    pcases = []
    for it in sorted(pc, key=lambda c: c["date"]):
        for c in pcases:
            if c["tms"] == it["tms"] and c["kind"] == it["kind"] and days(c["items"][-1]["date"], it["date"]) <= 548:
                c["items"].append(it)
                break
        else:
            pcases.append({"tms": it["tms"], "kind": it["kind"], "items": [it], "council": []})
    used = set()
    for i, e in enumerate(sorted(council, key=lambda e: e["date"])):
        for c in pcases:
            alltms = {c["tms"], *[t for it in c["items"] for t in it.get("other_tms", [])]}
            if set(e["tms"]) & alltms and (c["items"][0]["date"] <= e["date"] or days(c["items"][0]["date"], e["date"]) <= 90) and days(c["items"][-1]["date"], e["date"]) <= 548:
                c["council"].append(e)
                used.add(id(e))
                break
    for e in council:
        if id(e) in used:
            continue
        for c in pcases:  # an ordinance with no Commission item: group its readings
            if not c["items"] and set(e["tms"]) & {c["tms"]} and days(c["council"][-1]["date"], e["date"]) <= 548:
                c["council"].append(e)
                break
        else:
            pcases.append({"tms": e["tms"][0], "kind": "Rezoning", "items": [], "council": [e]})
    for c in pcases:
        first = c["items"][0] if c["items"] else None
        last_it = c["items"][-1] if c["items"] else None
        addr = (last_it or {}).get("address") or (c["council"][0]["address"] if c["council"] else None)
        p = prop_for(c["tms"], addr)
        if last_it and last_it.get("hood") and not p["hood"]:
            p["hood"] = last_it["hood"]
        evs = [event("pc", it["date"], it["status"], it["source"], it["address"]) for it in c["items"]]
        for e in c["council"]:
            dec = {"Ratified": "Adopted (ratified)", "Third reading": "Passed third reading",
                   "Second reading": "Passed second reading", "First reading": "Passed first reading"}.get(e["reading"], e["reading"])
            evs.append(event("council", e["date"], dec, e["source"], (e.get("address") or "").upper()[:30] or e["tms"][0].replace("-", ""), e.get("ord")))
        status = last_it["status"] if last_it else "See minutes"
        reads = [e["reading"] for e in c["council"]]
        if "Ratified" in reads or "Third reading" in reads:
            status = "Adopted by Council"
        elif "Denied" in reads:
            status = "Denied by Council"
        elif reads and reads[-1] in ("First reading", "Second reading"):
            status = "Passed first reading"
        request = (last_it or {}).get("request") or ""
        if not request and c["council"]:
            e = c["council"][-1]
            request = f"Rezone {e['address'] or 'the property'}" + (f" from {fix_codes(e['from'])}" if e.get("from") else "") \
                + (f" to {fix_codes(e['to'])}" if e.get("to") else "")
        other = sorted({t for it in c["items"] for t in it.get("other_tms", [])} | {t for e in c["council"] for t in e["tms"]} - {c["tms"]})
        if other:
            p["other_tms"] = sorted(set(p.get("other_tms", [])) | set(other))
        dates = sorted(e["date"] for e in evs)
        p["cases"].append({"board": "planning", "case": None, "kind": c["kind"], "request": request, "status": status,
                           "date": dates[-1], "first": dates[0], "events": sorted(evs, key=lambda e: e["date"])})

    # ---- finish: ids, minutes text, sort
    out = []
    for p in props.values():
        for c in p["cases"]:  # last guard: no owner or applicant names in any request text
            c["request"] = re.sub(r"\s*\b(?:Property )?(?:Owners?|Applicants?|Appellants?|Agents?)\s*:.*?(?=\b(?:APPROVED|DENIED|DEFERRED|WITHDRAWN)\b|$)",
                                  " ", c["request"] or "", flags=re.S).strip()
            # page headers and staff discussion that follow the request in PC minutes
            c["request"] = re.split(r"\s*(?:City of Charleston Planning Commission|City Council minutes|\b(?:Mr|Ms|Mrs|Dr)\.\s+[A-Z][a-z]+\s+(?:explained|presented|reviewed|said|stated)|An additional public|(?:Staff|Applicant) Presentation|In Favor\s*:|Opposed\s*:|Public Comment|\bMeeting At \d|\b[A-Z][a-z]+ [A-Z][a-z]+ Said\b)",
                                    c["request"], flags=re.I)[0]
            c["request"] = re.sub(r"\s*Board of Zoning Appeals\s*[–-]\s*[\w ]+Agenda Page \d+|\s*AGENDA PAGE \d+", "", c["request"])
            c["request"] = re.sub(r"\s*Planning Commission \w+ \d{1,2}, \d{4} Page \d+", "", c["request"])
            if len(c["request"]) > 700:  # long requests: stop at a sentence end
                cut = c["request"].rfind(". ", 0, 700)
                c["request"] = c["request"][:cut + 1 if cut > 200 else 700].rstrip() + ("" if cut > 200 else "…")
            c["request"] = scrub_names(c["request"])
        p["cases"].sort(key=lambda c: c["date"], reverse=True)
        n = collections.Counter()
        for c in p["cases"]:
            for e in c["events"]:
                base = f"{p['id']}~{c['board']}~{c.get('case') or c['kind']}~{e['date']}"
                n[base] += 1
                e["id"] = base + (f"~{n[base]}" if n[base] > 1 else "")
                t = e.pop("_text")
                if t:
                    texts[e["id"]] = t
        p["date"] = p["cases"][0]["date"]
        p["address"] = re.sub(r"\.(?=[A-Za-z])", ". ", p["address"] or "")
        p["address"] = re.split(r"\s*\((?:TMS|approx|\d)|\s+Owners?\b|\s+Applicants?\b", p["address"], flags=re.I)[0].strip(" ,;:")
        if not p["address"]:
            p["address"] = f"TMS {p['tms']}"
        out.append(p)
    out.sort(key=lambda p: p["date"], reverse=True)
    allc = [c for p in out for c in p["cases"]]
    evd = sorted(e["date"] for c in allc for e in c["events"])
    meta = {"properties": len(out), "mapped": sum(1 for p in out if p.get("lat")),
            "cases": {"boza": sum(1 for c in allc if c["board"] == "boza"), "planning": sum(1 for c in allc if c["board"] == "planning"), "design": 0},
            "events": len(evd), "first": evd[0] if evd else None, "last": evd[-1] if evd else None,
            "events_with_docs": 0, "reviewed": 0, "corrected": 0}
    json.dump({"meta": meta, "properties": out}, open(os.path.join(DATA, "properties.json"), "w"), separators=(",", ":"))
    texts = {k: scrub_names(v) for k, v in texts.items()}
    # transcript passages (public hearings) are not excerpted; the event still links the PDF page
    texts = {k: v for k, v in texts.items()
             if v and not re.search(r"\b(?:said|continued|asked|recognized)\b|\[name\]|No one asked to speak", v)}
    json.dump(texts, open(os.path.join(DATA, "minutes-text.json"), "w"), separators=(",", ":"))
    st = collections.Counter(c["status"] for c in allc)
    print(f"properties {meta['properties']} (mapped {meta['mapped']}); cases {meta['cases']}; events {meta['events']} "
          f"{meta['first']}..{meta['last']}; minutes text {len(texts)}")
    print("statuses:", dict(st.most_common()))


if __name__ == "__main__":
    main()
