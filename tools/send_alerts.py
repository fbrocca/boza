"""Send zoning alerts and the Friday brief by email (daily, after tools/upcoming.py).

    python3 tools/send_alerts.py [--dry-run] [--brief | --no-brief]

Reads confirmed subscribers from DynamoDB (table zoningrecord-alerts; see alerts/lambda_function.py for
signup). Each follows all of Mount Pleasant, neighborhoods, or addresses (a quarter mile around each).

  Heads-up, any day: zoning items on agendas for upcoming meetings near what they follow, each item sent once.
  Brief, Fridays (Eastern time): "Coming up" (the next 8 days) and "Decided" (outcomes added to the record
    since the last brief, with the vote and the one-line reason from the minutes). Skipped when both are empty.

Which outcomes are new is kept in data/brief-state.json (committed by the workflow); on its first run the
file is seeded with everything already in the record, so nobody gets years of history.
Also retries confirmation emails that could not be sent at signup.

Emails go through Amazon SES from alerts@zoningrecord.com, with a one-click unsubscribe link and
List-Unsubscribe headers. Credentials come from the job's IAM role (GitHub OIDC); none are stored.
"""
import argparse
import base64
import datetime
import html
import json
import math
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from static_pages import prop_slug  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data")
STATE = os.path.join(DATA, "brief-state.json")
SITE = "https://zoningrecord.com/mount-pleasant/"
LINKS = SITE + "email/"  # confirm and unsubscribe links: a page on the site (email/index.html), not the AWS address
FN_URL = "https://f5lvprd64h7z6xbbsh42743zoe0hxagd.lambda-url.us-east-1.on.aws/"
SENDER = "The Zoning Record <alerts@zoningrecord.com>"
TABLE = "zoningrecord-alerts"
REGION = "us-east-1"
NEAR_M = 402  # a quarter mile
MINOR = {"Staff approval"}  # counted in the brief, not listed
E = lambda s: html.escape("" if s is None else str(s))  # noqa: E731
INK, MUTED, LINK = "#191b18", "#74776f", "#2e5b3f"


def token(email, tok):
    return base64.urlsafe_b64encode(email.encode()).decode().rstrip("=") + "." + tok


def item_key(m, it):
    return f"{m['date']}|{m['body']}|{it.get('case') or it['title']}"


def day(d):
    return datetime.date.fromisoformat(d).strftime("%A, %B %-d")


def short_day(d):
    return datetime.date.fromisoformat(d).strftime("%b %-d")


def plain(v):
    """DynamoDB attribute value to Python."""
    (t, x), = v.items()
    if t == "L":
        return [plain(i) for i in x]
    if t == "BOOL":
        return x
    if t == "N":
        return int(x)
    return x


def follows_of(s, key="follows", legacy="hoods"):
    """A subscriber's follows; records from before follows have neighborhood slugs instead."""
    f = s.get(key)
    if f:
        return f
    hoods = s.get(legacy) or ["all"]
    return ["all"] if "all" in hoods else [f"hood:{h}" for h in hoods]


def describe(follows, names=None):
    parts = []
    for f in follows:
        if f == "all":
            return "all of Mount Pleasant"
        if f.startswith("hood:"):
            slug, _, name = f[5:].partition("|")
            parts.append(name or (names or {}).get(slug, "a neighborhood"))
        elif f.startswith("addr:"):
            parts.append(f.split("|", 1)[1] + " and a quarter mile around it")
    return " and ".join(parts) or "all of Mount Pleasant"


def meters(a, b, c, d):
    k = math.pi / 180
    x, y = (d - b) * k * math.cos((a + c) / 2 * k), (c - a) * k
    return math.hypot(x, y) * 6371000


def matches(follows, lat, lng, hood):
    for f in follows:
        if f == "all":
            return True
        if f.startswith("hood:") and hood and f[5:].split("|")[0] == hood:
            return True
        if f.startswith("addr:") and lat is not None:
            la, lo = map(float, f[5:].split("|")[0].split(","))
            if meters(la, lo, lat, lng) <= NEAR_M:
                return True
    return False


def wrap(parts_h, unsub, why):
    foot = (f'<p style="font:12px sans-serif;color:{MUTED};margin-top:28px;border-top:1px solid #d6cfbd;padding-top:10px">'
            f'The Zoning Record · Mount Pleasant. Independent; not affiliated with the Town. Outcomes are read from the Town\'s minutes. '
            f'You get these because you follow {E(why)} at <a href="{SITE}" style="color:{MUTED}">zoningrecord.com</a>. '
            f'<a href="{E(unsub)}" style="color:{MUTED}">Unsubscribe</a></p>')
    return f'<div style="max-width:600px;color:{INK}">' + "".join(parts_h) + foot + "</div>"


def headers(unsub):
    """One-click unsubscribe (RFC 8058): mail apps POST to this URL, so it must be the function itself."""
    one_click = unsub.replace(LINKS, FN_URL)
    return [{"Name": "List-Unsubscribe", "Value": f"<{one_click}>"}, {"Name": "List-Unsubscribe-Post", "Value": "List-Unsubscribe=One-Click"}]


def h2(text):
    return f'<h2 style="font:500 19px Georgia,serif;margin:22px 0 6px;border-top:2px solid {INK};padding-top:10px">{E(text)}</h2>'


def confirm_email(email, tok, follows, names):
    link = f"{LINKS}?a=confirm&t={token(email, tok)}"
    where = describe(follows, names)
    text = (f"Confirm your zoning alerts\n\nYou asked to follow zoning in {where}: an email when the Town posts an agenda item there, "
            f"and a short brief on Fridays.\nConfirm here: {link}\n\nIf you didn't ask, ignore this email; nothing more will be sent.\n\nThe Zoning Record · {SITE}")
    body = (f'<p style="font:16px/1.5 Georgia,serif">You asked to follow zoning in {E(where)}: an email when the Town posts an agenda item there, and a short brief on Fridays.</p>'
            f'<p><a href="{E(link)}" style="background:{INK};color:#f5f2ea;padding:10px 18px;text-decoration:none;font:500 15px sans-serif">Confirm alerts</a></p>'
            f'<p style="font:13px sans-serif;color:{MUTED}">If you didn\'t ask, ignore this email; nothing more will be sent.<br>The Zoning Record · <a href="{SITE}">{SITE}</a></p>')
    return "Confirm your Mount Pleasant zoning alerts", text, body, None


def agenda_parts(groups):
    t, h = [], []
    for m, items in groups:
        when = f"{day(m['date'])}{', ' + m['time'] if m.get('time') else ''} · {m['label']}"
        t.append(when.upper())
        h.append(f'<p style="font:600 14px sans-serif;margin:14px 0 4px">{E(when)}</p>')
        for it, link in items:
            t.append(f"- {it['title']}{': ' + it['request'] if it.get('request') else ''}\n  {link}")
            h.append(f'<p style="font:15px/1.45 sans-serif;margin:6px 0"><a href="{E(link)}" style="color:{LINK};font-weight:600">{E(it["title"])}</a>'
                     f'{"<br>" + E(it["request"][:240]) if it.get("request") else ""}</p>')
        how = f"Comments due {m['deadline']}" if m.get("deadline") else "Public comment at the meeting"
        t.append(f"{how}. Agenda: {m['agenda']}\n")
        h.append(f'<p style="font:13px sans-serif;color:#4a4d47;margin:4px 0 10px">{E(how)}. <a href="{E(m["agenda"])}" style="color:{LINK}">Agenda</a></p>')
    return t, h


def alert_email(email, tok, groups, why):
    unsub = f"{LINKS}?a=unsub&t={token(email, tok)}"
    n = sum(len(items) for _, items in groups)
    subject = f"{n} zoning item{'s' if n != 1 else ''} coming up near what you follow"
    if why == "all of Mount Pleasant":
        subject = f"{n} zoning item{'s' if n != 1 else ''} coming up in Mount Pleasant"
    t, h = agenda_parts(groups)
    text = "\n".join(t) + f"\nYou get these because you follow {why} at {SITE}. Unsubscribe: {unsub}"
    return subject, text, wrap(h, unsub, why), headers(unsub)


def brief_email(email, tok, groups, decided, minor, why):
    unsub = f"{LINKS}?a=unsub&t={token(email, tok)}"
    n_up = sum(len(items) for _, items in groups)
    bits = ([f"{len(decided)} decided"] if decided else []) + ([f"{n_up} coming up"] if n_up else [])
    subject = "Zoning this week: " + ", ".join(bits)
    t, h = [], [f'<p style="font:16px/1.5 Georgia,serif;margin:0 0 4px">This week in Mount Pleasant zoning, for {E(why)}.</p>']
    if decided:
        t.append("DECIDED (minutes published this week)")
        h.append(h2("Decided"))
        h.append(f'<p style="font:13px sans-serif;color:{MUTED};margin:0 0 6px">Outcomes added to the record this week. The Town publishes minutes a few weeks after each meeting.</p>')
        for d in decided[:15]:
            vote = f", {d['vote']}" if d.get("vote") and d["vote"] not in ("n/a", "none") else ""
            line = f"{d['status']}{vote} · {d['kind']} · {d['board']} · {short_day(d['date'])}"
            t.append(f"- {d['address']}: {line}\n  {d['request']}" + (f"\n  Why: {d['why']}" if d.get("why") else "") + f"\n  {d['link']}")
            h.append(f'<p style="font:15px/1.45 sans-serif;margin:10px 0"><a href="{E(d["link"])}" style="color:{LINK};font-weight:600">{E(d["address"])}</a>'
                     f' <span style="color:{d["tone"]};font-weight:600">{E(d["status"])}{E(vote)}</span><br>'
                     f'<span style="color:#4a4d47">{E(d["request"][:200])}</span>'
                     + (f'<br><span style="font-size:14px">Why: {E(d["why"][:300])}</span>' if d.get("why") else "")
                     + f'<br><span style="font-size:12.5px;color:{MUTED}">{E(d["kind"])} · {E(d["board"])} · decided {E(short_day(d["date"]))}</span></p>')
        if len(decided) > 15:
            t.append(f"And {len(decided) - 15} more: {SITE}map/")
            h.append(f'<p style="font:14px sans-serif"><a href="{SITE}map/" style="color:{LINK}">And {len(decided) - 15} more on the map</a></p>')
    if minor:
        t.append(f"Plus {minor} minor staff approval{'s' if minor != 1 else ''} (roofs, fences, windows).")
        h.append(f'<p style="font:13px sans-serif;color:{MUTED}">Plus {minor} minor staff approval{"s" if minor != 1 else ""} (roofs, fences, windows).</p>')
    if groups:
        t.append("\nCOMING UP")
        h.append(h2("Coming up"))
        at, ah = agenda_parts(groups)
        t += at
        h += ah
    text = "\n".join(t) + f"\nYou get these because you follow {why} at {SITE}. Unsubscribe: {unsub}"
    return subject, text, wrap(h, unsub, why), headers(unsub)


TONE = {"Approved": "#2e6b45", "Denied": "#9a3324", "Withdrawn": MUTED, "Deferred": "#8a5a14"}


def tone(status):
    for k, v in TONE.items():
        if status.startswith(k):
            return v
    return INK


def outcomes(props):
    """Every case whose latest event carries a decision: {latest event id: case summary}."""
    out = {}
    for p in props.values():
        for c in p["cases"]:
            evs = [e for e in c["events"] if e.get("decision")]
            if not evs:
                continue
            e = max(evs, key=lambda x: x["date"])
            f = c.get("facts") or {}
            out[e["id"]] = {"address": p["address"], "status": c["status"], "kind": c["kind"], "board": e["body"], "date": e["date"],
                            "request": c.get("request") or "", "vote": f.get("vote"), "why": f.get("key_factor"), "tone": tone(c["status"]),
                            "link": f"{SITE}p/{prop_slug(p)}/", "lat": p.get("lat"), "lng": p.get("lng"), "pid": p["id"]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--brief", action="store_true", help="send the brief today whatever the weekday")
    g.add_argument("--no-brief", action="store_true")
    args = ap.parse_args()
    up = json.load(open(os.path.join(DATA, "upcoming.json")))
    nb = json.load(open(os.path.join(DATA, "neighborhoods.json")))
    props = {p["id"]: p for p in json.load(open(os.path.join(DATA, "properties.json")))["properties"]}
    names = {h["slug"]: h["name"] for h in nb["hoods"]}
    now = datetime.datetime.now(ZoneInfo("America/New_York"))
    today = now.date().isoformat()
    brief_day = args.brief or (now.weekday() == 4 and not args.no_brief)
    meets = [m for m in up.get("meetings", []) if m["date"] >= today]
    soon = [m for m in meets if m["date"] <= (now.date() + datetime.timedelta(days=8)).isoformat()]

    # Outcomes new since the last brief.
    all_out = outcomes(props)
    state = json.load(open(STATE)) if os.path.exists(STATE) else None
    new_out = [] if state is None else [v for k, v in all_out.items() if k not in set(state["seen"])]
    new_out.sort(key=lambda d: (d["date"], d["address"]), reverse=True)

    import boto3
    db, ses = boto3.client("dynamodb", region_name=REGION), boto3.client("sesv2", region_name=REGION)
    subs = []
    kw = {"TableName": TABLE}
    while True:
        r = db.scan(**kw)
        subs += [{k: plain(v) for k, v in it.items()} for it in r.get("Items", [])]
        if "LastEvaluatedKey" not in r:
            break
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
    sent = briefs = confirms = errors = 0

    def send(to, msg):
        subject, text, body, hdrs = msg
        simple = {"Subject": {"Data": subject}, "Body": {"Text": {"Data": text}, "Html": {"Data": body}}}
        if hdrs:
            simple["Headers"] = hdrs
        if args.dry_run:
            print(f"--- to {to}: {subject}\n{text}\n")
            return
        ses.send_email(FromEmailAddress=SENDER, Destination={"ToAddresses": [to]}, Content={"Simple": simple})

    def link_for(it, m):
        pid = it.get("property")
        return f"{SITE}p/{prop_slug(props[pid])}/" if pid in props else m["agenda"]

    def agenda_groups(follows, ms, skip=()):
        groups, keys = [], []
        for m in ms:
            items = []
            for it in m["items"]:
                if it.get("kind") in MINOR:  # staff approvals on an agenda are already decided
                    continue
                pid = it.get("property")
                p = props.get(pid) or {}
                lat, lng = it.get("lat") or p.get("lat"), it.get("lng") or p.get("lng")
                if not matches(follows, lat, lng, nb["assign"].get(pid) if pid else None):
                    continue
                k = item_key(m, it)
                if k in skip:
                    continue
                items.append((it, link_for(it, m)))
                keys.append(k)
            if items:
                groups.append((m, items))
        return groups, keys

    def update(email, expr, values):
        if not args.dry_run:
            db.update_item(TableName=TABLE, Key={"email": {"S": email}}, UpdateExpression=expr, ExpressionAttributeValues=values)

    for s in subs:
        email = s["email"]
        try:
            if not s.get("confirmed"):
                if s.get("confirm_status") == "unsent":
                    send(email, confirm_email(email, s.get("ctok") or s["tok"], follows_of(s, "pending_follows", "pending_hoods"), names))
                    update(email, "SET confirm_status = :s", {":s": {"S": "sent"}})
                    confirms += 1
                continue
            follows = follows_of(s)
            why = describe(follows, names)
            done = set(s.get("sent") or [])
            groups, new_keys = agenda_groups(follows, meets, done)
            if brief_day and s.get("last_brief") != today:
                decided = [d for d in new_out if d["kind"] not in MINOR and matches(follows, d["lat"], d["lng"], nb["assign"].get(d["pid"]))]
                minor = sum(1 for d in new_out if d["kind"] in MINOR and matches(follows, d["lat"], d["lng"], nb["assign"].get(d["pid"])))
                up_groups, up_keys = agenda_groups(follows, soon)
                later = [(m, items) for m, items in groups if m["date"] > soon[-1]["date"]] if soon else groups
                up_groups += later  # new items for meetings further out still belong in this email
                if decided or up_groups:
                    send(email, brief_email(email, s["tok"], up_groups, decided, minor, why))
                    keep = (list(done) + up_keys + new_keys)[-300:]
                    update(email, "SET last_brief = :d, sent = :k", {":d": {"S": today}, ":k": {"L": [{"S": k} for k in dict.fromkeys(keep)]}})
                    briefs += 1
                    continue
            if groups:
                send(email, alert_email(email, s["tok"], groups, why))
                keep = (list(done) + new_keys)[-300:]
                update(email, "SET sent = :k, last_alert = :d", {":k": {"L": [{"S": k} for k in keep]}, ":d": {"S": today}})
                sent += 1
        except Exception as e:  # one bad address must not stop the rest
            errors += 1
            print(f"alert to one subscriber failed: {type(e).__name__}: {str(e)[:160]}")

    # The outcomes now in the record are no longer new once a brief day has passed (or on the first run).
    if (brief_day or state is None) and not args.dry_run:
        json.dump({"updated": today, "seen": sorted(all_out)}, open(STATE, "w"), separators=(",", ":"))
    print(f"alerts: {len(subs)} subscribers ({sum(1 for s in subs if s.get('confirmed'))} confirmed), "
          f"{sent} alert emails, {briefs} briefs{' (brief day)' if brief_day else ''}, {confirms} confirmations sent, "
          f"{len(new_out)} new outcomes, {errors} errors")


if __name__ == "__main__":
    main()
