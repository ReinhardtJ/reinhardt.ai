"""Migrations, checked against databases from before Alembic."""

import sqlite3
from contextlib import closing

import pytest
from helpers import open_catalog, sql

from music_index.database import revisions, upgrade
from music_index.models import Base

BASELINE = revisions().get_revision("0001").module.SCHEMA


def version_6(path, extra=""):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            BASELINE
            + """
            INSERT INTO tracks(id,title) VALUES (1,'Song');
            INSERT INTO playlists VALUES (1,'Test','list','List','https://example.org');
            INSERT INTO external_tracks(id,platform,external_id,title,track_id)
              VALUES (1,'Test','a','Song',1);
            INSERT INTO playlist_entries VALUES (1,1,1);
            PRAGMA user_version=6;"""
            + extra
        )


def structure(engine):
    """What SQLite enforces or uses: columns, keys, foreign keys and indexes per table."""
    tables = {}
    for (name,) in sql(engine, "SELECT name FROM sqlite_master WHERE type='table'"):
        if name == "alembic_version":
            continue
        columns = sql(engine, f"PRAGMA table_info({name})")
        indexes = sql(engine, f"PRAGMA index_list({name})")
        tables[name] = (
            # A single-column INTEGER PRIMARY KEY never holds NULL, declared or not.
            {(c.name, c.type, bool(c.notnull or c.pk), c.pk) for c in columns},
            {str(c.dflt_value).strip("()'") for c in columns},
            {tuple(f)[2:] for f in sql(engine, f"PRAGMA foreign_key_list({name})")},
            {
                (
                    i.name if i.origin == "c" else None,
                    i.unique,
                    i.origin,
                    i.partial,
                    tuple(c.name for c in sql(engine, f"PRAGMA index_info({i.name})")),
                )
                for i in indexes
            },
        )
    return tables


def test_new_and_upgraded_catalogs_match_the_models(tmp_path):
    version_6(tmp_path / "old.db")
    upgraded = open_catalog(tmp_path / "old.db")
    created = open_catalog(tmp_path / "new.db", create=True)
    declared = open_catalog(tmp_path / "models.db", create=True)
    with declared.begin() as db:
        for view in ("library", "album_hints"):
            db.exec_driver_sql(f"DROP VIEW {view}")
        db.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
        Base.metadata.drop_all(db)
        Base.metadata.create_all(db)
    assert structure(upgraded) == structure(created) == structure(declared)
    assert sql(upgraded, "SELECT * FROM playlist_entries") == [(1, 1, 1, None)]
    assert sql(upgraded, "SELECT title FROM library") == [("Song",)]


def test_failed_upgrade_changes_nothing(tmp_path):
    path = tmp_path / "old.db"
    version_6(path, "INSERT INTO playlist_entries VALUES (1,2,99);")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="foreign key"):
        upgrade(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE other(id)",
        "PRAGMA user_version=8",
        "CREATE TABLE alembic_version(version_num); INSERT INTO alembic_version VALUES ('9999')",
    ],
)
def test_foreign_or_newer_databases_are_refused(tmp_path, statement):
    path = tmp_path / "other.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(statement)
    before = path.read_bytes()
    for create in (True, False):
        with pytest.raises(ValueError):
            upgrade(path, create=create)
    assert path.read_bytes() == before
