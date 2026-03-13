# Telegram Cargo Bot & WebApp

This project provides a comprehensive cargo delivery management system.

## Setup Instructions

### 1. Requirements
Ensure you have Python 3.10+ installed.

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configuration
Edit `config.py`:
- `TELEGRAM_TOKEN`: Insert your bot token from @BotFather.
- `WEBAPP_URL`: The URL where your WebApp is hosted (for local testing, use services like Ngrok or LocalTunnel).

### 4. Initialize Database
The database is automatically initialized when you run the bot or the webapp.

### 5. Run the Telegram Bot
```bash
python -m cargo_bot.bot
```
The bot now handles the **Cargo Calculator** and **Tracking** directly in the chat!

### 6. Admin Features
To update a cargo status manually:
```bash
python admin_update.py <TRACKING_CODE> <NEW_STATUS>
```
Example:
```bash
python admin_update.py YT12345678 "Arrived in Dushanbe"
```

## Project Structure
- `bot.py`: Main bot logic and handlers.
- `database.py`: DB schema and helper functions.
- `webapp/app.py`: Flask server for the Mini App.
- `webapp/templates/`: UI layouts for the Mini App.
- `webapp/static/`: CSS and JS for modern UI.
