import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Telegram Cargo Bot Configuration

# Bot Tokens
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN")

# Database path
DATABASE_PATH = os.getenv("DATABASE_PATH", "database.db")

# Admin IDs (seeded into the admins table on startup)
admin_ids_raw = os.getenv("ADMIN_IDS", "")
ADMIN_IDS = [int(i.strip()) for i in admin_ids_raw.split(",") if i.strip()]

# Superadmin: numeric Telegram ID is the source of truth.
# SUPERADMIN_USERNAME is only a legacy fallback used when SUPERADMIN_ID is not set.
superadmin_id_raw = os.getenv("SUPERADMIN_ID", "").strip()
SUPERADMIN_ID = int(superadmin_id_raw) if superadmin_id_raw.isdigit() else None
SUPERADMIN_USERNAME = os.getenv("SUPERADMIN_USERNAME", "eshonovFaridun")

# Pricing
PRICE_PER_KG = float(os.getenv("PRICE_PER_KG", 25))
PRICE_PER_CUBE = float(os.getenv("PRICE_PER_CUBE", 2500))

# Support Contacts
SUPPORT_TELEGRAM = os.getenv("SUPPORT_TELEGRAM", "@cargo_support_tj")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "+992 000 00 00 00")
