"""SQLite access through SQLAlchemy, and schema upgrades through Alembic.

Functions that take a connection never commit. The caller owns the transaction, normally with
`open_engine(path, "rw").begin()`.
"""

import os
import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Engine, NullPool, create_engine, event
from sqlalchemy.exc import DBAPIError

from .text import folded

# Last schema version before Alembic. Newer databases have a revision instead.
LAST_USER_VERSION = 6


def database_path():
    return (
        Path(os.getenv("DATABASE_PATH") or Path.home() / "Navidrome/index/music.db")
        .expanduser()
        .resolve()
    )


def _connect(path: Path, mode: str):
    return sqlite3.connect(
        f"{path.resolve().as_uri()}?mode={mode}",
        uri=True,
        timeout=15,
        isolation_level=None,  # Transactions are started below, not implicitly by the driver.
        check_same_thread=False,
    )


def open_engine(path: Path, mode="ro", *, foreign_keys=True) -> Engine:
    """Open with the SQLite mode "ro", "rw" or "rwc". Writers take the write lock up front."""

    def connect():
        db = _connect(path, mode)
        db.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
        db.create_function("fold", 1, lambda s: folded(s or ""), deterministic=True)
        return db

    # Without a pool, no handle outlives its use, e.g. when a backup replaces the file.
    engine = create_engine("sqlite://", creator=connect, poolclass=NullPool)
    begin = "BEGIN" if mode == "ro" else "BEGIN IMMEDIATE"
    event.listen(engine, "begin", lambda db: db.exec_driver_sql(begin))
    return engine


def _config():
    config = Config()
    config.set_main_option("script_location", "music_index:migrations")
    return config


@lru_cache
def revisions():
    return ScriptDirectory.from_config(_config())


def is_current(db):
    return MigrationContext.configure(db).get_current_revision() == revisions().get_current_head()


def upgrade(path: Path, *, create=False):
    """Bring the catalog to the latest revision in one transaction, or leave it unchanged."""
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise ValueError(f"No index at {path}. Run 'music scan' first.")
    if path.is_file():
        with open_engine(path).connect() as db:
            if is_current(db):
                return
    # Rebuilding a table must not cascade into others, so foreign keys are checked at the end.
    engine = open_engine(path, "rwc" if create else "rw", foreign_keys=False)
    with engine.begin() as db:
        if MigrationContext.configure(db).get_current_revision() is None:
            version = db.exec_driver_sql("PRAGMA user_version").scalar()
            if version > LAST_USER_VERSION or (version == 0 and not create):
                raise ValueError(f"Unknown schema version {version}")
            if version == 0 and db.exec_driver_sql("SELECT 1 FROM sqlite_master").first():
                raise ValueError("Refusing to initialize a non-empty database")
        config = _config()
        config.attributes["connection"] = db
        try:
            command.upgrade(config, "head")
        except CommandError as exc:
            raise ValueError(f"Cannot upgrade the index: {exc}") from exc
        check_foreign_keys(db)


def check_foreign_keys(db):
    if db.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise ValueError("Catalog failed its foreign key check")


def copy(source: Path, target: Path):
    """Copy a consistent state, also while another connection is writing."""
    with closing(_connect(source, "ro")) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Invalid catalog copy")


def many(db, statement, rows):
    """Execute once per row. SQLAlchemy would run a statement with an empty list once."""
    if rows := list(rows):
        db.execute(statement, rows)


def reason(exc):
    """The bare database message, without SQL and parameters."""
    return exc.orig if isinstance(exc, DBAPIError) else exc
