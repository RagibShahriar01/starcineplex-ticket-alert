# Star Cineplex Ticket Alert (`Avengers: Doomsday` — 22/12/2026)

Monitors Star Cineplex for **Avengers: Doomsday** showtimes on **2026-12-22** and sends instant alerts via **ntfy.sh** (phone) and Linux desktop notifications (PC).

## Local PC + Phone Usage

1. Create a local `.env` file (gitignored) with your private `ntfy.sh` topic:
   ```bash
   NTFY_TOPIC=your-private-topic-name
   ```
2. Install the **ntfy** app on your phone and subscribe to the same topic.
3. Test alerts:
   ```bash
   python3 monitor.py --test
   ```
4. Run continuously on your PC:
   ```bash
   python3 monitor.py --interval 60
   ```

## 24/7 Cloud Monitoring (GitHub Actions)

The workflow in `.github/workflows/watch-tickets.yml` runs on a **5-minute** schedule, polls Star Cineplex **every 30 seconds** for 4.5 minutes per run, and automatically disables itself as soon as tickets go live (or after `2026-12-22`).

1. Push this repository to a **public** GitHub repository (public repos get unlimited free GitHub Actions minutes).
2. In your repo on GitHub, go to **Settings → Secrets and variables → Actions → New repository secret**:
   - **Name:** `NTFY_TOPIC`
   - **Value:** your private `ntfy.sh` topic name
3. Go to the **Actions** tab → **Watch Star Cineplex Tickets (22 Dec 2026)** → **Run workflow** (with `test_alert` checked) to verify your phone alert.
