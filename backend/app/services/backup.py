"""SQLite backup utility with 14-day retention."""

from datetime import datetime, timedelta
from pathlib import Path
import sqlite3

from app.services.membership import IST


def extract_sqlite_path(database_url: str) -> Path | None:
    """Extract filesystem path from a sqlite:/// URL, or None if not file-backed SQLite."""
    if not database_url.startswith("sqlite:///"):
        return None
    raw_path = database_url[len("sqlite:///") :]
    if raw_path == ":memory:":
        return None
    return Path(raw_path)


def create_sqlite_backup(database_url: str, backup_dir: str, retention_days: int = 14) -> Path:
    """Create a consistent hot SQLite backup copy and prune backups older than retention_days."""
    src_path = extract_sqlite_path(database_url)
    if src_path is None or not src_path.exists():
        raise FileNotFoundError("SQLite database file not found for backup.")

    dest_dir = Path(backup_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    now_ist = datetime.now(IST)
    dest_path = dest_dir / f"gymdesk-{now_ist.strftime('%Y-%m-%d_%H%M%S')}.db"

    with sqlite3.connect(src_path) as src_conn, sqlite3.connect(dest_path) as dst_conn:
        src_conn.backup(dst_conn)

    cutoff = now_ist - timedelta(days=retention_days)
    for file in dest_dir.glob("gymdesk-*.db"):
        mtime = datetime.fromtimestamp(file.stat().st_mtime, tz=IST)
        if mtime < cutoff and file != dest_path:
            file.unlink(missing_ok=True)

    return dest_path
