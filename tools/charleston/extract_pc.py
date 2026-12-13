"""Read City of Charleston Planning Commission minutes into parcel items.

    python3 tools/charleston/extract_pc.py            # writes data/charleston/pc-cases.json
    python3 tools/charleston/extract_pc.py FILE.txt   # print the items read from one file

An item is a numbered entry under a section heading (REZONINGS, ZONINGS, PLANNED UNIT
DEVELOPMENT, SUBDIVISIONS ...) whose first lines carry a TMS number:

    1. 1346 5th Ave
       West Ashley | TMS# 4180500043| Council District 7 | Approx. 0.28 ac.
       Request zoning Single Family Residential (SR-2). Previously zoned Residential (R-4) ...
       Owner: ...                                            (never read)

The decision is the first motion after the item: "voted unanimously to approve the request
to rezone ...", or in the meeting report "Motion: Approval (7-0)". One motion often covers
several items listed before it. The Commission recommends rezonings to City Council, so an
approval there is shown as "Recommended approval".
"""
import csv
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "sources", "charleston")

TMS_RUN = re.compile(r"TMS\s*#?\s*:?\s*((?:\d{3}-?\d{2}-?\d{2}-?\d{3}|\d{10})(?:\s*(?:,|&|and)\s*(?:-?\d{3}\b|\d{3}-?\d{2}-?\d{2}-?\d{3}|\d{10}))*)", re.I)
ITEM = re.compile(r"^\s{0,10}(\d{1,2})\.\s+(\S.*)$")
PARTY = re.compile(r"^\s*(Owners?|Applicants?|Property Owners?)\b", re.I)
VOTE_SENT = re.compile(r"voted\s+(?:unanimously\s+)?(?:\(?\d+-\d+\)?\s+)?to\s+(recommend\s+)?(approv\w*|den\w*|disapprov\w*|defer\w*|withdr\w*|continu\w*)", re.I)
MOTION = re.compile(r"Motion:\s*(Approval|Approve|Denial|Deny|Disapproval|Deferral|Defer|Deferred|Withdrawn|Withdrawal)\b[^\n(]*(\((\d+)-(\d+)\))?", re.I)
WITHDRAWN_HEAD = re.compile(r"\b(WITHDRAWN|DEFERRED)\b")
# Area names the minutes put between the address and the TMS when both share one line
AREAS = ("West Ashley", "Johns Island", "James Island", "Daniel Island", "Cainhoy", "Peninsula", "Wando",
         "Thomas Island", "Clements Ferry", "Neck", "Upper Peninsula", "Downtown")
SECTION = re.compile(r"^\s{0,6}(?:[A-H]\.\s+)?([A-Z][A-Z &/,\-]{5,})\s*$")


def norm_tms(t):
    d = re.sub(r"\D", "", t)
    return f"{d[:3]}-{d[3:5]}-{d[5:7]}-{d[7:10]}" if len(d) == 10 else None


def tms_list(run):
    out, last = [], None
    for part in re.split(r"\s*(?:,|&|\band\b)\s*", run):
        part = part.strip()
        if re.fullmatch(r"-?\d{3}", part) and last:
            out.append(last[:-3] + part.lstrip("-"))
        else:
            n = norm_tms(part)
            if n:
                out.append(n)
                last = n
    return out


def kind_of(req, section):
    r = (req + " " + (section or "")).lower()
    if "planned unit" in r or "pud" in r:
        return "Planned unit development"
    if "subdivision" in r or "preliminary plat" in r or "lot development" in r and "concept" not in r:
        return "Subdivision"
    if "request zoning" in r or "previously zoned" in r or "in charleston county" in r and "rezone" not in r:
        return "Zoning of annexed land"
    if "rezon" in r:
        return "Rezoning"
    if "street" in r and ("name" in r or "abandon" in r or "closing" in r):
        return "Street naming or closing"
    return "Other"


def status_of(word, rec, kind):
    w = (word or "").lower()
    if w.startswith("withdr"):
        return "Withdrawn"
    if w.startswith(("defer", "continu")):
        return "Deferred"
    recommends = kind in ("Rezoning", "Zoning of annexed land", "Planned unit development") or rec
    if w.startswith(("den", "disapprov")):
        return "Recommended denial" if recommends else "Denied"
    if w.startswith("approv"):
        return "Recommended approval" if recommends else "Approved"
    return "See minutes"


def parse(text, date, url):
    narrative = re.split(r"\n\s*MEETING REPORT\s*\n", text)[0]
    lines = [l.rstrip() for l in narrative.splitlines()]
    items, section = [], None
    i = 0
    while i < len(lines):
        ln = lines[i]
        sm = SECTION.match(ln)
        if sm and not ITEM.match(ln):
            section = sm.group(1).strip()
        m = ITEM.match(ln)
        if m:
            head = "\n".join(lines[i:i + 5])
            tr = TMS_RUN.search(head)
            if tr:
                j = i + 1
                block = [ln]
                while j < len(lines) and not ITEM.match(lines[j]) and not VOTE_SENT.search(" ".join(lines[j:j + 2])) \
                        and not re.match(r"^\s*On a motion", lines[j]) and not (SECTION.match(lines[j]) and lines[j].strip().isupper()):
                    block.append(lines[j])
                    j += 1
                items.append({"start": i, "end": j, "block": block, "section": section, "tms": tms_list(tr.group(1))})
                i = j
                continue
        i += 1
    out = []
    for k, it in enumerate(items):
        # the motion after this item (a motion closes the run of items before it)
        tail = "\n".join(lines[it["end"]: it["end"] + 60])
        nxt = items[k + 1]["start"] if k + 1 < len(items) else len(lines)
        vote = None
        for mm in VOTE_SENT.finditer("\n".join(lines[it["end"]:])):
            vote = mm
            break
        blk = it["block"]
        head = re.sub(r"^\s*\d+\.\s+", "", blk[0]).strip()
        addr = re.split(r"\s*\||\s+TMS", head)[0].strip(" .,")
        hood = None
        for a in AREAS:
            if addr.endswith(" " + a):
                addr, hood = addr[: -len(a)].strip(" .,"), a
                break
        for ln in ([] if hood else blk[:3]):
            if "TMS" in ln:
                pre = ln.split("TMS")[0].strip(" |")
                pre = pre.replace(addr, "").strip(" |") if addr in pre else pre
                hood = pre or None
                break
        req, on = [], False
        for ln in blk:
            s = ln.strip()
            if re.search(r"\bRequest", s) and not on:
                on = True
                s = s[s.index("Request"):] if "Request" in s else s
            if not on:
                continue
            if PARTY.match(s) or re.match(r"^[A-Z][a-z]+ \d{1,2}, \d{4}\s*\|", s):
                break
            req.append(s)
        request = re.sub(r"\s+", " ", " ".join(req)).strip()
        kind = kind_of(request, it["section"])
        word = rec = None
        if WITHDRAWN_HEAD.search(head):
            word = WITHDRAWN_HEAD.search(head).group(1)
        elif vote:
            word, rec = vote.group(2), vote.group(1)
        out.append({
            "board": "pc", "date": date, "case": None, "tms": it["tms"][0], "other_tms": it["tms"][1:],
            "address": addr, "hood": hood, "kind": kind, "request": request,
            "status": status_of(word, rec, kind), "source": url,
        })
    return out


def main():
    if len(sys.argv) > 1:
        for c in parse(open(sys.argv[1]).read(), "?", ""):
            print(json.dumps(c))
        return
    idx = list(csv.DictReader(open(os.path.join(SRC, "index.csv"))))
    out = []
    for r in idx:
        if r["board"] != "pc" or not r["file"] or r["kind"] != "minutes":
            continue
        out += parse(open(os.path.join(SRC, r["file"])).read(), r["date"], r["url"])
    os.makedirs(os.path.join(ROOT, "data", "charleston"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "charleston", "pc-cases.json"), "w"), indent=0)
    print(f"{len(out)} PC items; see minutes {sum(1 for c in out if c['status'] == 'See minutes')}")


if __name__ == "__main__":
    main()
