# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright"]
# ///
"""
DriveTest slot checker (port of the Violentmonkey script).

Run once:   uv run drivetest_check.py --headed      (watch it work; use this to debug)
Scheduled:  uv run drivetest_check.py               (headless; launchd calls this)

Notifies (macOS notification + optional ntfy) only when a watched date is open,
and only once per new set of dates so a 20-minute schedule doesn't spam you.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

# ---------- config ----------
CFG = {
    "licence": os.environ.get("DT_LICENCE", ""),   # or export DT_LICENCE in the plist
    "expiry": os.environ.get("DT_EXPIRY", ""),     # YYYY-MM-DD
    "reschedule": True,
    "test_label": "Class G Road Test",
    "location": "Toronto Downsview",
    "ntfy_topic": os.environ.get("DT_NTFY", ""),   # optional private ntfy.sh topic
    "watch_months": ["December 2026"],
    "watch_dates": ["January 5, 2027", "January 12, 2027"],
}

HOME = Path.home() / ".drivetest"
HOME.mkdir(exist_ok=True)
STATE_FILE = HOME / "last_notified.json"
PROFILE_DIR = HOME / "profile"
SHOTS_DIR = HOME / "shots"
SHOTS_DIR.mkdir(exist_ok=True)

SIGNIN = "https://booking.drivetest.ca/Drivetest/signin"


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), "[drivetest]", *a, flush=True)


# ---------- notify ----------
def notify(title, body):
    log(title, body)
    body = body[:300]
    script = f'display notification {json.dumps(body)} with title {json.dumps(title)} sound name "Glass"'
    subprocess.run(["osascript", "-e", script], check=False)
    if CFG["ntfy_topic"]:
        req = urllib.request.Request(
            f"https://ntfy.sh/{CFG['ntfy_topic']}",
            data=body.encode(),
            headers={"Title": title, "Priority": "high"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=10)
        except Exception as e:
            log("ntfy failed:", e)


# ---------- helpers ----------
def wait_for(fn, timeout=30, what="element"):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(0.25)
    raise TimeoutError(f"Timed out waiting for {what}")


def btn_by_text(page, text):
    return page.get_by_role("button", name=re.compile(rf"^\s*{re.escape(text)}\s*$", re.I))


def click_when_ready(loc, timeout=30, what="button"):
    wait_for(lambda: loc.count() > 0 and loc.first.is_enabled(), timeout, what)
    loc.first.click()


# ---------- flow ----------
def sign_in(page):
    lic, exp = CFG["licence"], CFG["expiry"]
    if not lic or not exp:
        raise SystemExit("Set DT_LICENCE and DT_EXPIRY (see the plist) or edit CFG.")
    page.goto(SIGNIN, wait_until="domcontentloaded")
    page.locator("#licenseNumber").fill(lic, timeout=20000)

    exp_el = page.locator("#licenseExpiry")
    exp_el.click()
    page.keyboard.press("Meta+A")
    page.keyboard.press("Backspace")
    exp_el.press_sequentially(re.sub(r"\D", "", exp), delay=90)  # mask reformats per key
    log("expiry field reads:", exp_el.input_value())
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    exp_el.blur()

    submit = page.locator('button[aria-label="SUBMIT"]')
    wait_for(lambda: submit.count() and submit.first.is_enabled(), 20, "enabled SUBMIT")
    submit.first.click()


def go_to_calendar(page):
    if CFG["reschedule"]:
        resched = page.get_by_role("button", name=re.compile(r"^\s*reschedule test\s*$", re.I))
        page_btn = resched.and_(page.locator("button:not([class*='shadow-lg'])"))
        modal_btn = resched.and_(page.locator("button[class*='shadow-lg']"))
        dash = btn_by_text(page, "Dashboard")

        wait_for(lambda: page_btn.count() or dash.count(), 30, "Dashboard or RESCHEDULE TEST")
        if not page_btn.count():
            dash.first.click()
        click_when_ready(page_btn, 30, "RESCHEDULE TEST (dashboard)")
        click_when_ready(modal_btn, 15, "RESCHEDULE TEST (modal)")
    else:
        click_when_ready(btn_by_text(page, "Book a New Road Test"), 30, "Book a New Road Test")
        click_when_ready(page.locator(f'button[aria-label="{CFG["test_label"]}"]'), 30, "test class")
        page.wait_for_timeout(400)
        click_when_ready(btn_by_text(page, "CONTINUE"), 15, "CONTINUE")

    click_when_ready(page.locator(f'button[aria-label^="{CFG["location"]}"]'), 30, "location")
    page.wait_for_timeout(400)
    click_when_ready(btn_by_text(page, "CONTINUE"), 15, "CONTINUE")


DAY_RE = re.compile(r"^[A-Z]{3} (\w+) (\d+), (\d{4})$")


def read_days(page):
    raw = page.evaluate(
        """() => [...document.querySelectorAll('button[aria-label][aria-disabled]')]
              .map(b => [b.getAttribute('aria-label'), b.getAttribute('aria-disabled')])"""
    )
    out = []
    for label, disabled in raw:
        m = DAY_RE.match(label)
        if m:
            out.append(
                {
                    "date": f"{m[1]} {m[2]}, {m[3]}",
                    "month": f"{m[1]} {m[3]}",
                    "available": disabled == "false",
                }
            )
    return out


def heading(page):
    loc = page.locator('p[role="status"]')
    return (loc.first.inner_text().strip() if loc.count() else "")


def month_index(h):
    d = datetime.strptime("1 " + h, "%d %B %Y")
    return d.year * 12 + d.month


def scan_calendar(page):
    wait_for(lambda: len(read_days(page)) > 0, 30, "calendar days")
    page.wait_for_timeout(800)

    targets = set(CFG["watch_months"]) | {re.sub(r" \d+,", "", d) for d in CFG["watch_dates"]}
    visited, hits, all_avail = set(), [], []

    def scan():
        visited.add(heading(page))
        for d in read_days(page):
            if not d["available"]:
                continue
            all_avail.append(d["date"])
            if d["month"] in CFG["watch_months"] or d["date"] in CFG["watch_dates"]:
                hits.append(d["date"])
        log("scanned", heading(page))

    scan()
    for _ in range(6):
        nxt = next((t for t in sorted(targets) if t not in visited), None)
        if not nxt:
            break
        here = heading(page)
        back = month_index(nxt) < month_index(here)
        btn = page.locator(f'button[aria-label="{"Previous Month" if back else "Next Month"}"]')
        if not btn.count() or not btn.first.is_enabled():
            log("cannot navigate to", nxt)
            visited.add(nxt)
            continue
        btn.first.click()
        try:
            wait_for(lambda: heading(page) != here, 8, "month change")
        except TimeoutError:
            visited.add(nxt)
            continue
        page.wait_for_timeout(600)
        scan()

    log("all available dates:", " | ".join(all_avail) or "none")
    return sorted(set(hits))


def already_notified(hits):
    try:
        return set(json.loads(STATE_FILE.read_text())) == set(hits)
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    args = ap.parse_args()

    exe = os.environ.get("CHROMIUM_PATH") or None  # optional: point at an existing Chromium binary

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=not args.headed,
            executable_path=exe,
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(20000)
        try:
            sign_in(page)
            go_to_calendar(page)
            hits = scan_calendar(page)
            if hits:
                if already_notified(hits):
                    log("Same dates as last notification, staying quiet:", hits)
                else:
                    notify("DriveTest: matching date available!", f"{CFG['location']}: {', '.join(hits)}")
                    STATE_FILE.write_text(json.dumps(hits))
            else:
                log("No matching dates.")
                STATE_FILE.unlink(missing_ok=True)  # so a re-opened slot notifies again
        except Exception as e:
            shot = SHOTS_DIR / f"error-{datetime.now():%Y%m%d-%H%M%S}.png"
            try:
                page.screenshot(path=str(shot), full_page=True)
            except Exception:
                pass
            notify("DriveTest script failed", f"{e} (screenshot: {shot})")
            sys.exit(1)
        finally:
            ctx.close()


if __name__ == "__main__":
    main()
