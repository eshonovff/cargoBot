import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Telegram Cargo Bot Configuration

# Bot Tokens
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN")

# WebApp URL
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://your-domain.com")

# Database path
DATABASE_PATH = os.getenv("DATABASE_PATH", "database.db")

# Admin IDs
admin_ids_raw = os.getenv("ADMIN_IDS", "123456789")
ADMIN_IDS = [int(i.strip()) for i in admin_ids_raw.split(",") if i.strip()]

# Superadmin Username
SUPERADMIN_USERNAME = os.getenv("SUPERADMIN_USERNAME", "eshonovFaridun")

# Pricing
PRICE_PER_KG = float(os.getenv("PRICE_PER_KG", 25))
PRICE_PER_CUBE = float(os.getenv("PRICE_PER_CUBE", 2500))

# Support Contacts
SUPPORT_TELEGRAM = os.getenv("SUPPORT_TELEGRAM", "@cargo_support_tj")
SUPPORT_PHONE = os.getenv("SUPPORT_PHONE", "+992 000 00 00 00")
