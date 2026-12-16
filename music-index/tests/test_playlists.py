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
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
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
