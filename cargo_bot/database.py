import sqlite3
import os
from cargo_bot.config import DATABASE_PATH, PRICE_PER_KG, PRICE_PER_CUBE, SUPPORT_TELEGRAM, SUPPORT_PHONE

def get_db_connection():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create users table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER UNIQUE NOT NULL,
        name TEXT,
        phone TEXT,
        language TEXT DEFAULT 'ru',
        user_code TEXT
    )
    ''')
    
    # Create tracking_codes table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tracking_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        tracking_code TEXT NOT NULL,
        status TEXT DEFAULT 'Ожидается',
        FOREIGN KEY (user_id) REFERENCES users (telegram_id)
    )
    ''')

    # Create settings table (for dynamic pricing, etc.)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    ''')
    
    # Create admins table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS admins (
        telegram_id INTEGER PRIMARY KEY,
        username TEXT
    )
    ''')

    # Create mandatory_channels table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS mandatory_channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER UNIQUE NOT NULL,
        name TEXT,
        invite_link TEXT
    )
    ''')

    # Create addresses table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS addresses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        country TEXT NOT NULL,
        city TEXT NOT NULL,
        full_address TEXT NOT NULL
    )
    ''')
    
    # Insert default prices and contacts if not already set
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('price_per_kg', str(PRICE_PER_KG)))
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('price_per_cube', str(PRICE_PER_CUBE)))
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('support_telegram', str(SUPPORT_TELEGRAM)))
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", ('support_phone', str(SUPPORT_PHONE)))
    
    conn.commit()
    conn.close()

def get_setting(key, default=None):
    """Get a setting value from the database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row['value']
    return default

def set_setting(key, value):
    """Set a setting value in the database."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit()
    conn.close()

def is_admin(telegram_id):
    """Check if a user is an admin."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM admins WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    conn.close()
    return row is not None

def add_admin(telegram_id, username=None):
    """Add a new admin."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO admins (telegram_id, username) VALUES (?, ?)", (telegram_id, username))
    conn.commit()
    conn.close()

def remove_admin(telegram_id):
    """Remove an admin."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM admins WHERE telegram_id = ?", (telegram_id,))
    conn.commit()
    conn.close()

def get_all_admins():
    """Get all admins."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT telegram_id, username FROM admins")
    rows = cursor.fetchall()
    conn.close()
    return rows

def add_mandatory_channel(channel_id, name, invite_link):
    """Add a new mandatory channel."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO mandatory_channels (channel_id, name, invite_link) VALUES (?, ?, ?)",
                   (channel_id, name, invite_link))
    conn.commit()
    conn.close()

def remove_mandatory_channel(channel_id):
    """Remove a mandatory channel."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM mandatory_channels WHERE channel_id = ?", (channel_id,))
    conn.commit()
    conn.close()

def get_mandatory_channels():
    """Get all mandatory channels."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT channel_id, name, invite_link FROM mandatory_channels")
    rows = cursor.fetchall()
    conn.close()
    return rows

def add_address(country, city, full_address):
    """Add a new delivery address."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO addresses (country, city, full_address) VALUES (?, ?, ?)",
                   (country, city, full_address))
    conn.commit()
    conn.close()

def get_addresses(country=None):
    """Get all addresses, optionally filtered by country."""
    conn = get_db_connection()
    cursor = conn.cursor()
    if country:
        cursor.execute("SELECT id, country, city, full_address FROM addresses WHERE country = ?", (country,))
    else:
        cursor.execute("SELECT id, country, city, full_address FROM addresses")
    rows = cursor.fetchall()
    conn.close()
    return rows

def delete_address(address_id):
    """Delete an address by ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM addresses WHERE id = ?", (address_id,))
    conn.commit()
    conn.close()

if __name__ == "__main__":
    init_db()
    print("Database initialized.")


