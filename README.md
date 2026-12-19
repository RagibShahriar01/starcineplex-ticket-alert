# Star Cineplex Ticket Alert

Monitors **Star Cineplex** showtimes for a target movie and release date (configured for *Avengers: Doomsday* — `2026-12-22`) and fires a **persistent, synchronized alarm on both Linux PC and Phone** the moment `Selling` tickets go live.

Zero external Python dependencies (pure Python 3 standard library).

---

## Features

- **30-second polling** against Star Cineplex's live showtimes API (works even though dates are rendered dynamically in JavaScript tabs).
- **Persistent alarm with synchronized `STOP ALARM` button:**
  - **Phone ([ntfy.sh](https://ntfy.sh)):** Sends urgent (`Priority: max`) push notifications every 10 seconds with **`STOP ALARM`** and **`Open Star Cineplex`** buttons right on the notification banner.
  - **Linux PC:** Displays a critical desktop notification (`notify-send`), opens the booking page (`xdg-open`), loops an alarm sound (`canberra-gtk-play`), and opens a **`STOP ALARM`** window (`zenity`).
  - **Cross-device silence:** Tapping **`STOP ALARM`** on your phone silences your PC immediately — and clicking **`STOP ALARM`** on your PC silences both your PC and GitHub Actions.
- **Anti-spam & edge-case guards:**
  - Isolated stop channels (`<topic>-stop-test` for `--test` vs. `<topic>-stop-<date>` for real drops) so test runs never interfere with real alerts.
  - Local `.alerted-<date>` marker prevents re-alarming if you reboot after tickets drop.
  - GitHub Actions workflow auto-disables itself as soon as tickets are detected (or once the target date passes) and skips already-queued runs.

---

## 1. Phone Setup (ntfy)

1. Install the free **ntfy** app on Android (Google Play) or iOS (App Store) — no account required.
2. Tap **`+`** (*Subscribe to topic*) and enter a private, hard-to-guess topic name (e.g., `starcineplex-mysecret-1234`).
3. Allow notifications. *(On Android, set Battery usage to **Unrestricted** and optionally pick a long alarm ringtone under **Urgent / Max priority notifications**.)*

---

## 2. Local Linux PC Usage

1. Create a local `.env` file (gitignored) in the repository root:
   ```bash
   NTFY_TOPIC=your-private-topic-name
   ```
2. Send a persistent test alarm to verify both PC and phone (tap **`STOP ALARM`** on either device to stop it):
   ```bash
   python3 monitor.py --test --buzz-interval 10 --alarm-timeout 90
   ```
3. Run continuously in your terminal:
   ```bash
   python3 monitor.py --interval 30
   ```

### Optional: Auto-Start on Boot (`systemd --user`)

Create `~/.config/systemd/user/starcineplex-alert.service`:

```ini
[Unit]
Description=Star Cineplex Ticket Alert
After=network-online.target graphical-session.target

[Service]
Type=simple
WorkingDirectory=/path/to/starcineplex-ticket-alert
ExecCondition=/bin/bash -c '[[ "$(TZ=Asia/Dhaka date +%%Y-%%m-%%d)" < "2026-12-23" ]]'
ExecStart=/usr/bin/python3 /path/to/starcineplex-ticket-alert/monitor.py --interval 30
Restart=on-failure
RestartSec=10
StandardOutput=append:/path/to/starcineplex-ticket-alert/monitor.log
StandardError=append:/path/to/starcineplex-ticket-alert/monitor.log

[Install]
WantedBy=default.target
```

Enable and manage it:

```bash
systemctl --user daemon-reload
systemctl --user enable --now starcineplex-alert.service
systemctl --user status starcineplex-alert.service
# To disable/remove after booking:
systemctl --user disable --now starcineplex-alert.service
```

---

## 3. 24/7 Cloud Monitoring (GitHub Actions + `cron-job.org`)

The workflow in `.github/workflows/watch-tickets.yml` polls Star Cineplex **every 30 seconds for 4.5 minutes** per run and automatically disables itself once tickets drop or after the target date.

1. Push this repo to a **public** GitHub repository (public repos receive unlimited free GitHub Actions minutes).
2. Add your private `ntfy` topic as an encrypted secret under **Settings → Secrets and variables → Actions → New repository secret**:
   - **Name:** `NTFY_TOPIC`
   - **Value:** `your-private-topic-name`
3. *(Optional test)* In the **Actions** tab → **Watch Star Cineplex Tickets** → **Run workflow**:
   - Check **`verify_api`** to confirm GitHub's runner reaches Star Cineplex cleanly.
   - Check **`test_alert`** to test the persistent phone alarm + `STOP ALARM` button from the cloud.

### Bypassing GitHub's `schedule` Throttling with `cron-job.org`

GitHub's built-in `schedule` cron can skip or delay `*/5 * * * *` runs on free accounts. To get reliable **nonstop 30-second checks 24/7** even while your PC is off:

1. Create a short-lived **Fine-Grained Personal Access Token** on GitHub scoped **only** to this repository with **Actions: Read and write**.
2. On [console.cron-job.org](https://console.cron-job.org/), create a cronjob scheduled **Every 5 minutes** (`*/5 * * * *`) using **Import from cURL**:
   ```bash
   curl -X POST "https://api.github.com/repos/<OWNER>/<REPO>/actions/workflows/watch-tickets.yml/dispatches" \
     -H "Accept: application/vnd.github+json" \
     -H "Authorization: Bearer <YOUR_FINE_GRAINED_TOKEN>" \
     -H "X-GitHub-Api-Version: 2022-11-28" \
     -H "Content-Type: application/json" \
     -d '{"ref":"main"}'
   ```
3. Click **TEST RUN** (confirm `204 No Content`) and save. Once tickets go live and GitHub disables the workflow, `cron-job.org` will automatically disable the job after receiving `422 Unprocessable Entity`.

---

## CLI Options

| Flag | Default | Description |
| --- | --- | --- |
| `--date YYYY-MM-DD` | `2026-12-22` | Target showtime date to monitor |
| `--topic TOPIC` | `$NTFY_TOPIC` | Private `ntfy.sh` topic (prefer `.env` or GitHub Secret) |
| `--interval SEC` | `60` | Seconds between API checks (minimum `30`) |
| `--duration SEC` | `0` | Exit cleanly after `N` seconds (`0` = run until found) |
| `--buzz-interval SEC` | `10` | Seconds between phone alarm buzzes (minimum `5`) |
| `--alarm-timeout SEC` | `900` | Safety cap for continuous alarm duration |
| `--headless` | `false` | Phone alerts only (skip PC popup, audio, and browser) |
| `--once` | `false` | Check once and exit (`0` if found, `1` if not) |
| `--test` | `false` | Trigger a persistent test alarm with `STOP ALARM` button |
| `--dry-run` | `false` | Check API and print matching summary without alerting |
| `--no-open` | `false` | Do not auto-open the booking URL in the browser |

---

## Reusing for Another Movie

1. Update `MOVIE_ID`, `BOOKING_URL`, and `DEFAULT_DATE` in `monitor.py` (and the date/expiry check in `.github/workflows/watch-tickets.yml`).
2. Delete any local `.alerted-*` file if running on PC.
3. Re-enable the GitHub Actions workflow and `cron-job.org` job.
