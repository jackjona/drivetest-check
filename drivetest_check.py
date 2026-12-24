# /// script
# requires-python = ">=3.11"
# dependencies = ["camoufox"]
# ///

"""
DriveTest Availability Checker
Browser: Camoufox
Package manager: uv
Platform: macOS

Visible browser:
    uv run drivetest_check.py --headed

Headless:
    uv run drivetest_check.py

Designed for launchd scheduling.

Notifications:
    - macOS notifications
    - Optional ntfy.sh

Only notifies when matching dates are available.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request

from datetime import datetime
from pathlib import Path

from camoucat.sync_api import Camoucat


# ============================================================
# CONFIGURATION
# ============================================================

CFG = {

    # DRIVER INFORMATION
    # Replace these two values with your actual information.
    # License Number is in XXXXXXXXXXXXXXX format (no dashes)
    # Expiry is in YYYY-MM-DD format ex. 2027-08-08 

    "licence": "",

    "expiry": "", 

    # BOOKING
    "reschedule": True, # True Uses the reschedule flow instead of standard new booking flow (set to False)

    "test_label": "Class G Road Test", # Can be set as G or G2

    "location": "Toronto Downsview", # DriveTest location, should match the map picker on the website

    # NOTIFICATIONS
    # Leave empty to disable ntfy.

    "ntfy_topic": "",

    # WATCH ENTIRE MONTHS
    "watch_months": [
        "December 2026",
    ],

    # WATCH SPECIFIC DATES
    "watch_dates": [
        "January 5, 2027",
        "January 12, 2027",
    ],
}


# ============================================================
# PATHS
# ============================================================

HOME = Path.home() / ".drivetest"

HOME.mkdir(parents=True, exist_ok=True)

STATE_FILE = HOME / "last_notified.json"

PROFILE_DIR = HOME / "camoufox_profile" # Persistent profile

SHOTS_DIR = HOME / "shots"

SHOTS_DIR.mkdir(parents=True, exist_ok=True)


SIGNIN = "https://booking.drivetest.ca/Drivetest/signin"


# ============================================================
# LOGGING
# ============================================================

def log(*args):

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print(
        timestamp,
        "[drivetest]",
        *args,
        flush=True
    )


# ============================================================
# NOTIFICATIONS
# ============================================================

def notify(title, body):

    log(title, body)

    body = body[:300]

    script = (
        f"display notification {json.dumps(body)} "
        f"with title {json.dumps(title)} "
        'sound name "Glass"'
    )

    subprocess.run(
        ["osascript", "-e", script],
        check=False
    )

    topic = CFG["ntfy_topic"]

    if topic:

        url = f"https://ntfy.sh/{topic}"

        request = urllib.request.Request(
            url,
            data=body.encode(),
            headers={
                "Title": title,
                "Priority": "high",
            },
            method="POST",
        )

        try:

            urllib.request.urlopen(
                request,
                timeout=10
            )

        except Exception as error:

            log("ntfy notification failed:", error)


# ============================================================
# WAIT HELPERS
# ============================================================

def wait_for(fn, timeout=30, what="element"):

    start = time.time()

    while time.time() - start < timeout:

        result = fn()

        if result:
            return result

        time.sleep(0.25)

    raise TimeoutError(
        f"Timed out waiting for {what}"
    )


def btn_by_text(page, text):

    pattern = re.compile(
        rf"^\s*{re.escape(text)}\s*$",
        re.I
    )

    return page.get_by_role(
        "button",
        name=pattern
    )


def click_when_ready(loc, timeout=30, what="button"):

    wait_for(
        lambda: loc.count() > 0
        and loc.first.is_enabled(),
        timeout,
        what
    )

    loc.first.click()


# ============================================================
# SIGN IN
# ============================================================

def sign_in(page):

    licence = CFG["licence"]
    expiry = CFG["expiry"]

    if not licence or not expiry:
        raise ValueError(
            "Enter licence and expiry in CFG."
        )

    log("Opening DriveTest sign-in page")

    page.goto(
        SIGNIN,
        wait_until="domcontentloaded"
    )

    # ---------------------------------------
    # CHECK EXISTING LOGIN
    # ---------------------------------------

    log("Checking login status")

    wait_for(
        lambda: (
            "/dashboard" in page.url.lower()
            or page.locator("#licenseNumber").count() > 0
        ),
        timeout=15,
        what="dashboard or login form"
    )

    if "/dashboard" in page.url.lower():

        log("Already authenticated")

        return

    # ---------------------------------------
    # NORMAL LOGIN
    # ---------------------------------------

    log("Login required")

    page.locator("#licenseNumber").fill(
        licence,
        timeout=20000
    )

    expiry_element = page.locator(
        "#licenseExpiry"
    )

    expiry_element.click()

    page.keyboard.press("Meta+A")
    page.keyboard.press("Backspace")

    expiry_digits = re.sub(
        r"\D",
        "",
        expiry
    )

    expiry_element.press_sequentially(
        expiry_digits,
        delay=90
    )

    # Dismiss the date picker
    page.keyboard.press("Escape")
    page.keyboard.press("Tab")

    page.wait_for_timeout(500)

    submit = page.get_by_role(
        "button",
        name=re.compile(r"^submit$", re.I)
    )

    submit.first.click(timeout=15000)

    log("Sign-in submitted")

# ============================================================
# NAVIGATE TO CALENDAR
# ============================================================

def go_to_calendar(page):

    log("Navigating to booking calendar")

    if CFG["reschedule"]:

        reschedule = page.get_by_role(
            "button",
            name=re.compile(
                r"^\s*reschedule test\s*$",
                re.I
            )
        )

        page_button = reschedule.and_(
            page.locator(
                "button:not([class*='shadow-lg'])"
            )
        )

        modal_button = reschedule.and_(
            page.locator(
                "button[class*='shadow-lg']"
            )
        )

        dashboard = btn_by_text(
            page,
            "Dashboard"
        )

        wait_for(
            lambda: page_button.count()
            or dashboard.count(),
            30,
            "Dashboard or Reschedule Test"
        )

        if not page_button.count():

            dashboard.first.click()

        click_when_ready(
            page_button,
            30,
            "Reschedule Test"
        )

        click_when_ready(
            modal_button,
            15,
            "Confirm Reschedule"
        )

    else:

        click_when_ready(
            btn_by_text(
                page,
                "Book a New Road Test"
            ),
            30,
            "Book a New Road Test"
        )

        test_label = CFG["test_label"]

        click_when_ready(
            page.locator(
                f'button[aria-label="{test_label}"]'
            ),
            30,
            "Test class"
        )

        page.wait_for_timeout(400)

        click_when_ready(
            btn_by_text(page, "CONTINUE"),
            15,
            "Continue"
        )

    # Location
    location = CFG["location"]

    click_when_ready(
        page.locator(
            f'button[aria-label^="{location}"]'
        ),
        30,
        "DriveTest location"
    )

    page.wait_for_timeout(400)

    click_when_ready(
        btn_by_text(page, "CONTINUE"),
        15,
        "Continue"
    )

    log("Calendar opened")


# ============================================================
# CALENDAR READING
# ============================================================

DAY_RE = re.compile(
    r"^[A-Z]{3} (\w+) (\d+), (\d{4})$"
)


def read_days(page):

    raw = page.evaluate(
        """
        () => [
            ...document.querySelectorAll(
                'button[aria-label][aria-disabled]'
            )
        ].map(button => [
            button.getAttribute('aria-label'),
            button.getAttribute('aria-disabled')
        ])
        """
    )

    days = []

    for label, disabled in raw:

        if not label:
            continue

        match = DAY_RE.match(label)

        if not match:
            continue

        month, day, year = match.groups()

        days.append({

            "date": f"{month} {day}, {year}",

            "month": f"{month} {year}",

            "available": disabled == "false",

        })

    return days


def heading(page):

    locator = page.locator(
        'p[role="status"]'
    )

    if locator.count():

        return locator.first.inner_text().strip()

    return ""


def month_index(month):

    date = datetime.strptime(
        "1 " + month,
        "%d %B %Y"
    )

    return date.year * 12 + date.month


# ============================================================
# CALENDAR SCANNING
# ============================================================

def scan_calendar(page):

    log("Scanning calendar")

    wait_for(
        lambda: len(read_days(page)) > 0,
        30,
        "Calendar days"
    )

    page.wait_for_timeout(800)

    # Normalize all month names
    watch_months = {
        month.strip().title()
        for month in CFG["watch_months"]
    }

    watch_dates = set(CFG["watch_dates"])

    target_months = set(watch_months)

    for date_string in watch_dates:

        date = datetime.strptime(
            date_string,
            "%B %d, %Y"
        )

        target_months.add(
            date.strftime("%B %Y")
        )

    hits = set()
    all_available = set()
    scanned_months = set()

    def current_month():

        return heading(page).strip().title()

    def scan():

        month = current_month()

        # Avoid scanning the same month twice
        if month in scanned_months:
            return

        scanned_months.add(month)

        for day in read_days(page):

            if not day["available"]:
                continue

            all_available.add(day["date"])

            day_month = day["month"].strip().title()

            if (
                day_month in watch_months
                or day["date"] in watch_dates
            ):
                hits.add(day["date"])

        log("Scanned:", month)

    # Scan current month
    scan()

    # Visit target months in chronological order
    for target in sorted(
        target_months,
        key=month_index
    ):

        steps = 0

        while current_month() != target:

            # Safety limit
            if steps >= 12:

                log(
                    "Navigation limit reached for:",
                    target
                )

                break

            here = current_month()

            if not here:

                log("Cannot determine calendar month")
                break

            if month_index(target) < month_index(here):

                direction = "Previous Month"

            else:

                direction = "Next Month"

            button = page.locator(
                f'button[aria-label="{direction}"]'
            )

            if not button.count():

                log(
                    "Navigation button missing:",
                    direction
                )

                break

            if not button.first.is_enabled():

                log(
                    "Navigation disabled:",
                    direction
                )

                break

            button.first.click()

            wait_for(
                lambda: current_month() != here,
                8,
                "Calendar month change"
            )

            page.wait_for_timeout(500)

            scan()

            steps += 1

        # Scan target month if reached
        if current_month() == target:
            scan()

    # Results
    log(
        "All available dates:",
        " | ".join(sorted(all_available))
        or "none"
    )

    log(
        "Matching dates:",
        " | ".join(sorted(hits))
        or "none"
    )

    return sorted(hits)

# ============================================================
# DUPLICATE NOTIFICATION PREVENTION
# ============================================================

def already_notified(hits):

    try:

        previous = json.loads(
            STATE_FILE.read_text()
        )

        return set(previous) == set(hits)

    except Exception:

        return False


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--headed",
        action="store_true",
        help="Show browser window"
    )

    args = parser.parse_args()

    log("Starting DriveTest checker")

    log(
        "Browser mode:",
        "Headed" if args.headed else "Headless"
    )

    # Launch Camoufox.
    # Persistent profile saves browser session data.
    with Camoucat(
        headless=not args.headed,
        os="macos",
        canvas_noise=False,
        persistent_context=True,
        user_data_dir=str(PROFILE_DIR),
        viewport={
            "width": 1280,
            "height": 900
        },
    ) as ctx:

        page = (
            ctx.pages[0]
            if ctx.pages
            else ctx.new_page()
        )

        page.set_default_timeout(20000)

        try:

            # Sign in
            sign_in(page)

            # Open calendar
            go_to_calendar(page)

            # Check dates
            hits = scan_calendar(page)

            if hits:

                if already_notified(hits):

                    log(
                        "Already notified for:",
                        hits
                    )

                else:

                    title = (
                        "DriveTest: Matching Date Available!"
                    )

                    body = (
                        f"{CFG['location']}: "
                        f"{', '.join(hits)}"
                    )

                    notify(title, body)

                    STATE_FILE.write_text(
                        json.dumps(hits)
                    )

            else:

                log("No matching dates found")

                # Reset notification state so
                # reopened slots generate a new alert.

                STATE_FILE.unlink(
                    missing_ok=True
                )

            log("DriveTest check completed")

        except Exception as error:

            log("ERROR:", error)

            screenshot = SHOTS_DIR / (
                "error-"
                + datetime.now().strftime(
                    "%Y%m%d-%H%M%S"
                )
                + ".png"
            )

            try:

                page.screenshot(
                    path=str(screenshot),
                    full_page=True
                )

                log(
                    "Screenshot saved:",
                    screenshot
                )

            except Exception as screenshot_error:

                log(
                    "Screenshot failed:",
                    screenshot_error
                )

            notify(
                "DriveTest Script Failed",
                (
                    f"{error}. "
                    f"Screenshot: {screenshot}"
                )
            )

            sys.exit(1)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()
