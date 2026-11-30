import os, json, time, ssl, smtplib, hashlib, urllib.request, urllib.error
from urllib.parse import urlparse
from email.message import EmailMessage
from datetime import datetime, timezone

SMTP_USER = os.environ["SMTP_USER"]
SMTP_PASS = os.environ["SMTP_PASS"]
ALERT_TO = os.environ.get("ALERT_TO") or SMTP_USER
STATE_FILE = "state.json"
STATUS_FILE = "status.json"
MAX_HISTORY = 288  # about 24 hours of 5-minute checks


def parse_sites(raw):
    """Each line is either 'https://site.com' or 'Name | https://site.com'."""
    sites = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if "|" in line:
            name, url = [p.strip() for p in line.split("|", 1)]
        else:
            url, name = line, urlparse(line).netloc or line
        sites.append((name, url))
    return sites


def is_up(url):
    """Try 3 times before calling a site down, to avoid false alarms."""
    reason = ""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 UptimeBot"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return True, f"HTTP {r.status}"
        except urllib.error.HTTPError as e:
            # 401/403/429 mean the server answered (often bot protection), so it's up
            if e.code < 500 and e.code not in (404, 410):
                return True, f"HTTP {e.code}"
            reason = f"HTTP {e.code}"
        except Exception as e:
            reason = f"{type(e).__name__}: {e}"
        if attempt < 2:
            time.sleep(10)
    return False, reason


def send_email(subject, body):
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, SMTP_USER, ALERT_TO
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(SMTP_USER, SMTP_PASS)
        s.send_message(msg)


def load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def main():
    sites = parse_sites(os.environ.get("SITES", ""))
    state = load(STATE_FILE, {})
    old = load(STATUS_FILE, {}).get("sites", {})
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%d %H:%M UTC")
    iso = now_dt.isoformat(timespec="seconds")
    out = {}

    for name, url in sites:
        key = hashlib.sha1(url.encode()).hexdigest()[:12]
        up, reason = is_up(url)
        prev = state.get(key)
        new = "up" if up else "down"
        print(f"{name} ({url}): {new} ({reason})")

        if new == "down" and prev != "down":
            send_email(f"🔴 DOWN: {name}", f"{name} ({url}) is DOWN.\nReason: {reason}\nDetected: {now}")
        elif new == "up" and prev == "down":
            send_email(f"🟢 BACK UP: {name}", f"{name} ({url}) is back up.\nRecovered: {now}")
        state[key] = new

        before = old.get(key, {})
        history = (before.get("history", []) + [1 if up else 0])[-MAX_HISTORY:]
        since = before.get("since", iso) if before.get("status") == new else iso
        out[key] = {
            "name": name, "status": new, "reason": "" if up else reason,
            "since": since, "history": history,
        }

    json.dump(state, open(STATE_FILE, "w"), indent=1)
    json.dump({"updated": iso, "sites": out}, open(STATUS_FILE, "w"), indent=1)


main()
