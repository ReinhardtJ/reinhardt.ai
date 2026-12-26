import json

import pytest
from helpers import open_catalog, run, sql
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from music_index.cli import app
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
    db = open_catalog(tmp_path / "test.db", create=True)
    for statement in [
        "\n                INSERT INTO tracks(id,title,artist) VALUES (1,'One','Artist'), (2,'Two','Artist')",
        "\n                INSERT INTO albums(id,title,artist) VALUES(3,'Album','Artist')",
        "\n                INSERT INTO releases(id,album_id,title) VALUES(4,3,'Release')",
        "\n                INSERT INTO release_tracks(release_id,track_id,disc,position,source,confidence)\n                VALUES(4,1,1,1,'test','high')",
        "\n                INSERT INTO resource_links(release_id,provider,kind,url,status,source,checked_at)\n                VALUES(4,'TIDAL','stream','https://example.org/s','available','test','2026-01-02')\n            ",
    ]:
        sql(db, statement)
    return db


def test_preview_is_read_only_even_before_migration(database, tmp_path, monkeypatch):
    for table in ("offer_checks", "offer_formats", "offer_tracks", "offer_details"):
        sql(database, f"DROP TABLE {table}")
    sql(database, "ALTER TABLE playlist_entries DROP COLUMN added_at")
    sql(database, "DROP INDEX files_audio")
    sql(database, "ALTER TABLE files DROP COLUMN audio_hash")
    sql(database, "DROP TABLE sync_state")
    sql(database, "DROP TABLE plays")
    sql(database, "DROP TABLE track_feedback")
    sql(database, "DROP TABLE sync_issues")
    sql(database, "DROP TABLE alembic_version")
    sql(database, "PRAGMA user_version=4")
    before = (tmp_path / "test.db").read_bytes()
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    path = tmp_path / "offers.json"
    path.write_text(json.dumps(batch()))
    args = ["offers", str(path)]
    assert CliRunner().invoke(app, args).exit_code == 0
    assert (tmp_path / "test.db").read_bytes() == before
    assert CliRunner().invoke(app, [*args, "--apply"]).exit_code == 0
    run(database, apply_offers, batch())
    data = run(database, collection)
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
    with pytest.raises((ValueError, IntegrityError)):
        run(database, apply_offers, snapshot)
    assert sql(database, "select count(*) from resource_links") == [(1,)]
    assert not sql(database, "select 1 from offer_details")


def test_checked_offers_follow_merges(database):
    snapshot = batch()
    snapshot["checks"].append(
        dict(snapshot["checks"][0], track_id=1, release_id=None, title="One", outcome="error")
    )
    run(database, apply_offers, snapshot)
    run(database, move_research, 2, 1)
    data = run(database, collection)
    assert data["offer_checks"]["t2"][0]["outcome"] == "error"
    assert sql(database, "select track_id from offer_tracks") == [(2,)]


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
    run(database, apply_offers, data)
    result = run(database, collection)
    assert 1 not in result["research"]
    assert result["unassigned_links"][1][0]["offer"]["price_minor"] == 0
