#!/bin/sh
# Nightly SQLite backup. Add to cron, e.g.:
#   0 3 * * * /path/to/cargoBot/scripts/backup_db.sh
# Keeps the last 30 backups.

set -eu

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DB="${DATABASE_PATH:-$PROJECT_DIR/database.db}"
BACKUP_DIR="$PROJECT_DIR/backups"
STAMP="$(date +%Y%m%d_%H%M%S)"

mkdir -p "$BACKUP_DIR"
# .backup is safe against concurrent WAL writers, unlike plain cp
sqlite3 "$DB" ".backup '$BACKUP_DIR/database_$STAMP.db'"

# Prune: keep the 30 newest
ls -1t "$BACKUP_DIR"/database_*.db 2>/dev/null | tail -n +31 | while read -r old; do
    rm -f "$old"
done

echo "Backup written: $BACKUP_DIR/database_$STAMP.db"
