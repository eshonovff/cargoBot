import sqlite3
import sys
import os

from cargo_bot.config import DATABASE_PATH

def update_status(tracking_code, new_status):
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE tracking_codes SET status = ? WHERE tracking_code = ?", (new_status, tracking_code))
    if cursor.rowcount > 0:
        print(f"Status for {tracking_code} updated to: {new_status}")
    else:
        print(f"Tracking code {tracking_code} not found.")
    conn.commit()
    conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python admin_update.py <tracking_code> <new_status>")
    else:
        update_status(sys.argv[1], " ".join(sys.argv[2:]))
