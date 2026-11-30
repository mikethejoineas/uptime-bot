import os, json, time, ssl, smtplib, hashlib, urllib.request, urllib.error
from email.message import EmailMessage
from datetime import datetime, timezone

SITES = [s.strip() for s in os.environ.get("SITES", "").splitlines() if s.strip()]
SMTP_USER = os.environ["SMTP_USER"]
SMTP_PASS = os.environ["SMTP_PASS"]
ALERT_TO = os.environ.get("ALERT_TO", SMTP_USER)
STATE_FILE = "state.json"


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


def main():
    try:
        state = json.load(open(STATE_FILE))
    except Exception:
        state = {}

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for url in SITES:
        key = hashlib.sha1(url.encode()).hexdigest()[:12]
        up, reason = is_up(url)
        prev = state.get(key)
        new = "up" if up else "down"
        print(f"{url}: {new} ({reason})")

        if new == "down" and prev != "down":
            send_email(f"🔴 DOWN: {url}", f"{url} is DOWN.\nReason: {reason}\nDetected: {now}")
        elif new == "up" and prev == "down":
            send_email(f"🟢 BACK UP: {url}", f"{url} is back up.\nRecovered: {now}")
        state[key] = new

    json.dump(state, open(STATE_FILE, "w"), indent=1)


main()
