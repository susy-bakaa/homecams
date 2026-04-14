import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("HOMECAMS_DB_PATH", "data/homecams.db"))


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_columns(conn: sqlite3.Connection) -> None:
    existing = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(recordings)").fetchall()
    }

    migrations = {
        "file_mtime": "ALTER TABLE recordings ADD COLUMN file_mtime REAL NOT NULL DEFAULT 0",
        "duration_seconds": "ALTER TABLE recordings ADD COLUMN duration_seconds REAL",
        "width": "ALTER TABLE recordings ADD COLUMN width INTEGER",
        "height": "ALTER TABLE recordings ADD COLUMN height INTEGER",
        "thumbnail_path": "ALTER TABLE recordings ADD COLUMN thumbnail_path TEXT",
    }

    for column_name, sql in migrations.items():
        if column_name not in existing:
            conn.execute(sql)


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recordings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT NOT NULL UNIQUE,
                filename TEXT NOT NULL,
                camera_name TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                day_key TEXT NOT NULL,
                hour INTEGER NOT NULL,
                minute INTEGER NOT NULL,
                second INTEGER NOT NULL,
                file_size INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        ensure_columns(conn)

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recordings_day_key ON recordings(day_key)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recordings_camera_name ON recordings(camera_name)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recordings_recorded_at ON recordings(recorded_at)"
        )
        conn.commit()