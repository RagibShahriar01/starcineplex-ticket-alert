#!/usr/bin/env python3
"""
Star Cineplex Ticket Release Alert (PC + Phone via ntfy.sh)
Watches Avengers: Doomsday showtimes for a target date (default: 2026-12-22).

Set NTFY_TOPIC via environment variable, a local .env file (gitignored), or --topic.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

MOVIE_ID = "644a3bb9-0dca-4b45-87b4-f86c90936dc5"
SHOWS_API_URL = f"https://api.kichole.com/inventory/api/shows?movieId={MOVIE_ID}"
BOOKING_URL = "https://starcineplex.com/movies/avengers-doomsday"
DEFAULT_DATE = "2026-12-22"
DEFAULT_INTERVAL = 60  # seconds
ALARM_SOUND = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"


def log(msg: str) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now}] {msg}", flush=True)


def load_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def write_github_output(key: str, value: str) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        try:
            with open(gh_out, "a", encoding="utf-8") as fh:
                fh.write(f"{key}={value}\n")
        except Exception as exc:
            log(f"Warning: failed to write GITHUB_OUTPUT: {exc}")


def fetch_shows() -> list[dict]:
    req = urllib.request.Request(
        SHOWS_API_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Origin": "https://starcineplex.com",
            "Referer": "https://starcineplex.com/",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"Unexpected API response type: {type(data).__name__}")
    return data


def find_matching_shows(shows: list[dict], target_date: str) -> list[dict]:
    return [
        s
        for s in shows
        if s.get("date") == target_date
        and str(s.get("status", "")).lower() == "selling"
    ]


def summarize_shows(matching: list[dict], target_date: str) -> tuple[str, str]:
    count = len(matching)
    venues = len({s.get("venueId") for s in matching if s.get("venueId")})
    formats = sorted({str(s.get("format")) for s in matching if s.get("format")})
    total_avail = sum(int(s.get("availableSeats") or 0) for s in matching)
    times = sorted({str(s.get("time")) for s in matching if s.get("time")})

    title = f"Avengers: Doomsday ({target_date}) TICKETS LIVE!"
    parts = [
        f"{count} show(s) across {venues} branch(es)",
        f"Formats: {', '.join(formats) if formats else 'N/A'}",
        f"Available seats: {total_avail}",
    ]
    if times:
        parts.append(f"Times: {', '.join(times[:6])}{'...' if len(times) > 6 else ''}")
    parts.append(f"Book now: {BOOKING_URL}")
    return title, "\n".join(parts)


def send_pc_notification(title: str, body: str) -> None:
    if shutil.which("notify-send"):
        try:
            subprocess.run(
                [
                    "notify-send",
                    "-u",
                    "critical",
                    "-t",
                    "0",
                    "-a",
                    "Star Cineplex Alert",
                    title,
                    body,
                ],
                check=False,
            )
            log("PC desktop notification sent.")
        except Exception as exc:
            log(f"Failed to send PC desktop notification: {exc}")
    else:
        log("notify-send not found; skipping PC popup.")


def play_pc_alarm(repeats: int = 3) -> None:
    if shutil.which("canberra-gtk-play"):
        for _ in range(repeats):
            if os.path.exists(ALARM_SOUND):
                subprocess.run(["canberra-gtk-play", "-f", ALARM_SOUND], check=False)
            else:
                subprocess.run(["canberra-gtk-play", "-i", "alarm-clock-elapsed"], check=False)
            time.sleep(0.4)
        log("PC alarm sound played.")
    elif shutil.which("paplay") and os.path.exists(ALARM_SOUND):
        for _ in range(repeats):
            subprocess.run(["paplay", ALARM_SOUND], check=False)
            time.sleep(0.4)
        log("PC alarm sound played.")
    else:
        print("\a\a\a", end="", flush=True)
        log("Audio player not found; triggered terminal bell.")


def open_booking_page() -> None:
    if shutil.which("xdg-open"):
        try:
            subprocess.Popen(
                ["xdg-open", BOOKING_URL],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log(f"Opened {BOOKING_URL} in browser.")
        except Exception as exc:
            log(f"Failed to open browser: {exc}")


def send_ntfy_notification(topic: str, title: str, body: str, priority: str = "urgent") -> bool:
    if not topic:
        log("NTFY_TOPIC is not set; skipping phone notification.")
        return False
    url = f"https://ntfy.sh/{topic}"
    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": "clapper,rotating_light,ticket",
        "Click": BOOKING_URL,
        "Actions": f"view, Open Star Cineplex, {BOOKING_URL}",
    }
    data = body.encode("utf-8")
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    log(f"Phone notification sent via ntfy.sh (HTTP {resp.status}).")
                    return True
        except Exception as exc:
            # Never log URL/topic in case logs are public (e.g. GitHub Actions)
            log(f"ntfy attempt {attempt}/3 failed: {type(exc).__name__}")
            time.sleep(2)
    return False


def trigger_alerts(
    topic: str,
    title: str,
    body: str,
    headless: bool,
    open_browser: bool,
    alarm_repeats: int,
) -> None:
    send_ntfy_notification(topic, title, body, priority="urgent")
    if not headless:
        send_pc_notification(title, body)
        if open_browser:
            open_booking_page()
        play_pc_alarm(repeats=alarm_repeats)


def main() -> int:
    load_dotenv(Path(__file__).resolve().parent / ".env")

    parser = argparse.ArgumentParser(
        description="Monitor Star Cineplex for Avengers: Doomsday tickets and alert PC + phone."
    )
    parser.add_argument("--date", default=DEFAULT_DATE, help=f"Target date YYYY-MM-DD (default: {DEFAULT_DATE})")
    parser.add_argument("--topic", default=os.environ.get("NTFY_TOPIC", ""), help="ntfy.sh topic (or set NTFY_TOPIC env)")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="Polling interval in seconds (min 30)")
    parser.add_argument("--duration", type=int, default=0, help="Stop cleanly after N seconds (0 = run forever)")
    parser.add_argument("--headless", action="store_true", help="Phone alert only (skip PC popup, audio, browser)")
    parser.add_argument("--once", action="store_true", help="Check once and exit")
    parser.add_argument("--test", action="store_true", help="Send a test alert now")
    parser.add_argument("--dry-run", action="store_true", help="Check API and print results without sending alerts")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser on alert")
    args = parser.parse_args()

    interval = max(30, args.interval)
    topic = args.topic.strip()

    if args.test:
        log("Sending TEST alert...")
        trigger_alerts(
            topic=topic,
            title="TEST: Star Cineplex Ticket Alert",
            body=f"Your alert for Avengers: Doomsday ({args.date}) is working!\n{BOOKING_URL}",
            headless=args.headless,
            open_browser=False,
            alarm_repeats=1,
        )
        return 0

    mode = "headless (phone only)" if args.headless else "PC + phone"
    dur_note = f", max {args.duration}s" if args.duration > 0 else ""
    log(f"Watching Star Cineplex for Avengers: Doomsday on {args.date} (every {interval}s{dur_note}, {mode})")
    log(f"Phone alerts via ntfy.sh: {'configured' if topic else 'NOT configured (set NTFY_TOPIC)'}")

    start_time = time.monotonic()

    while True:
        try:
            shows = fetch_shows()
            matching = find_matching_shows(shows, args.date)
            dates_live = sorted({s.get("date") for s in shows if str(s.get("status", "")).lower() == "selling"})

            if matching:
                title, body = summarize_shows(matching, args.date)
                log(f"FOUND! {title}\n{body}")
                write_github_output("tickets_found", "true")
                if not args.dry_run:
                    trigger_alerts(
                        topic=topic,
                        title=title,
                        body=body,
                        headless=args.headless,
                        open_browser=not args.no_open,
                        alarm_repeats=3,
                    )
                return 0
            else:
                other = [s for s in shows if s.get("date") == args.date]
                extra = f" ({len(other)} non-selling entries found)" if other else ""
                log(f"Not live yet for {args.date}{extra}. Live dates right now: {', '.join(dates_live)}")
        except urllib.error.HTTPError as exc:
            log(f"HTTP error {exc.code} fetching showtimes; will retry.")
        except Exception as exc:
            log(f"Error checking showtimes: {type(exc).__name__}: {exc}; will retry.")

        if args.once:
            write_github_output("tickets_found", "false")
            return 1

        if args.duration > 0:
            elapsed = time.monotonic() - start_time
            remaining = args.duration - elapsed
            if remaining <= 0:
                log("Run window completed; exiting cleanly for next scheduled run.")
                write_github_output("tickets_found", "false")
                return 0
            time.sleep(min(interval, remaining))
        else:
            time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main())
