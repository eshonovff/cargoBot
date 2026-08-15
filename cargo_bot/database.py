import asyncio

import aiosqlite

from cargo_bot.config import (
    DATABASE_PATH, PRICE_PER_KG, PRICE_PER_CUBE,
    SUPPORT_TELEGRAM, SUPPORT_PHONE, ADMIN_IDS
)

# Default template for the China warehouse address shown to customers.
# Placeholders: {code} — customer code digits (e.g. 1005), {phone} — customer phone.
DEFAULT_CHINA_ADDRESS_TEMPLATE = (
    "收货人: VT{code}\n"
    "手机号: 19730315384\n"
    "浙江省金华市义乌市福田街道荷塘区洪界三区3栋5单元一楼仓库2号门-VT{code}-{phone}"
)

_db_conn = None
_db_lock = asyncio.Lock()

async def get_db_connection():
    global _db_conn
    if _db_conn is None:
        async with _db_lock:
            if _db_conn is None:
                conn = await aiosqlite.connect(DATABASE_PATH)
                conn.row_factory = aiosqlite.Row
                await conn.execute("PRAGMA journal_mode=WAL;")
                _db_conn = conn
    return _db_conn

async def close_db():
    """Close the shared connection (call on shutdown)."""
    global _db_conn
    if _db_conn is not None:
        try:
            await _db_conn.commit()
            await _db_conn.close()
        finally:
            _db_conn = None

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
        status TEXT DEFAULT 'pending',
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
        full_address TEXT NOT NULL,
        destination_city TEXT
    )
    ''')

    # Migration: add destination_city to addresses created before this column existed
    async with conn.execute("PRAGMA table_info(addresses)") as cursor:
        address_columns = [row['name'] for row in await cursor.fetchall()]
    if 'destination_city' not in address_columns:
        await conn.execute("ALTER TABLE addresses ADD COLUMN destination_city TEXT")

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
    await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('china_address_template', DEFAULT_CHINA_ADDRESS_TEMPLATE))

    # Bootstrap admins from the ADMIN_IDS env variable
    for admin_id in ADMIN_IDS:
        await conn.execute("INSERT OR IGNORE INTO admins (telegram_id, username) VALUES (?, ?)", (admin_id, None))

    # Migration for user_codes (long TG IDs replaced with 4-digit based on record ID)
    await conn.execute("""
        UPDATE users
        SET user_code = 'VT-' || (1000 + id)
        WHERE user_code LIKE 'VT-%'
        AND LENGTH(user_code) > 7
    """)

    # Migration: normalize legacy free-text statuses to internal keys
    legacy_status_map = {
        'Ожидается': 'pending',
        'БОР ДАР СКЛАД ҚАБУЛ НАШУДААСТ': 'pending',
        'Received in China': 'in_china',
        'ДАР РОҲИ ХИТОЙ ТОҶИКИСТОН': 'in_transit',
        'БОРАТОНРО ОМАДА ГИРЕД': 'arrived',
        'БОР СУПОРИДА ШУД': 'delivered',
    }
    for legacy, internal in legacy_status_map.items():
        await conn.execute("UPDATE tracking_codes SET status = ? WHERE status = ?", (internal, legacy))

    # Migration: drop duplicate tracking codes (keep the assigned row, then the oldest)
    await conn.execute("""
        DELETE FROM tracking_codes WHERE id NOT IN (
            SELECT id FROM (
                SELECT id, ROW_NUMBER() OVER (
                    PARTITION BY tracking_code
                    ORDER BY (user_id = 0), id
                ) AS rn
                FROM tracking_codes
            ) WHERE rn = 1
        )
    """)

    await conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tracking_code ON tracking_codes (tracking_code)")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_tracking_user ON tracking_codes (user_id)")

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

async def add_address(country, city, full_address, destination_city=None):
    """Add a new delivery address. destination_city is the Tajikistan city a China warehouse ships to."""
    conn = await get_db_connection()
    await conn.execute(
        "INSERT INTO addresses (country, city, full_address, destination_city) VALUES (?, ?, ?, ?)",
        (country, city, full_address, destination_city)
    )
    await conn.commit()

async def get_addresses(country=None, destination_city=None):
    """Get all addresses, optionally filtered by country and/or destination_city."""
    conn = await get_db_connection()
    query = "SELECT id, country, city, full_address, destination_city FROM addresses"
    conditions = []
    params = []
    if country:
        conditions.append("country = ?")
        params.append(country)
    if destination_city:
        conditions.append("destination_city = ?")
        params.append(destination_city)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    async with conn.execute(query, params) as cursor:
        rows = await cursor.fetchall()
    return rows

async def get_china_destinations():
    """Get the distinct Tajikistan destination cities that have at least one China warehouse address."""
    conn = await get_db_connection()
    async with conn.execute(
        "SELECT DISTINCT destination_city FROM addresses "
        "WHERE country = 'Китай' AND destination_city IS NOT NULL AND destination_city != '' "
        "ORDER BY destination_city"
    ) as cursor:
        rows = await cursor.fetchall()
    return [row['destination_city'] for row in rows]

async def update_address_destination(address_id, destination_city):
    """Set/update the destination_city of an existing address (e.g. legacy rows without one)."""
    conn = await get_db_connection()
    await conn.execute("UPDATE addresses SET destination_city = ? WHERE id = ?", (destination_city, address_id))
    await conn.commit()

async def delete_address(address_id):
    """Delete an address by ID."""
    conn = await get_db_connection()
    await conn.execute("DELETE FROM addresses WHERE id = ?", (address_id,))
    await conn.commit()


async def get_user(telegram_id):
    """Get a user row by telegram_id."""
    conn = await get_db_connection()
    async with conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)) as cursor:
        row = await cursor.fetchone()
    return row

async def get_user_language(telegram_id, default='ru'):
    """Get the stored language of a user (survives bot restarts, unlike FSM data)."""
    row = await get_user(telegram_id)
    if row and row['language']:
        return row['language']
    return default

async def ensure_user_code(telegram_id):
    """Return the canonical VT-XXXX code for a user, generating it if missing."""
    conn = await get_db_connection()
    async with conn.execute("SELECT id, user_code FROM users WHERE telegram_id = ?", (telegram_id,)) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    code = row['user_code']
    if not code or len(code) > 7:
        code = "VT-{}".format(1000 + row['id'])
        await conn.execute("UPDATE users SET user_code = ? WHERE telegram_id = ?", (code, telegram_id))
        await conn.commit()
    return code


async def get_weight_tiers():
    """Get all weight price tiers sorted by kg_from."""
    conn = await get_db_connection()
    async with conn.execute("SELECT id, kg_from, kg_to, price_per_kg FROM weight_price_tiers ORDER BY kg_from") as cursor:
        rows = await cursor.fetchall()
    return rows

async def add_weight_tier(kg_from: float, kg_to: float, price: float) -> str:
    """Add a weight price tier. Returns error message or None on success."""
    conn = await get_db_connection()
    if kg_from >= kg_to:
        return "Хатогӣ: Аз чанд кг бояд камтар аз то чанд кг бошад!"
    # Check for overlap with existing tiers
    async with conn.execute(
        "SELECT id, kg_from, kg_to FROM weight_price_tiers WHERE NOT (kg_to < ? OR kg_from > ?)",
        (kg_from, kg_to)
    ) as cursor:
        overlap = await cursor.fetchone()
    if overlap:
        return f"Хатогӣ: Диапазон {kg_from}-{kg_to} кг бо диапазони мавҷуда {overlap['kg_from']}-{overlap['kg_to']} кг якхела мешавад!"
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
    async def _main():
        await init_db()
        await close_db()

    asyncio.run(_main())
    print("Database initialized.")
