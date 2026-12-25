"""SQLite storage shared by the scanner and CLI."""

import sqlite3
from pathlib import Path


def connect(path: Path, *, create=False) -> sqlite3.Connection:
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise ValueError(f"No index at {path}. Run 'music scan' first.")
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (
        version == 0
        and create
        and db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone()
    ):
        raise ValueError("Refusing to initialize a non-empty database")
    if version in (1, 2, 3, 4, 5, 6) or (version == 0 and create):
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with db:
            db.executescript("BEGIN IMMEDIATE;\n" + schema)
            # CREATE TABLE IF NOT EXISTS does not extend a playlist_entries table from before v7.
            columns = {row["name"] for row in db.execute("PRAGMA table_info(playlist_entries)")}
            if "added_at" not in columns:
                db.execute("ALTER TABLE playlist_entries ADD COLUMN added_at TEXT")
    elif version != 7:
        raise ValueError(f"Unknown schema version {version}")
    return db
