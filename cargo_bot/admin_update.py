"""Emergency CLI for updating a tracking code status directly in the DB.

Only the internal status keys are accepted, so the bots can always
interpret what is stored. Prefer using the admin bot for daily work.
"""
import sqlite3
import sys

from cargo_bot.config import DATABASE_PATH

VALID_STATUSES = ('pending', 'in_china', 'in_transit', 'arrived', 'delivered')

def update_status(tracking_code, new_status):
    if new_status not in VALID_STATUSES:
        print(f"Invalid status '{new_status}'. Valid statuses: {', '.join(VALID_STATUSES)}")
        sys.exit(1)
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
    if len(sys.argv) != 3:
        print("Usage: python -m cargo_bot.admin_update <tracking_code> <new_status>")
        print(f"Valid statuses: {', '.join(VALID_STATUSES)}")
    else:
        update_status(sys.argv[1], sys.argv[2])
