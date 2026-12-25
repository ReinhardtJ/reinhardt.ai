from contextlib import closing

import pytest

from music_index.catalog import library
from music_index.database import connect
from music_index.playlists import import_playlist


def test_playlist_import(tmp_path):
    path = tmp_path / "test.db"
    with closing(connect(path, create=True)) as db:
        db.executescript("""
            DROP TABLE playlist_entries;
            DROP TABLE external_tracks;
            DROP TABLE playlists;
            PRAGMA user_version=1;
            INSERT INTO tracks(id,title,artist) VALUES (1,'Song','Artist');
            INSERT INTO files(sha256,track_id,size_bytes,duration_seconds,original,source,missing_tags)
            VALUES ('abc',1,3,121,'yes','Store','[]');
            INSERT INTO paths VALUES ('song.wav','abc',1,1,1);
        """)
    track = {
        "external_id": "a",
        "url": "https://example.org/a",
        "title": "Song",
        "artist": "Artist",
        "duration_seconds": 120,
    }
    unavailable = dict(track, external_id=None, url=None, duration_seconds=170)
    snapshot = {
        "platform": "Test",
        "external_id": "list",
        "name": "List",
        "url": "https://example.org",
        "count": 3,
        "entries": [track, unavailable, track],
    }
    with closing(connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert import_playlist(db, snapshot)["new_tracks"] == 1
        assert import_playlist(db, snapshot)["new_tracks"] == 0
        with pytest.raises(ValueError):
            import_playlist(db, dict(snapshot, entries=[track, track, {}]))
        with pytest.raises(ValueError):
            import_playlist(db, dict(snapshot, count=4))
        local, remote = list(library(db))
        assert local["original"] == "yes" and local["source"] == "Store"
        assert [p["position"] for p in local["playlists"]] == [1, 3]
        assert not remote["present"] and remote["duration_seconds"] == 170
        assert remote["playlists"][0]["external_id"] is None
        assert import_playlist(db, dict(snapshot, platform="Other"))["new_tracks"] == 0
        import_playlist(db, dict(snapshot, entries=[track], count=1))
        assert len(list(library(db))) == 2
        assert [p["platform"] for p in next(library(db))["playlists"]] == ["Test", "Other", "Other"]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_added_at_migration_and_reimport(tmp_path):
    path = tmp_path / "test.db"

    def entry(key, **extra):
        url = f"https://example.org/{key}"
        return {"external_id": key, "url": url, "title": key, **extra}

    def load(db, *entries):
        import_playlist(
            db,
            {
                "platform": "Test",
                "external_id": "list",
                "name": "List",
                "url": "https://example.org",
                "count": len(entries),
                "entries": list(entries),
            },
        )

    def dates(db):
        return [
            tuple(row)
            for row in db.execute(
                """SELECT e.external_id, pe.added_at FROM playlist_entries pe
                   JOIN external_tracks e ON e.id=pe.external_track_id ORDER BY pe.position"""
            )
        ]

    with closing(connect(path, create=True)) as db:
        load(db, entry("a"), entry("b"))
        db.executescript("""
            ALTER TABLE playlist_entries DROP COLUMN added_at;
            PRAGMA user_version=6;
        """)
    with closing(connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert dates(db) == [("a", None), ("b", None)]

        load(db, entry("a", added_at="2024-05-01T12:00:00+02:00"), entry("b"))
        first = "2024-05-01T10:00:00Z"
        assert dates(db) == [("a", first), ("b", None)]

        # Known dates follow the track through a reorder without dates.
        load(db, entry("b"), entry("a", added_at=None))
        assert dates(db) == [("b", None), ("a", first)]

        for invalid in ("yesterday", "2024-05-01T12:00:00", 5):
            with pytest.raises(ValueError):
                load(db, entry("a", added_at=invalid))
        assert dates(db) == [("b", None), ("a", first)]

        # The platform's date wins; a repeated track does not inherit an ambiguous one.
        load(db, entry("a", added_at="2025-01-01T00:00:00.123Z"))
        assert dates(db) == [("a", "2025-01-01T00:00:00Z")]
        load(db, entry("a"), entry("a"))
        assert dates(db) == [("a", None), ("a", None)]
