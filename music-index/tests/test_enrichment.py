import json
from contextlib import closing
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from typer.testing import CliRunner

from music_index import catalog, scanner
from music_index.cli import app
from music_index.database import connect
from music_index.enrichment import apply_research, classify, collection, content_kind, prepare
from music_index.web import create_app

GROUP = "00000000-0000-4000-8000-000000000001"
RELEASE = "00000000-0000-4000-8000-000000000002"
RECORDING = "00000000-0000-4000-8000-000000000003"


def snapshot():
    return {
        "batch": "test",
        "entries": [
            {
                "id": 1,
                "title": "Track",
                "artist": "Artist",
                "source": "MusicBrainz",
                "outcome": "matched",
                "recording_mbid": RECORDING,
                "cohort": "demo",
                "reason": "artist and duration",
                "candidates": [],
                "canonical_title": "Canonical",
                "artist_credit": "Artist",
                "seconds": 120,
                "editions": [
                    {
                        "group_mbid": GROUP,
                        "release_mbid": RELEASE,
                        "album": "Album",
                        "title": "Deluxe",
                        "artist": "Artist",
                        "disc": 1,
                        "position": 2,
                        "total": 10,
                    }
                ],
                "links": [
                    {
                        "provider": "Shop",
                        "url": "https://example.org/item",
                        "kind": "purchase",
                        "status": "available",
                        "source": "fixture",
                        "checked_at": "2026-01-01",
                        "release_mbid": RELEASE,
                    }
                ],
            }
        ],
    }


@pytest.fixture
def legacy(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    sql = (Path(__file__).parents[1] / "src/music_index/schema.sql").read_text()
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            sql.split("-- Distinct from")[0]
            + """
            INSERT INTO tracks(id,title,artist) VALUES (1,'Track','Artist'),(2,'Upload','Other');
            INSERT INTO files(sha256,track_id,size_bytes,duration_seconds,missing_tags,original)
              VALUES ('digest',1,21,120,'[]','yes');
            INSERT INTO tags VALUES ('digest','TSRC','["AAABC1222222","DEXYZ2233333"]');
            PRAGMA user_version=3;"""
        )
    return path


def test_preview_migration_and_reimport(legacy, monkeypatch, tmp_path):
    private = tmp_path / "review.json"
    private.write_text(json.dumps(snapshot()))
    monkeypatch.setenv("DATABASE_PATH", str(legacy))
    runner = CliRunner()
    original = legacy.read_bytes()
    args = ["enrich", "--snapshot", str(private)]
    assert runner.invoke(app, args).exit_code == 0
    assert legacy.read_bytes() == original
    for _ in range(2):
        assert runner.invoke(app, [*args, "--apply"]).exit_code == 0
    with closing(connect(legacy)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        assert db.execute("select count(*) from tracks").fetchone()[0] == 2
        assert (
            db.execute("select count(*) from track_identifiers where scheme='isrc'").fetchone()[0]
            == 2
        )
        assert db.execute("select count(*) from research").fetchone()[0] == 1
        assert db.execute("select original from files").fetchone()[0] == "yes"
        assert not db.execute("pragma foreign_key_check").fetchall()
    with TestClient(create_app(legacy, tmp_path), base_url="http://localhost") as client:
        data = client.get("/api/library").json()
        edition = data["albums"][0]["editions"][0]
        assert len(edition["tracks"]) == 1 and edition["total_tracks"] == 10
        assert len(edition["links"]) == 1
        assert sum(len(v) for v in data["isrcs"].values()) == 2
        assert client.get("/api/album-covers/invalid").status_code == 404


def test_decisions_survive_merge_separation_and_rescan(legacy, tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    with closing(connect(legacy)) as db, db:
        apply_research(db, snapshot())
        db.execute("UPDATE track_metadata SET locked=1,kind='other' WHERE track_id=1")
        catalog.separate(db, 1, 2)
        with pytest.raises(ValueError):
            catalog.merge(db, 2, 1)
        catalog.separate(db, 1, 2, undo=True)
        catalog.merge(db, 2, 1)
        db.commit()
        scanner.scan(db, music, allow_empty=True)
        prepare(db)
        data = collection(db)
        assert data["kinds"][2] is None
        assert (
            db.execute("SELECT kind FROM track_metadata WHERE track_id=2").fetchone()[0] == "other"
        )
        assert data["research"][2]["canonical_title"] == "Canonical"
        assert data["albums"][0]["editions"][0]["tracks"][0]["track_id"] == 2
        assert not db.execute("pragma foreign_key_check").fetchall()


def test_manual_decision_replaces_review_and_is_final(legacy):
    with closing(connect(legacy)) as db:
        review = snapshot()
        entry = review["entries"][0]
        review["entries"] = [
            dict(entry, outcome="review", recording_mbid=None, editions=[], links=[])
        ]
        with db:
            apply_research(db, review)
        decision = snapshot()
        decision["batch"] = "manual"
        decision["entries"][0]["manual"] = True
        with db:
            apply_research(db, decision)
            apply_research(db, decision)
        item = collection(db)["research"][1]
        assert item["manual"] == 1 and item["outcome"] == "matched"
        assert item["recording_mbid"] == RECORDING
        decision["entries"][0]["reason"] = "changed"
        with pytest.raises(ValueError, match="existing decision"), db:
            apply_research(db, decision)
        decision["entries"][0]["manual"] = "yes"
        decision["batch"] = "other"
        with pytest.raises(TypeError, match="boolean"), db:
            apply_research(db, review | {"entries": [dict(decision["entries"][0])]})


def test_stale_review_rolls_back(legacy):
    with closing(connect(legacy)) as db:
        batch = snapshot()
        batch["entries"].append(dict(batch["entries"][0], id=2))
        with pytest.raises(ValueError, match="Stale"), db:
            apply_research(db, batch)
        assert collection(db)["albums"] == []
        assert collection(db)["research"] == {}


def test_classification():
    assert classify("Song (Remix)", "A", 300, [])[0] == "song"
    assert classify("One Hour Mix", "A", 3600, [])[0] == "dj_mix"
    assert classify("Unclear", "A", 3600, [])[0] == "unknown"
    assert classify("Episode", "A", 120, ["Series - Weekly Radio Show"])[:2] == (
        "radio_show",
        "Series",
    )


def test_content_kind():
    for source in ("dj_mix", "live_set", "album_mix", "radio_show"):
        assert content_kind(source, None) == "mix"
    for title in ("Song (Remix)", "Song (Original Mix)", "Extended Mix"):
        assert content_kind("song", title) == "song"
    assert content_kind("song", "A vs B [Mashup]") == "mix"
    assert content_kind("song", "A vs B [Mashup]", locked=True) == "song"
    assert content_kind("unknown", None) is None
    assert content_kind("unknown", "Top 10 | Electronic Music") == "mix"
