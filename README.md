# VATAN CARGO — Telegram Bots

Two Telegram bots for cargo delivery management, sharing one SQLite database:

- **Client bot** (`cargo_bot/bot.py`) — registration, tracking codes, price
  calculator, warehouse addresses, mandatory channel subscription.
- **Admin bot** (`cargo_bot/admin_bot.py`) — customer search/export, tracking
  status pipeline (with customer notifications), broadcasts, prices/tiers,
  channels, addresses, admin management.

## Setup

### 1. Requirements
Python 3.9+.

### 2. Install dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configuration
```bash
cp .env.example .env
```
Fill in `.env`:
- `TELEGRAM_TOKEN` / `ADMIN_BOT_TOKEN` — tokens from @BotFather.
- `SUPERADMIN_ID` — **required**: your numeric Telegram ID (ask @userinfobot).
- `ADMIN_IDS` — optional comma-separated extra admin IDs.

### 4. Run (from the project root)
```bash
python -m cargo_bot.bot        # client bot
python -m cargo_bot.admin_bot  # admin bot (separate process)
```
The database is created/migrated automatically on startup.

In production run both under a supervisor with restart-on-failure
(systemd, PM2, Docker `restart: always`, …).

### 5. Backups
```bash
scripts/backup_db.sh
```
Add it to cron (e.g. nightly). Backups land in `backups/` (gitignored).

### 6. Emergency status update (CLI)
```bash
python -m cargo_bot.admin_update <TRACKING_CODE> <status>
```
Valid statuses: `pending`, `in_china`, `in_transit`, `arrived`, `delivered`.
Prefer the admin bot for daily work.

## Project structure
- `cargo_bot/bot.py` — client bot handlers.
- `cargo_bot/admin_bot.py` — admin bot handlers.
- `cargo_bot/database.py` — schema, migrations, DB helpers.
- `cargo_bot/texts.py` — all user-facing texts (tj/ru) and status mapping.
- `cargo_bot/keyboards.py` — shared reply keyboards.
- `cargo_bot/config.py` — configuration loaded from `.env`.
