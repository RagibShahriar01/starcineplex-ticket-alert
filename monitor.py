#!/usr/bin/env python3
"""
Star Cineplex Ticket Release Alert (PC + Phone via ntfy.sh)
Watches Avengers: Doomsday showtimes for a target date (default: 2026-12-22).

When tickets drop, keeps buzzing your phone AND ringing your PC until you tap
"STOP ALARM" on your phone notification or click "STOP ALARM" on your PC.

Set NTFY_TOPIC via environment variable, a local .env file (gitignored), or --topic.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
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
DEFAULT_BUZZ_INTERVAL = 10  # seconds between phone buzzes
DEFAULT_ALARM_TIMEOUT = 900  # 15 min max alarm safety cap
ALARM_SOUND = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"
SCRIPT_DIR = Path(__file__).resolve().parent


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


def send_ntfy_notification(
    topic: str,
    title: str,
    body: str,
    stop_topic: str = "",
    priority: str = "max",
) -> bool:
    if not topic:
        log("NTFY_TOPIC is not set; skipping phone notification.")
        return False

    url = f"https://ntfy.sh/{topic}"
    actions = []
    if stop_topic:
        actions.append(
            f"http, STOP ALARM, https://ntfy.sh/{stop_topic}, method=POST, body=STOP, clear=true"
        )
    actions.append(f"view, Open Star Cineplex, {BOOKING_URL}")

    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": "rotating_light,alarm_clock,ticket",
        "Click": BOOKING_URL,
        "Actions": "; ".join(actions),
    }
    data = body.encode("utf-8")
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception as exc:
            log(f"ntfy attempt {attempt}/3 failed: {type(exc).__name__}")
            time.sleep(2)
    return False


def publish_remote_stop(stop_topic: str) -> bool:
    if not stop_topic:
        return False
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(
                f"https://ntfy.sh/{stop_topic}",
                data=b"STOP",
                headers={"Priority": "min"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception as exc:
            log(f"Remote STOP publish attempt {attempt}/3 failed: {type(exc).__name__}")
            time.sleep(1.5)
    return False


def has_remote_stop(stop_topic: str) -> bool:
    """Check if the real alert for this date was already acknowledged via STOP ALARM."""
    if not stop_topic:
        return False
    try:
        req = urllib.request.Request(
            f"https://ntfy.sh/{stop_topic}/json?poll=1&since=all",
            headers={"Accept": "application/x-ndjson"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("event") == "message":
                    return True
    except Exception:
        pass
    return False


def watch_remote_stop(
    stop_topic: str,
    stop_event: threading.Event,
    ready_event: threading.Event,
) -> None:
    """Stream ntfy stop topic using server clock (immune to local clock skew)."""
    if not stop_topic:
        ready_event.set()
        return

    server_since_ts: int | None = None
    while not stop_event.is_set():
        url = (
            f"https://ntfy.sh/{stop_topic}/json"
            if server_since_ts is None
            else f"https://ntfy.sh/{stop_topic}/json?since={server_since_ts}"
        )
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/x-ndjson"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                while not stop_event.is_set():
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ev_type = event.get("event")
                    if ev_type == "open":
                        if server_since_ts is None and isinstance(event.get("time"), int):
                            server_since_ts = event["time"]
                        ready_event.set()
                    elif ev_type == "message":
                        log("STOP ALARM received from phone/remote! Stopping alarm.")
                        stop_event.set()
                        return
        except Exception:
            if server_since_ts is None:
                server_since_ts = int(time.time()) - 2
            if stop_event.wait(1.0):
                return


def pc_audio_loop(stop_event: threading.Event) -> None:
    """Continuously play PC alarm sound until stop_event is set."""
    player_cmd: list[str] | None = None
    if shutil.which("canberra-gtk-play"):
        if os.path.exists(ALARM_SOUND):
            player_cmd = ["canberra-gtk-play", "-f", ALARM_SOUND]
        else:
            player_cmd = ["canberra-gtk-play", "-i", "alarm-clock-elapsed"]
    elif shutil.which("paplay") and os.path.exists(ALARM_SOUND):
        player_cmd = ["paplay", ALARM_SOUND]

    while not stop_event.is_set():
        if player_cmd:
            proc = subprocess.Popen(
                player_cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            while proc.poll() is None:
                if stop_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    return
                time.sleep(0.15)
            if stop_event.wait(0.4):
                return
        else:
            print("\a", end="", flush=True)
            if stop_event.wait(1.0):
                return


def phone_buzz_loop(
    topic: str,
    stop_topic: str,
    title: str,
    body: str,
    buzz_interval: int,
    alarm_timeout: int,
    stop_event: threading.Event,
) -> None:
    """Repeatedly send urgent ntfy notifications with a STOP ALARM button until stopped."""
    if not topic:
        return
    deadline = time.monotonic() + alarm_timeout
    buzz_num = 0
    while not stop_event.is_set() and time.monotonic() < deadline:
        buzz_num += 1
        buzz_title = title if buzz_num == 1 else f"[{buzz_num}] {title}"
        buzz_body = f"{body}\n\nTap 'STOP ALARM' below to silence."
        ok = send_ntfy_notification(
            topic=topic,
            title=buzz_title,
            body=buzz_body,
            stop_topic=stop_topic,
            priority="max",
        )
        if ok:
            log(f"Phone alarm buzz #{buzz_num} sent via ntfy.sh (HTTP 200).")
        if stop_event.wait(buzz_interval):
            return
    if not stop_event.is_set():
        log(f"Alarm timeout ({alarm_timeout}s) reached; stopping automatically.")
        stop_event.set()


def trigger_persistent_alarm(
    topic: str,
    stop_topic: str,
    title: str,
    body: str,
    headless: bool,
    open_browser: bool,
    buzz_interval: int,
    alarm_timeout: int,
) -> None:
    stop_event = threading.Event()
    ready_event = threading.Event()

    # Connect STOP listener first so it is ready before buzz #1 arrives on phone
    if stop_topic:
        threading.Thread(
            target=watch_remote_stop,
            args=(stop_topic, stop_event, ready_event),
            daemon=True,
        ).start()
        ready_event.wait(timeout=4.0)

    # Start repeated phone buzzes
    phone_thread = threading.Thread(
        target=phone_buzz_loop,
        args=(topic, stop_topic, title, body, buzz_interval, alarm_timeout, stop_event),
        daemon=True,
    )
    phone_thread.start()

    if headless:
        phone_thread.join()
        return

    # PC alerts: desktop notification + optional browser + looping audio + STOP dialog
    send_pc_notification(title, body)
    if open_browser:
        open_booking_page()

    audio_thread = threading.Thread(target=pc_audio_loop, args=(stop_event,), daemon=True)
    audio_thread.start()

    zenity_proc: subprocess.Popen | None = None
    if shutil.which("zenity"):
        zenity_proc = subprocess.Popen(
            [
                "zenity",
                "--warning",
                "--title",
                title,
                "--text",
                f"{body}\n\nClick STOP ALARM (or tap STOP ALARM on your phone) to silence.",
                "--ok-label",
                "STOP ALARM",
                "--width",
                "440",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        log("PC STOP ALARM window opened.")

    deadline = time.monotonic() + alarm_timeout
    try:
        while not stop_event.is_set() and time.monotonic() < deadline:
            if zenity_proc is not None and zenity_proc.poll() is not None:
                log("STOP ALARM clicked on PC! Silencing both PC and phone.")
                stop_event.set()
                publish_remote_stop(stop_topic)
                break
            time.sleep(0.2)
    finally:
        stop_event.set()
        if zenity_proc is not None and zenity_proc.poll() is None:
            zenity_proc.terminate()
            try:
                zenity_proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                zenity_proc.kill()
        audio_thread.join(timeout=2)
        phone_thread.join(timeout=2)


def main() -> int:
    load_dotenv(SCRIPT_DIR / ".env")

    parser = argparse.ArgumentParser(
        description="Monitor Star Cineplex for Avengers: Doomsday tickets and alert PC + phone."
    )
    parser.add_argument("--date", default=DEFAULT_DATE, help=f"Target date YYYY-MM-DD (default: {DEFAULT_DATE})")
    parser.add_argument("--topic", default=os.environ.get("NTFY_TOPIC", ""), help="ntfy.sh topic (or set NTFY_TOPIC env)")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL, help="Polling interval in seconds (min 30)")
    parser.add_argument("--duration", type=int, default=0, help="Stop cleanly after N seconds (0 = run forever)")
    parser.add_argument("--buzz-interval", type=int, default=DEFAULT_BUZZ_INTERVAL, help="Seconds between phone buzzes (min 5)")
    parser.add_argument("--alarm-timeout", type=int, default=DEFAULT_ALARM_TIMEOUT, help="Max alarm duration in seconds")
    parser.add_argument("--headless", action="store_true", help="Phone alert only (skip PC popup, audio, browser)")
    parser.add_argument("--once", action="store_true", help="Check once and exit")
    parser.add_argument("--test", action="store_true", help="Run a persistent TEST alarm with STOP ALARM button")
    parser.add_argument("--dry-run", action="store_true", help="Check API and print results without sending alerts")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser on alert")
    args = parser.parse_args()

    interval = max(30, args.interval)
    buzz_interval = max(5, args.buzz_interval)
    topic = args.topic.strip()

    if args.test:
        # Isolated test stop topic so pressing STOP during tests NEVER affects real alerts
        test_stop_topic = f"{topic}-stop-test" if topic else ""
        test_timeout = min(args.alarm_timeout, 120)
        log(f"Starting TEST alarm (buzzes every {buzz_interval}s, max {test_timeout}s — tap STOP ALARM to stop)...")
        trigger_persistent_alarm(
            topic=topic,
            stop_topic=test_stop_topic,
            title="TEST: Star Cineplex Ticket Alert",
            body=f"Persistent alarm test for Avengers: Doomsday ({args.date}).",
            headless=args.headless,
            open_browser=False,
            buzz_interval=buzz_interval,
            alarm_timeout=test_timeout,
        )
        log("TEST alarm stopped.")
        return 0

    # Dedicated date-scoped stop topic for the REAL ticket drop
    real_stop_topic = f"{topic}-stop-{args.date}" if topic else ""
    marker_file = SCRIPT_DIR / f".alerted-{args.date}"

    if not args.once and not args.dry_run and not args.headless and marker_file.exists():
        log(f"Already alerted locally for {args.date} ({marker_file.name} exists); exiting cleanly.")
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
                    if has_remote_stop(real_stop_topic):
                        log(f"Alert for {args.date} was already acknowledged via STOP ALARM; skipping duplicate buzz.")
                    else:
                        trigger_persistent_alarm(
                            topic=topic,
                            stop_topic=real_stop_topic,
                            title=title,
                            body=body,
                            headless=args.headless,
                            open_browser=not args.no_open,
                            buzz_interval=buzz_interval,
                            alarm_timeout=args.alarm_timeout,
                        )
                    if not args.headless:
                        try:
                            marker_file.write_text(datetime.now().isoformat() + "\n", encoding="utf-8")
                        except Exception:
                            pass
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
