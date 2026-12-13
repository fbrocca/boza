"""Read City of Charleston Board of Zoning Appeals decision records into cases.

    python3 tools/charleston/extract.py            # writes data/charleston/bza-cases.json
    python3 tools/charleston/extract.py FILE.txt   # print the cases read from one file

Sources: sources/charleston/{bzaz,bzasd}/*.txt (tools/charleston/fetch.py), each the text of a
"Meeting Results" file or, before about 2019, the agenda marked up with the results.

Two layouts:
  current   1. 35 Broad St.
               Charlestowne| Council District 8 | TMS# 458-09-03-122
               Zoned: LB | BZA2026-002464
               Request Special Exception under Sec. 54-110.f. ...
               Owners: ...  Applicant: ...           (never read)
               DECISION: APPROVED
               MOTION: Approval
  older     1.   47 QUEEN ST. (FRENCH QUARTER) (458-09-01-047)      APP. NO. 1312-17-B1
               Request variance from Sec. 54-301 ...
               Zoned SR-5.
               Owner-...                              (never read)
               APPROVED XX   WITHDRAWN 0   DISAPPROVED 0   DEFERRED 0
               MOTION: Approval.

Owner and applicant lines are skipped and nothing after "Owner"/"Applicant" is kept: the
site shows no names.
"""
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "sources", "charleston")
BODY = {"bzaz": "Board of Zoning Appeals (Zoning)", "bzasd": "Board of Zoning Appeals (Site Design)"}

TMS_RE = re.compile(r"\b(\d{3})-?(\d{2})-?(\d{2})-?(\d{3})\b")
ITEM_RE = re.compile(r"^\s{0,8}(\d{1,2})\.\s+(\S.*)$")
OLD_HEAD_RE = re.compile(r"APP\.?\s*NO\.?\s*([0-9]{4}-[0-9]{2}-[A-Z][0-9]+)", re.I)
NEW_CASE_RE = re.compile(r"\b(BZA(?:-?SD|-?Z)?\s?\d{4}-\d{4,7})\b", re.I)
PAGE_RE = re.compile(r"^(BOARD OF ZONING APPEALS|Board of Zoning Appeals|Meeting Results|PAGE \d+|\s*Page \d+)", re.I)
PARTY_RE = re.compile(r"^\s*(Owners?|Applicants?|Appellants?)\b", re.I)
BOX_RE = re.compile(r"\b(APPROVED|DISAPPROVED|WITHDRAWN|DEFERRED)\s+(XX?|0)\b")


def tms_of(s):
    m = TMS_RE.search(s)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}-{m.group(4)}" if m else None


def clean_lines(text):
    out = []
    for ln in text.splitlines():
        if PAGE_RE.match(ln.strip()) and len(ln.strip()) < 90:
            continue
        out.append(ln.rstrip())
    return out


def kind_of(req):
    r = req.lower()
    if "extension" in r and "vested" in r:
        return "Extension"
    if r.startswith("request reconsideration"):
        return "Reconsideration"
    if "special exception" in r and "variance" in r:
        return "Special exception and variance"
    if "special exception" in r:
        return "Special exception"
    if "use variance" in r:
        return "Use variance"
    if "variance" in r:
        return "Variance"
    if "appeal" in r:
        return "Appeal"
    return "Other"


def status_of(decision, motion):
    d = (decision or "").upper()
    m = (motion or "").lower()
    if "WITHDR" in d:
        return "Withdrawn"
    if "DEFER" in d or "CONTINU" in d:
        return "Deferred"
    if "DISAPPROV" in d or "DENI" in d or "DENY" in d:
        return "Denied"
    if "APPROV" in d:
        return "Approved with conditions" if "condition" in m else "Approved"
    return "See minutes"


def parse(text, board, date, url):
    lines = clean_lines(text)
    # split into numbered items
    items, cur = [], None
    for ln in lines:
        m = ITEM_RE.match(ln)
        if m and not re.match(r"^\s*\d+\.\s+(Review|Approval of|Adjourn)", ln, re.I):
            cur = [ln]
            items.append(cur)
        elif re.match(r"^\s{0,3}[A-H]\.\s+\S", ln):  # section heading
            cur = None
        elif cur is not None:
            cur.append(ln)
    cases = []
    for blk in items:
        head = re.sub(r"^\s*\d+\.\s+", "", blk[0]).strip()
        body = "\n".join(blk)
        hm = re.search(r"\b(WITHDRAWN|DEFERRED)\b", head)
        withdrawn_head = hm.group(1) if hm else None
        head = re.sub(r"\|?\s*\b(WITHDRAWN|DEFERRED)\b\s*\|?", " ", head).strip()
        tms = tms_of(body.split("Request")[0]) or tms_of(body)
        old = OLD_HEAD_RE.search(body)
        new = NEW_CASE_RE.search(body)
        case = (new.group(1).replace(" ", "").upper() if new else old.group(1).upper() if old else None)
        if not case and not tms:
            continue
        # address: head line before any "(" or "APP. NO."
        addr = re.split(r"\s{2,}|\(|APP\.?\s*NO", head)[0].strip(" .,")
        hood = None
        if old:
            pre = OLD_HEAD_RE.sub(" ", body.split("Request")[0])
            ps = re.findall(r"\(([^)]*)\)", re.sub(r"\s+", " ", re.sub(r"/\s+", "/", pre)))
            for p in ps:
                if not TMS_RE.search(p) and re.search(r"[A-Za-z]{3}", p) and not re.search(r"formerl", p, re.I):
                    hood = p.strip().title()
                    break
        else:
            for ln in blk[1:4]:
                if "|" in ln and ("District" in ln or "TMS" in ln):
                    hood = ln.split("|")[0].strip() or None
                    break
        zoned = re.search(r"Zoned:?\s*([A-Z][A-Z0-9\-\(\)/ ]{0,20}?)(?:\s*\||\.\s|\s*$|\s{2,})", body, re.M)
        # request: from first "Request" to first party line / decision box / zoned line (old layout)
        req_lines, on = [], False
        for ln in blk[1:]:
            s = ln.strip()
            if not on and re.match(r"^Request", s, re.I):
                on = True
            if not on:
                continue
            if PARTY_RE.match(s) or BOX_RE.search(s) or s.startswith("DECISION") or s.startswith("MOTION") \
                    or re.match(r"^Zoned\b", s):
                break
            req_lines.append(s)
        request = re.sub(r"\s+", " ", " ".join(req_lines)).strip()
        dec = re.search(r"DECISION:\s*((?:APPROVED|DISAPPROVED|DENIED|DEFERRED|WITHDRAWN|CONTINUED)[A-Z /]*)", body)
        decision = dec.group(1).strip() if dec else None
        if not decision and withdrawn_head:
            decision = withdrawn_head
        if not decision:
            for m in BOX_RE.finditer(body):
                if m.group(2).startswith("X"):
                    decision = m.group(1)
                    break
        mot = re.search(r"MOTION:\s*(.+?)(?:\n\s*\n|MADE BY)", body, re.S)
        motion = re.sub(r"\s+", " ", mot.group(1)).strip() if mot else ""
        vote = re.search(r"VOTE:?\s*FOR:?\s*(\d+)\s*AGAINST:?\s*(\d+)", body)
        cases.append({
            "board": board, "date": date, "case": case, "tms": tms, "address": re.sub(r"\bAnd\b", "and", addr.title()) if addr.isupper() else addr,
            "hood": hood, "zoned": zoned.group(1).strip() if zoned else None,
            "kind": kind_of(request), "request": request, "decision": decision,
            "status": status_of(decision, motion), "conditions": "condition" in motion.lower(),
            "vote": [int(vote.group(1)), int(vote.group(2))] if vote else None, "source": url,
        })
    return cases


def main():
    if len(sys.argv) > 1:
        for c in parse(open(sys.argv[1]).read(), "bzaz", "?", ""):
            print(json.dumps(c))
        return
    import csv
    idx = list(csv.DictReader(open(os.path.join(SRC, "index.csv"))))
    out = []
    for r in idx:
        if r["board"] not in BODY or not r["file"]:
            continue
        out += parse(open(os.path.join(SRC, r["file"])).read(), r["board"], r["date"], r["url"])
    os.makedirs(os.path.join(ROOT, "data", "charleston"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "charleston", "bza-cases.json"), "w"), indent=0)
    n = len(out)
    print(f"{n} BZA items; no TMS {sum(1 for c in out if not c['tms'])}; no decision {sum(1 for c in out if not c['decision'])}; "
          f"no case no. {sum(1 for c in out if not c['case'])}")


if __name__ == "__main__":
    main()
