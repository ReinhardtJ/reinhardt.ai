import json
import sqlite3
from contextlib import closing

import pytest
from typer.testing import CliRunner

from music_index.cli import app
from music_index.database import connect
from music_index.enrichment import collection, move_research
from music_index.offers import apply_offers


def batch():
    item = {
        "release_id": 4,
        "title": "Release",
        "artist": "Artist",
        "provider": "Shop",
        "country": "DE",
        "source": "Catalogue",
        "checked_at": "2026-01-03",
    }
    offer = dict(
        item,
        url="https://example.org/a",
        kind="purchase",
        price_type="minimum",
        price_minor=600,
        currency="EUR",
        delivery="digital",
        confidence="confirmed",
        formats=[{"format": "FLAC", "lossless": True}, {"format": "AAC", "lossless": False}],
        track_ids=[1],
    )
    return {
        "batch": "sample",
        "offers": [offer],
        "checks": [dict(item, outcome="found", reason="Track list checked")],
    }


@pytest.fixture
def database(tmp_path):
    with closing(connect(tmp_path / "test.db", create=True)) as db:
        with db:
            db.executescript("""
                INSERT INTO tracks(id,title,artist) VALUES (1,'One','Artist'), (2,'Two','Artist');
                INSERT INTO albums(id,title,artist) VALUES(3,'Album','Artist');
                INSERT INTO releases(id,album_id,title) VALUES(4,3,'Release');
                INSERT INTO release_tracks(release_id,track_id,disc,position,source,confidence)
                VALUES(4,1,1,1,'test','high');
                INSERT INTO resource_links(release_id,provider,kind,url,status,source,checked_at)
                VALUES(4,'TIDAL','stream','https://example.org/s','available','test','2026-01-02');
            """)
        yield db


def test_preview_is_read_only_even_before_migration(database, tmp_path, monkeypatch):
    database.executescript("""
        DROP TABLE offer_checks;
        DROP TABLE offer_formats;
        DROP TABLE offer_tracks;
        DROP TABLE offer_details;
        PRAGMA user_version=4;
    """)
    assert collection(database)["offer_checks"] == {}
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    path = tmp_path / "offers.json"
    path.write_text(json.dumps(batch()))
    args = ["offers", str(path)]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert database.execute("pragma user_version").fetchone()[0] == 4
    assert CliRunner().invoke(app, [*args, "--apply"]).exit_code == 0
    assert database.execute("pragma user_version").fetchone()[0] == 5
    with database:
        apply_offers(database, batch())
    data = collection(database)
    links = data["albums"][0]["editions"][0]["links"]
    assert {x["kind"] for x in links} == {"purchase", "stream"}
    details = next(x["offer"] for x in links if x["kind"] == "purchase")
    assert details["price_minor"] == 600
    assert details["track_ids"] == [1]
    assert len(details["formats"]) == 2
    assert len(data["offer_checks"]["r4"]) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"url": "javascript:alert(1)"},
        {"kind": "stream"},
        {"title": "Wrong"},
        {"track_ids": [2]},
        {"track_ids": []},
        {"price_minor": -5},
        {"price_minor": 1.99},
        {"currency": None},
        {"kind": "free"},
        {"country": "de"},
        {"confidence": "guess"},
    ],
)
def test_invalid_snapshot_is_atomic(database, changes):
    snapshot = batch()
    snapshot["offers"].append(dict(snapshot["offers"][0], **changes))
    with pytest.raises((ValueError, sqlite3.IntegrityError)), database:
        apply_offers(database, snapshot)
    assert database.execute("select count(*) from resource_links").fetchone()[0] == 1
    assert not database.execute("select 1 from offer_details").fetchone()


def test_checked_offers_follow_merges(database):
    snapshot = batch()
    snapshot["checks"].append(
        dict(snapshot["checks"][0], track_id=1, release_id=None, title="One", outcome="error")
    )
    with database:
        apply_offers(database, snapshot)
        move_research(database, 2, 1)
    data = collection(database)
    assert data["offer_checks"]["t2"][0]["outcome"] == "error"
    assert database.execute("select track_id from offer_tracks").fetchone()[0] == 2


def test_track_without_metadata_can_receive_an_offer(database):
    data = batch()
    data["offers"] = [
        dict(
            data["offers"][0],
            release_id=None,
            track_id=1,
            title="One",
            track_ids=[],
            price_minor=0,
            currency=None,
            kind="free",
            price_type="free",
        )
    ]
    with database:
        apply_offers(database, data)
    result = collection(database)
    assert 1 not in result["research"]
    assert result["unassigned_links"][1][0]["offer"]["price_minor"] == 0
