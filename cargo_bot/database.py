import aiosqlite
import os
from cargo_bot.config import DATABASE_PATH, PRICE_PER_KG, PRICE_PER_CUBE, SUPPORT_TELEGRAM, SUPPORT_PHONE

_db_pool = None

async def get_db_connection():
    global _db_pool
    if _db_pool is None:
        _db_pool = await aiosqlite.connect(DATABASE_PATH)
        _db_pool.row_factory = aiosqlite.Row
        await _db_pool.execute("PRAGMA journal_mode=WAL;")
    return _db_pool

async def init_db():
    conn = await get_db_connection()

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER UNIQUE NOT NULL,
        name TEXT,
        phone TEXT,
        language TEXT DEFAULT 'ru',
        user_code TEXT
    )
    ''')

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS tracking_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        tracking_code TEXT NOT NULL,
        status TEXT DEFAULT 'Ожидается',
        FOREIGN KEY (user_id) REFERENCES users (telegram_id)
    )
    ''')

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    ''')

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS admins (
        telegram_id INTEGER PRIMARY KEY,
        username TEXT
    )
    ''')

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS mandatory_channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER UNIQUE NOT NULL,
        name TEXT,
        invite_link TEXT
    )
    ''')

    await conn.execute('''
    CREATE TABLE IF NOT EXISTS addresses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        country TEXT NOT NULL,
        city TEXT NOT NULL,
        full_address TEXT NOT NULL
    )
    ''')


    await conn.execute('''
    CREATE TABLE IF NOT EXISTS weight_price_tiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kg_from REAL NOT NULL,
        kg_to REAL NOT NULL,
        price_per_kg REAL NOT NULL
    )
    ''')

    await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('price_per_kg', str(PRICE_PER_KG)))
    await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('price_per_cube', str(PRICE_PER_CUBE)))
    await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('support_telegram', str(SUPPORT_TELEGRAM)))
    await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('support_phone', str(SUPPORT_PHONE)))

    # Migration for user_codes (long TG IDs replaced with 4-digit based on record ID)
    await conn.execute("""
        UPDATE users 
        SET user_code = 'VT-' || (1000 + id) 
        WHERE user_code LIKE 'VT-%' 
        AND LENGTH(user_code) > 7
    """)

    await conn.commit()

async def get_setting(key, default=None):
    """Get a setting value from the database."""
    conn = await get_db_connection()
    async with conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
        row = await cursor.fetchone()
    return row['value'] if row else default

async def set_setting(key, value):
    """Set a setting value in the database."""
    conn = await get_db_connection()
    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    await conn.commit()

async def is_admin(telegram_id):
    """Check if a user is an admin."""
    conn = await get_db_connection()
    async with conn.execute("SELECT 1 FROM admins WHERE telegram_id = ?", (telegram_id,)) as cursor:
        row = await cursor.fetchone()
    return row is not None

async def add_admin(telegram_id, username=None):
    """Add a new admin."""
    conn = await get_db_connection()
    await conn.execute("INSERT OR IGNORE INTO admins (telegram_id, username) VALUES (?, ?)", (telegram_id, username))
    await conn.commit()

async def remove_admin(telegram_id):
    """Remove an admin."""
    conn = await get_db_connection()
    await conn.execute("DELETE FROM admins WHERE telegram_id = ?", (telegram_id,))
    await conn.commit()

async def get_all_admins():
    """Get all admins."""
    conn = await get_db_connection()
    async with conn.execute("SELECT telegram_id, username FROM admins") as cursor:
        rows = await cursor.fetchall()
    return rows

async def add_mandatory_channel(channel_id, name, invite_link):
    """Add a new mandatory channel."""
    conn = await get_db_connection()
    await conn.execute(
        "INSERT OR REPLACE INTO mandatory_channels (channel_id, name, invite_link) VALUES (?, ?, ?)",
        (channel_id, name, invite_link)
    )
    await conn.commit()

async def remove_mandatory_channel(channel_id):
    """Remove a mandatory channel."""
    conn = await get_db_connection()
    await conn.execute("DELETE FROM mandatory_channels WHERE channel_id = ?", (channel_id,))
    await conn.commit()

async def get_mandatory_channels():
    """Get all mandatory channels."""
    conn = await get_db_connection()
    async with conn.execute("SELECT channel_id, name, invite_link FROM mandatory_channels") as cursor:
        rows = await cursor.fetchall()
    return rows

async def add_address(country, city, full_address):
    """Add a new delivery address."""
    conn = await get_db_connection()
    await conn.execute(
        "INSERT INTO addresses (country, city, full_address) VALUES (?, ?, ?)",
        (country, city, full_address)
    )
    await conn.commit()

async def get_addresses(country=None):
    """Get all addresses, optionally filtered by country."""
    conn = await get_db_connection()
    if country:
        async with conn.execute("SELECT id, country, city, full_address FROM addresses WHERE country = ?", (country,)) as cursor:
            rows = await cursor.fetchall()
    else:
        async with conn.execute("SELECT id, country, city, full_address FROM addresses") as cursor:
            rows = await cursor.fetchall()
    return rows

async def delete_address(address_id):
    """Delete an address by ID."""
    conn = await get_db_connection()
    await conn.execute("DELETE FROM addresses WHERE id = ?", (address_id,))
    await conn.commit()


async def get_weight_tiers():
    """Get all weight price tiers sorted by kg_from."""
    conn = await get_db_connection()
    async with conn.execute("SELECT id, kg_from, kg_to, price_per_kg FROM weight_price_tiers ORDER BY kg_from") as cursor:
        rows = await cursor.fetchall()
    return rows

async def add_weight_tier(kg_from: float, kg_to: float, price: float) -> str:
    """Add a weight price tier. Returns error message or None on success."""
    conn = await get_db_connection()
    # Check for overlap with existing tiers
    async with conn.execute(
        "SELECT id, kg_from, kg_to FROM weight_price_tiers WHERE NOT (kg_to < ? OR kg_from > ?)",
        (kg_from, kg_to)
    ) as cursor:
        overlap = await cursor.fetchone()
    if overlap:
        return f"Хатогӣ: Диапазон {kg_from}-{kg_to} кг бо диапазони мавҷуда {overlap['kg_from']}-{overlap['kg_to']} кг якхела мешавад!"
    if kg_from >= kg_to:
        return "Хатогӣ: Аз чанд кг бояд камтар аз то чанд кг бошад!"
    await conn.execute(
        "INSERT INTO weight_price_tiers (kg_from, kg_to, price_per_kg) VALUES (?, ?, ?)",
        (kg_from, kg_to, price)
    )
    await conn.commit()
    return None

async def remove_weight_tier(tier_id: int):
    """Remove a weight price tier by ID."""
    conn = await get_db_connection()
    await conn.execute("DELETE FROM weight_price_tiers WHERE id = ?", (tier_id,))
    await conn.commit()

async def get_price_for_weight(weight: float):
    """Get the applicable price per kg for a given weight. Returns (price_per_kg, tier_row) or (None, None)."""
    conn = await get_db_connection()
    async with conn.execute(
        "SELECT id, kg_from, kg_to, price_per_kg FROM weight_price_tiers WHERE kg_from <= ? AND kg_to >= ? ORDER BY kg_from",
        (weight, weight)
    ) as cursor:
        tier = await cursor.fetchone()
    if tier:
        return tier['price_per_kg'], tier
    return None, None

if __name__ == "__main__":
    import asyncio
    asyncio.run(init_db())
    print("Database initialized.")
