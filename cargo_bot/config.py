import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Telegram Cargo Bot Configuration

# Bot Token from @BotFather
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN")

# WebApp URL (where Flask will be running)
WEBAPP_URL = "https://your-domain.com"

# Database path
DATABASE_PATH = "database.db"

# Admin IDs (for status updates)
ADMIN_IDS = [123456789]

# Superadmin Username
SUPERADMIN_USERNAME = "eshonovFaridun"

# Pricing
PRICE_PER_KG = 25  # in somoni
PRICE_PER_CUBE = 2500  # in somoni
