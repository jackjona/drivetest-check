# drivetest-check

A Python script that monitors Ontario DriveTest road test availability and sends notifications when matching dates become available.

Built with Camoucat (formerly Camoufox), uv, and designed for automated scheduling on macOS.

## Features

- Checks G and G2 road test availability
- Supports new bookings and rescheduling
- Monitors specific dates or entire months
- Headless and visible browser modes
- Persistent browser sessions
- macOS desktop notifications
- Optional ntfy.sh push notifications
- Duplicate notification prevention
- Automatic error screenshots
- Compatible with macOS launchd

## Requirements

- macOS
- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- [Camoufox](https://github.com/daijro/camoufox)

## Installation

Install uv:

```bash
brew install uv
```

Install the Camoufox browser:

```bash
uv run python -m camoufox fetch
```

Dependencies are managed automatically through the script's inline metadata.

## Configuration

Edit the `CFG` dictionary in `drivetest_check.py`:

```python
CFG = {
    "licence": "YOUR_LICENCE_NUMBER",
    "expiry": "2027-08-08",

    "reschedule": True,
    "test_label": "Class G Road Test",
    "location": "Toronto Downsview",

    "ntfy_topic": "",

    "watch_months": [
        "December 2026",
    ],

    "watch_dates": [
        "January 5, 2027",
        "January 12, 2027",
    ],
}
```

### Configuration Options

| Option | Description |
|--------|-------------|
| `licence` | Driver's licence number without dashes |
| `expiry` | Licence expiry date (`YYYY-MM-DD`) |
| `reschedule` | `True` to reschedule, `False` for new bookings |
| `test_label` | Road test class (G or G2) |
| `location` | DriveTest centre name |
| `ntfy_topic` | Optional ntfy.sh notification topic |
| `watch_months` | Entire months to monitor |
| `watch_dates` | Specific dates to monitor |

Both `watch_months` and `watch_dates` can be used simultaneously.

## Usage

### Headless Mode

```bash
uv run drivetest_check.py
```

### Visible Browser

```bash
uv run drivetest_check.py --headed
```

The script performs one availability check per execution and exits.

## Notifications

Notifications are sent when matching dates become available.

Supported methods:

- **macOS:** Native desktop notifications
- **ntfy.sh:** Optional push notifications

To enable ntfy.sh:

```python
"ntfy_topic": "your_unique_topic"
```

Subscribe to the same topic using the ntfy app.

Duplicate notifications are suppressed unless matching availability changes or previously unavailable slots reopen.

Script failures also trigger error notifications.

## Data Storage

Runtime files are stored in:

```text
~/.drivetest/
├── camoufox_profile/
├── last_notified.json
└── shots/
```

| Path | Purpose |
|------|---------|
| `camoufox_profile/` | Persistent browser session |
| `last_notified.json` | Notification history |
| `shots/` | Error screenshots |

## Automation

Designed for periodic execution using macOS `launchd`.

Each execution:

1. Opens DriveTest and signs in.
2. Navigates to the booking calendar.
3. Scans configured months and dates.
4. Identifies matching availability.
5. Sends notifications when appropriate.
6. Exits.

Schedule checks at reasonable intervals to avoid excessive requests.

## Disclaimer

This project is unofficial and is not affiliated with DriveTest or the Ontario government.

The script only checks appointment availability and **does not automatically book appointments**.
