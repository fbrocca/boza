"""Alerts signup endpoint (AWS Lambda, Python 3.12, function URL).

  POST {"email": ..., "follows": [{"type": "all"} | {"type": "hood", "slug", "name"} | {"type": "addr", "label", "lat", "lng"}],
        "source": "home", "website": ""}                                       -> subscribe; sends a confirmation email
       (older form {"hoods": ["old-village"] or ["all"]} still accepted)
  GET  ?a=confirm&t=<token>                                                       -> confirm the address
  GET  ?a=unsub&t=<token>                                                         -> unsubscribe (the record is deleted)
  POST ?a=unsub&t=<token>                                                         -> same, for one-click unsubscribe in mail apps

Subscribers live in DynamoDB (TABLE), keyed by email. What they follow is a list of strings: "all",
"hood:<slug>" or "addr:<lat>,<lng>|<label>" (an address and a quarter mile around it); records from before
follows have "hoods" instead, which tools/send_alerts.py reads the same way. A new follow is added on confirm. Nothing is sent to an address until it is confirmed
(double opt-in). If the confirmation email can't be sent (e.g. SES still in its sandbox), the record is
marked and tools/send_alerts.py retries it daily. Deployed by hand from this file; see README "Alerts".
"""
import base64
import html
import json
import os
import re
import secrets
import time

import boto3

TABLE = os.environ["TABLE"]
SENDER = os.environ["SENDER"]
SITE = os.environ.get("SITE", "https://zoningrecord.com/mount-pleasant/")
SELF = os.environ.get("SELF_URL", "")
# Links in emails point to this page on the site (email/index.html), which POSTs here with f=json:
# links to the sender's own domain, not to an AWS address, keep the emails out of spam folders.
LINKS = SITE + "email/"
JSON_MODE = False  # set per request
db = boto3.resource("dynamodb").Table(TABLE)
ses = boto3.client("sesv2")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}$")
SLUG_RE = re.compile(r"^[a-z0-9-]{1,60}$")
SOURCE_RE = re.compile(r"^[a-z-]{1,20}$")


def follow_key(f):
    """A follow from the signup form as its stored string, or None if it isn't valid."""
    if not isinstance(f, dict):
        return None
    t = f.get("type")
    if t == "all":
        return "all"
    if t == "hood" and SLUG_RE.match(str(f.get("slug", ""))):
        name = re.sub(r"[^\w .,'&-]", "", str(f.get("name") or ""))[:60]
        return f"hood:{f['slug']}" + (f"|{name}" if name else "")
    if t == "addr":
        try:
            lat, lng = float(f["lat"]), float(f["lng"])
        except (KeyError, TypeError, ValueError):
            return None
        label = re.sub(r"[^\w .,'&#/-]", "", str(f.get("label") or ""))[:80].strip()
        if label and 32.6 < lat < 33.2 and -80.2 < lng < -79.4:
            return f"addr:{lat:.5f},{lng:.5f}|{label}"
    return None


def describe(follows):
    """What a list of follows covers, in words."""
    parts = []
    for f in follows:
        if f == "all":
            return "all of Mount Pleasant"
        if f.startswith("hood:"):
            parts.append(f.split("|", 1)[1] if "|" in f else "a neighborhood")
        elif f.startswith("addr:"):
            parts.append(f.split("|", 1)[1] + " and a quarter mile around it")
    return " and ".join(parts) or "all of Mount Pleasant"


def page(title, body, status=200):
    if JSON_MODE:
        return {"statusCode": status, "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"ok": status < 400, "title": title, "message": re.sub(r"<[^>]+>", "", body)})}
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · The Zoning Record</title>
<style>body{{margin:0;background:#f5f2ea;color:#191b18;font:18px/1.5 Georgia,serif;display:grid;place-items:center;min-height:100vh;padding:0 16px}}
main{{max-width:520px;border-top:3px solid #191b18;padding-top:18px}}h1{{font-weight:500;font-size:32px;margin:0 0 10px}}a{{color:#2e5b3f}}</style></head>
<body><main><h1>{html.escape(title)}</h1><p>{body}</p><p><a href="{SITE}">The Zoning Record · Mount Pleasant</a></p></main></body></html>"""
    return {"statusCode": status, "headers": {"Content-Type": "text/html; charset=utf-8"}, "body": doc}


def token_for(email, tok):
    return base64.urlsafe_b64encode(email.encode()).decode().rstrip("=") + "." + tok


def parse_token(t):
    try:
        b64, tok = t.rsplit(".", 1)
        return base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode(), tok
    except Exception:
        return None, None


def send_confirm(email, tok, follows):
    link = f"{LINKS}?a=confirm&t={token_for(email, tok)}"
    where = describe(follows)
    text = (f"Confirm your zoning alerts\n\nYou asked to follow zoning in {where}: an email when the Town posts an agenda item there, and a short brief on Fridays.\n"
            f"Confirm here: {link}\n\nIf you didn't ask, ignore this email; nothing more will be sent.\n\nThe Zoning Record · {SITE}")
    body = (f'<p style="font:16px/1.5 Georgia,serif">You asked to follow zoning in {html.escape(where)}: an email when the Town posts an agenda item there, and a short brief on Fridays.</p>'
            f'<p><a href="{html.escape(link)}" style="background:#191b18;color:#f5f2ea;padding:10px 18px;text-decoration:none;font:500 15px sans-serif">Confirm alerts</a></p>'
            f'<p style="font:13px sans-serif;color:#74776f">If you didn\'t ask, ignore this email; nothing more will be sent.<br>The Zoning Record · <a href="{SITE}">{SITE}</a></p>')
    ses.send_email(FromEmailAddress=SENDER, Destination={"ToAddresses": [email]},
                   Content={"Simple": {"Subject": {"Data": "Confirm your Mount Pleasant zoning alerts"},
                                       "Body": {"Text": {"Data": text}, "Html": {"Data": body}}}})


def subscribe(evt):
    try:
        data = json.loads(evt.get("body") or "{}")
    except ValueError:
        return {"statusCode": 400, "body": json.dumps({"ok": False, "error": "bad request"})}
    if data.get("website"):  # honeypot field, invisible to people
        return {"statusCode": 200, "body": json.dumps({"ok": True})}
    email = str(data.get("email", "")).strip().lower()
    follows = [k for k in (follow_key(f) for f in (data.get("follows") or [])[:3]) if k]
    if not follows:  # older form: {"hoods": [...]}
        hoods = [h for h in data.get("hoods") or [] if isinstance(h, str) and SLUG_RE.match(h)][:60]
        follows = ["all"] if not hoods or "all" in hoods else [f"hood:{h}" for h in hoods]
    source = str(data.get("source") or "")
    source = source if SOURCE_RE.match(source) else "unknown"
    if not EMAIL_RE.match(email):
        return {"statusCode": 400, "body": json.dumps({"ok": False, "error": "Please enter a valid email address."})}
    now = int(time.time())
    item = db.get_item(Key={"email": email}).get("Item") or {}
    if now - int(item.get("confirm_sent", 0)) < 600:  # one confirmation email per address per 10 minutes
        return {"statusCode": 200, "body": json.dumps({"ok": True})}
    # Two tokens. ctok goes in the confirmation link and is replaced on every signup. tok goes in the
    # unsubscribe link of every alert and is set once: replacing it would break the unsubscribe links in
    # emails already sent (and anyone can submit someone else's address to this form).
    ctok = secrets.token_urlsafe(24)
    status = "sent"
    try:
        send_confirm(email, ctok, follows)
    except Exception:
        status = "unsent"
    db.update_item(Key={"email": email},
                   UpdateExpression="SET pending_follows = :p, pending_source = :src, ctok = :t, tok = if_not_exists(tok, :u), confirm_sent = :n, confirm_status = :s, "
                                    "created = if_not_exists(created, :n), confirmed = if_not_exists(confirmed, :f), #src = if_not_exists(#src, :src)",
                   ExpressionAttributeNames={"#src": "source"},
                   ExpressionAttributeValues={":p": follows, ":src": source, ":t": ctok, ":u": secrets.token_urlsafe(24), ":n": now, ":s": status, ":f": False})
    return {"statusCode": 200, "body": json.dumps({"ok": True})}


def by_token(t, confirm=False):
    """The subscriber a link's token belongs to, or None. Unsubscribe links carry tok; confirmation links
    carry ctok (tok for records signed up before ctok existed)."""
    email, tok = parse_token(t or "")
    if not email or not tok:
        return None
    item = db.get_item(Key={"email": email}).get("Item")
    if not item:
        return None
    want = str((item.get("ctok") or item.get("tok") or "") if confirm else (item.get("tok") or ""))
    return item if want and secrets.compare_digest(want.encode(), tok.encode()) else None


def lambda_handler(evt, ctx):
    global JSON_MODE
    method = evt.get("requestContext", {}).get("http", {}).get("method", "GET")
    q = evt.get("queryStringParameters") or {}
    JSON_MODE = q.get("f") == "json"  # from the site's email/ page
    # POST without a=confirm/unsub is a signup; one-click unsubscribe (RFC 8058) POSTs to the unsub link.
    if method == "POST" and q.get("a") not in ("unsub", "confirm"):
        return subscribe(evt)
    if q.get("a") == "confirm":
        item = by_token(q.get("t"), confirm=True)
        if not item:
            return page("Link expired", "This confirmation link is no longer valid. Sign up again from the map.", 404)
        had = list(item.get("follows") or [])
        if not had and item.get("confirmed"):  # confirmed before follows existed
            hoods = list(item.get("hoods") or ["all"])
            had = ["all"] if "all" in hoods else [f"hood:{h}" for h in hoods]
        new = list(item.get("pending_follows") or [])
        if not new and item.get("pending_hoods"):
            ph = list(item["pending_hoods"])
            new = ["all"] if "all" in ph else [f"hood:{h}" for h in ph]
        if not new and not (item.get("confirmed") and had):
            new = ["all"]  # signed up before follows existed
        # Opening the link a second time (nothing pending) changes nothing.
        follows = list(dict.fromkeys(had + new))[-20:]
        db.update_item(Key={"email": item["email"]}, UpdateExpression="SET confirmed = :t, follows = :f, confirmed_at = :n REMOVE pending_follows, pending_hoods",
                       ExpressionAttributeValues={":t": True, ":f": follows, ":n": int(time.time())})
        return page("You're following", f"You'll get an email when the Town posts an agenda item in {html.escape(describe(new or had))}, "
                    "and a short brief on Fridays with what's coming up and what was decided. Every email has a one-click unsubscribe link.")
    if q.get("a") == "unsub":
        item = by_token(q.get("t"))
        # Only say "unsubscribed" when this link matched a record and it was deleted: a link that doesn't
        # match may belong to someone who is still subscribed.
        stale = ("This link no longer works", "This unsubscribe link is not valid, or the address was already removed. "
                 "If you still get alerts, use the unsubscribe link in the most recent email.", 404)
        # A plain link click (GET) only asks: mail scanners open every link in an email, and must not
        # unsubscribe people. The button POSTs; mail apps' one-click unsubscribe POSTs directly.
        if method != "POST":
            if not item:
                return page(*stale)
            action = html.escape(f"{SELF}?a=unsub&t={q.get('t', '')}")
            return page("Unsubscribe from alerts?", f'You will stop getting zoning alerts and your address will be deleted.</p>'
                        f'<form method="post" action="{action}"><button style="background:#191b18;color:#f5f2ea;border:0;'
                        f'padding:10px 18px;font:500 15px sans-serif;cursor:pointer">Unsubscribe</button></form><p>')
        if not item:
            return page(*stale)
        db.delete_item(Key={"email": item["email"]})
        return page("Unsubscribed", "You won't get any more alerts. Your address has been deleted.")
    return page("The Zoning Record", "Nothing to see here.", 404)
