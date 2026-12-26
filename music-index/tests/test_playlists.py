import pytest
from helpers import open_catalog, run, sql

from music_index.catalog import library
from music_index.playlists import import_playlist


def test_playlist_import(tmp_path):
    db = open_catalog(tmp_path / "test.db", create=True)
    for statement in (
        "INSERT INTO tracks(id,title,artist) VALUES (1,'Song','Artist')",
        """INSERT INTO files(sha256,track_id,size_bytes,duration_seconds,original,source,missing_tags)
           VALUES ('abc',1,3,121,'yes','Store','[]')""",
        "INSERT INTO paths VALUES ('song.wav','abc',1,1,1)",
    ):
        sql(db, statement)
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
    assert run(db, import_playlist, snapshot)["new_tracks"] == 1
    assert run(db, import_playlist, snapshot)["new_tracks"] == 0
    with pytest.raises(ValueError):
        run(db, import_playlist, dict(snapshot, entries=[track, track, {}]))
    with pytest.raises(ValueError):
        run(db, import_playlist, dict(snapshot, count=4))
    local, remote = run(db, library)
    assert local["original"] == "yes" and local["source"] == "Store"
    assert [p["position"] for p in local["playlists"]] == [1, 3]
    assert not remote["present"] and remote["duration_seconds"] == 170
    assert remote["playlists"][0]["external_id"] is None
    assert run(db, import_playlist, dict(snapshot, platform="Other"))["new_tracks"] == 0
    run(db, import_playlist, dict(snapshot, entries=[track], count=1))
    assert len(run(db, library)) == 2
    assert [p["platform"] for p in run(db, library)[0]["playlists"]] == ["Test", "Other", "Other"]
    assert not sql(db, "PRAGMA foreign_key_check")


def test_added_at_survives_reimport(tmp_path):
    db = open_catalog(tmp_path / "test.db", create=True)

    def entry(key, **extra):
        url = f"https://example.org/{key}"
        return {"external_id": key, "url": url, "title": key, **extra}

    def load(*entries):
        run(
            db,
            import_playlist,
            {
                "platform": "Test",
                "external_id": "list",
                "name": "List",
                "url": "https://example.org",
                "count": len(entries),
                "entries": list(entries),
            },
        )

    def dates():
        return sql(
            db,
            """SELECT e.external_id, pe.added_at FROM playlist_entries pe
               JOIN external_tracks e ON e.id=pe.external_track_id ORDER BY pe.position""",
        )

    load(entry("a", added_at="2024-05-01T12:00:00+02:00"), entry("b"))
    first = "2024-05-01T10:00:00Z"
    assert dates() == [("a", first), ("b", None)]
    assert [t["playlists"][0]["added_at"] for t in run(db, library)] == [first, None]

    # Known dates follow the track through a reorder without dates.
    load(entry("b"), entry("a", added_at=None))
    assert dates() == [("b", None), ("a", first)]

    for invalid in ("yesterday", "2024-05-01T12:00:00", 5):
        with pytest.raises(ValueError):
            load(entry("a", added_at=invalid))
    assert dates() == [("b", None), ("a", first)]

    # The platform's date wins; a repeated track does not inherit an ambiguous one.
    load(entry("a", added_at="2025-01-01T00:00:00.123Z"))
    assert dates() == [("a", "2025-01-01T00:00:00Z")]
    load(entry("a"), entry("a"))
    assert dates() == [("a", None), ("a", None)]
