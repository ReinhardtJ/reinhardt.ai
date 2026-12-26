import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from helpers import open_catalog, run, sql
from starlette.testclient import TestClient
from test_index import song
from typer.testing import CliRunner

from music_index import catalog, cli, scanner, web
from music_index.cli import app
from music_index.sync import rules, service, state
from music_index.sync.navidrome import read_server
from music_index.sync.rules import (
    Feedback,
    IndexedPlaylist,
    ServerPlaylist,
    ServerState,
    Song,
    SourceUnavailable,
)

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)
FIRST, SECOND = "2026-12-26T12:00:00Z", "2026-12-26T13:00:00Z"
OLD = NOW - timedelta(days=30)


# Rules


def server(*names, created=NOW, name="List", available=None):
    songs = tuple(Song(n, f"{n}.mp3", n.upper(), None, 1, f"u/{n}") for n in names)
    return ServerState(
        (ServerPlaylist("p", name, "u", created, songs),),
        frozenset(names if available is None else available),
    )


def decide(state, before=None, now=NOW, unknown=()):
    def find_track(item):
        return None if item.id in unknown else ord(item.id)

    return rules.plan(state, {"p": before} if before else {}, find_track, now)


def dates(playlist):
    return [(entry.song_id, entry.added_at) for entry in playlist.entries]


def test_only_songs_of_observed_playlists_get_a_date():
    (new,) = decide(server("a", "b")).save
    assert dates(new) == [("a", FIRST), ("b", FIRST)]
    (old,) = decide(server("a", created=OLD)).save
    assert dates(old) == [("a", None)]
    # An unknown date stays unknown, also when the playlist changes.
    (after,) = decide(server("b", "a", created=OLD), old, LATER).save
    assert dates(after) == [("b", SECOND), ("a", None)]


def test_order_name_and_repetition_keep_dates():
    (before,) = decide(server("a", "b")).save
    assert decide(server("a", "b"), before, LATER).unchanged == 1
    (after,) = decide(server("b", "a", "a", name="New"), before, LATER).save
    assert dates(after) == [("b", FIRST), ("a", FIRST), ("a", SECOND)]
    assert rules.changes(before, after) == {
        "name": "New",
        "renamed_from": "List",
        "added": ["A"],
        "removed": [],
        "reordered": True,
    }


def test_unknown_file_leaves_the_playlist_alone():
    (before,) = decide(server("a")).save
    result = decide(server("a", "b"), before, LATER, unknown="b")
    assert not result.save and not result.remove
    assert [(i.kind, i.path) for i in result.issues] == [("unknown_file", "b.mp3")]


def test_songs_lost_by_the_server_are_reported():
    (before,) = decide(server("a", "b", "c")).save
    # "b" was removed by hand, so the server still has it.
    result = decide(server("a", available="ab"), before, LATER)
    assert dates(result.save[0]) == [("a", FIRST)]
    assert [(i.kind, i.title) for i in result.issues] == [("lost_on_server", "C")]


def test_losses_stay_open_until_resolved():
    lost = rules.Issue("lost_on_server", "p", "List", "C", ord("c"))
    stale = rules.Issue("unknown_file", "p", "List", "D", path="d.mp3")
    result = decide(server("a"))
    (without,) = result.save
    (back,) = decide(server("a", "c")).save
    assert rules.open_issues([lost, stale], result, {"p": without}) == [lost]
    assert rules.open_issues([lost], result, {"p": back}) == []
    assert rules.open_issues([lost], result, {}) == []


def listen(plays=(), feedback=(), available="ab"):
    songs = {n: Song(n, f"{n}.mp3", n, None, 1, "u") for n in "ab"}
    return ServerState((), frozenset(available), songs, tuple(plays), tuple(feedback))


def test_plays_accumulate_once_per_track():
    state = listen([("a", FIRST), ("b", FIRST), ("b", SECOND), ("gone", FIRST)])
    assert rules.new_plays(state, {(1, FIRST)}, lambda _: 1) == {(1, SECOND)}
    assert rules.new_plays(state, set(), lambda song: None) == set()


def test_feedback_follows_the_server_until_it_loses_the_song():
    liked, rated = Feedback("a", True, FIRST, None), Feedback("b", False, None, 4)
    find_track = {"a": 1, "b": 2}.get
    decide_on = lambda state, known: rules.current_feedback(
        state, known, lambda s: find_track(s.id)
    )
    known = decide_on(listen(feedback=[liked, rated]), {})
    assert known == {1: liked, 2: rated}
    # "a" is gone from the server, while the rating of "b" was removed by hand.
    assert decide_on(listen(available="b"), known) == {1: liked}
    both = rules.current_feedback(listen(feedback=[liked, rated]), {}, lambda _: 1)
    assert both == {1: Feedback("a", True, FIRST, 4)}


def test_deleted_playlist_is_removed():
    before = IndexedPlaylist("gone", "Gone", "u", ())
    result = rules.plan(server("a"), {"gone": before}, lambda _: 1, NOW)
    assert result.remove == [before]


# Navidrome


@pytest.fixture
def navidrome(tmp_path):
    path = tmp_path / "navidrome.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            """CREATE TABLE user(id, user_name);
            CREATE TABLE playlist(id, name, comment, owner_id, created_at, rules);
            CREATE TABLE playlist_tracks(id INTEGER, playlist_id, media_file_id);
            CREATE TABLE media_file(id, path, title, artist, album_id, duration, missing);
            CREATE TABLE scrobbles(media_file_id, user_id, submission_time INTEGER);
            CREATE TABLE annotation(user_id, item_id, item_type, starred, starred_at, rating);
            INSERT INTO user VALUES ('u1','admin'),('u2','other');
            INSERT INTO playlist VALUES
              ('p1','Mine','','u1','2026-12-26 11:59:00.123456789+00:00',NULL),
              ('p2','Smart','','u1','2026-12-26 11:59:00+00:00','{"all":[]}'),
              ('p3','Mix','Daily' || char(10) || 'nb1:abc','u1','2026-12-26 11:59:00+00:00',''),
              ('p4','Foreign','','u2','2026-12-26 11:59:00+00:00','');
            INSERT INTO media_file VALUES
              ('a','a.wav','A','Artist','al',1.6,0),('b','b.wav','B','','al',0,0),
              ('m','m.wav','M','','al',1,1);
            -- The tenth position must not sort before the second.
            INSERT INTO playlist_tracks VALUES (10,'p1','a'),(2,'p1','b'),(1,'p4','a');"""
        )
    return path


def execute(path, statement):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement)


def test_navidrome_reads_only_own_regular_playlists(navidrome):
    state = read_server(navidrome, "admin", "https://n")
    (playlist,) = state.playlists
    assert (playlist.name, playlist.url) == ("Mine", "https://n/app/#/playlist/p1/show")
    assert playlist.created_at.tzinfo and state.available == {"a", "b"}
    assert playlist.songs == (
        Song("b", "b.wav", "B", None, None, "https://n/app/#/album/al/show"),
        Song("a", "a.wav", "A", "Artist", 2, "https://n/app/#/album/al/show"),
    )


def test_unexpected_navidrome_is_unavailable(navidrome, tmp_path):
    with pytest.raises(SourceUnavailable):
        read_server(tmp_path / "none.db", "admin", "u")
    with pytest.raises(SourceUnavailable):
        read_server(navidrome, "nobody", "u")
    execute(navidrome, "ALTER TABLE media_file DROP COLUMN missing")
    with pytest.raises(SourceUnavailable):
        read_server(navidrome, "admin", "u")


def test_navidrome_reads_plays_and_feedback_of_the_user(navidrome):
    execute(navidrome, "INSERT INTO scrobbles VALUES ('a','u1',1798286400),('b','u2',1798286400)")
    execute(
        navidrome,
        """INSERT INTO annotation VALUES
        ('u1','a','media_file',1,'2026-12-26 13:00:00.5+01:00',0),
        ('u1','b','media_file',0,NULL,4),('u1','m','media_file',0,NULL,0),
        ('u1','al','album',1,NULL,5),('u2','m','media_file',1,NULL,5)""",
    )
    result = read_server(navidrome, "admin", "u")
    assert result.plays == (("a", FIRST),)
    assert result.feedback == (Feedback("a", True, FIRST, None), Feedback("b", False, None, 4))


# One sync


@pytest.fixture
def setup(tmp_path, navidrome, monkeypatch):
    monkeypatch.setattr(service, "SETTLE_SECONDS", 0)
    root = tmp_path / "music"
    root.mkdir()
    song(root / "a.wav", "A", sample=1)
    song(root / "b.wav", "B", sample=2)
    path = tmp_path / "index.db"
    db = open_catalog(path, create=True)

    def sync(now=NOW, **options):
        return service.sync(
            path, root, lambda: read_server(navidrome, "admin", "u"), now, **options
        )

    return db, root, navidrome, sync


def entries(db):
    return sql(
        db,
        """SELECT p.name, e.position, x.track_id, e.added_at FROM playlist_entries e
        JOIN playlists p ON p.id=e.playlist_id JOIN external_tracks x ON x.id=e.external_track_id
        ORDER BY 1,2""",
    )


def test_sync_follows_files_and_playlists(setup):
    db, root, navidrome, sync = setup
    first = sync()
    assert first["files"]["new_tracks"] == 2 and not first["issues"]
    assert entries(db) == [("Mine", 1, 2, FIRST), ("Mine", 2, 1, FIRST)]
    assert sync(LATER)["playlists"] == {"saved": [], "removed": [], "unchanged": 1}

    # Renamed and retagged on disk, while the server still has the previous path.
    (root / "a.wav").unlink()
    song(root / "c.wav", "Other", sample=1)
    result = sync(LATER)
    assert result["files"]["new_tracks"] == 0 and result["playlists"]["unchanged"] == 1
    execute(navidrome, "UPDATE media_file SET path='c.wav', title='Other' WHERE id='a'")
    sync(LATER)
    assert entries(db) == [("Mine", 1, 2, FIRST), ("Mine", 2, 1, FIRST)]

    sql(db, "INSERT INTO playlists(platform,external_id,name,url) VALUES ('Spotify','p1','S','u')")
    execute(navidrome, "DELETE FROM playlist WHERE id='p1'")
    assert sync(LATER)["playlists"]["removed"] == ["Mine"]
    assert sql(db, "SELECT name FROM playlists") == [("S",)]
    assert not entries(db) and not sql(db, "SELECT * FROM external_tracks")
    assert len(run(db, catalog.library)) == 2


def test_listening_data_reaches_the_library(setup):
    db, _, navidrome, sync = setup
    execute(navidrome, "INSERT INTO scrobbles VALUES ('a','u1',1798286400),('b','u1',1798286400)")
    execute(navidrome, "INSERT INTO scrobbles VALUES ('b','u1',1798290000)")
    execute(navidrome, "INSERT INTO annotation VALUES ('u1','a','media_file',1,NULL,3)")
    assert sync()["listening"] == {"new_plays": 3, "favorites": 1, "ratings": 1}
    assert sync(LATER)["listening"]["new_plays"] == 0
    # Both were played at the same time, so that counts once.
    run(db, catalog.merge, 2, 1)
    (track,) = run(db, catalog.library)
    assert (track["play_count"], track["last_played_at"]) == (2, SECOND)
    assert (track["favorite"], track["favorited_at"], track["rating"]) == (True, None, 3)
    assert sync(LATER)["listening"] == {"new_plays": 0, "favorites": 1, "ratings": 1}


def test_unreadable_server_only_skips_playlists(setup):
    db, root, navidrome, sync = setup
    sync()
    before = entries(db)
    song(root / "c.wav", "C", sample=3)
    execute(navidrome, "DROP TABLE playlist_tracks")
    result = sync(LATER)
    assert result["files"]["new_tracks"] == 1 and "skipped" in result["playlists"]
    assert entries(db) == before


def test_mass_removal_needs_confirmation(setup):
    db, root, navidrome, sync = setup
    for number in range(30):
        song(root / f"{number}.wav", str(number), sample=number + 10)
    for number in range(4):
        execute(
            navidrome,
            f"""INSERT INTO playlist VALUES
            ('x{number}','X','','u1','2026-12-26 11:59:00+00:00','')""",
        )
    sync()
    # Moving and retagging everything is no loss.
    (root / "folder").mkdir()
    for number in range(30):
        (root / f"{number}.wav").unlink()
        song(root / f"folder/{number}.wav", "New", sample=number + 10)
    assert sync()["files"]["retagged"] == 30

    execute(navidrome, "DELETE FROM playlist WHERE id LIKE 'x%'")
    song(root / "c.wav", "C", sample=3)
    with pytest.raises(service.TooManyRemovals, match="playlists"):
        sync()
    # Files and playlists are committed together.
    assert not sql(db, "SELECT 1 FROM paths WHERE path='c.wav'")
    assert len(sync(accept_removals=True)["playlists"]["removed"]) == 4

    for path in (root / "folder").iterdir():
        path.unlink()
    with pytest.raises(service.TooManyRemovals, match="files"):
        sync()
    assert sync(accept_removals=True)["files"]["removed_paths"] == 30


def test_recent_files_postpone_the_sync(setup, monkeypatch):
    db, _, _, sync = setup
    monkeypatch.setattr(service, "SETTLE_SECONDS", 60)
    with pytest.raises(scanner.Unsettled):
        sync()
    assert not run(db, catalog.library)


def test_index_stays_writable_while_files_are_read(setup, monkeypatch):
    db, _, _, sync = setup
    sync()
    take_inventory = scanner.take_inventory

    def edit_meanwhile(*args, **kwargs):
        sql(db, "UPDATE tracks SET notes='edited'")
        return take_inventory(*args, **kwargs)

    monkeypatch.setattr(scanner, "take_inventory", edit_meanwhile)
    sync(LATER)
    assert sql(db, "SELECT DISTINCT notes FROM tracks") == [("edited",)]


def test_outcome_is_recorded(setup, monkeypatch):
    db, _, navidrome, sync = setup

    def status(now):
        result = run(db, state.status, now)
        return result["attempted_at"], result["succeeded_at"], result["error"], result["stale"]

    assert status(NOW) == (None, None, None, True)
    sync()
    assert status(NOW) == (FIRST, FIRST, None, False)
    monkeypatch.setattr(service, "SETTLE_SECONDS", 60)
    sql(db, "UPDATE paths SET ctime_ns=0")
    with pytest.raises(scanner.Unsettled):
        sync(LATER)
    assert status(LATER) == (SECOND, FIRST, None, False)
    monkeypatch.setattr(service, "SETTLE_SECONDS", 0)
    execute(navidrome, "DROP TABLE playlist_tracks")
    sync(LATER)
    assert "playlist_tracks" in status(LATER)[2]
    monkeypatch.setattr(scanner, "media_paths", lambda _: [])
    with pytest.raises(ValueError, match="No media"):
        sync(LATER + timedelta(minutes=1))
    _, succeeded, error, stale = status(LATER + timedelta(minutes=1))
    assert succeeded == FIRST and "No media" in error and stale


def test_lost_song_is_shown_until_dismissed(setup, tmp_path):
    db, root, navidrome, sync = setup
    sync()
    execute(navidrome, "DELETE FROM playlist_tracks WHERE media_file_id='a'")
    execute(navidrome, "DELETE FROM media_file WHERE id='a'")
    sync()
    sync(LATER)
    client = TestClient(web.create_app(tmp_path / "index.db", root), base_url="http://localhost")
    (issue,) = client.get("/api/sync").json()["issues"]
    assert (issue["kind"], issue["track_id"], issue["since"]) == ("lost_on_server", 1, FIRST)
    # An open issue does not prevent a merge, and follows it.
    run(db, catalog.merge, 2, 1)
    assert client.get("/api/sync").json()["issues"][0]["track_id"] == 2
    url = f"/api/sync/issues/{issue['id']}"
    assert client.delete(url).status_code == 403
    origin = {"Origin": "http://localhost"}
    assert client.delete(url, headers=origin).status_code == 204
    assert client.delete(url, headers=origin).status_code == 404
    sync(LATER)
    assert not client.get("/api/sync").json()["issues"]


@pytest.fixture
def environment(setup, tmp_path, monkeypatch):
    _, root, navidrome, _ = setup
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "index.db"))
    monkeypatch.setenv("MUSIC_PATH", str(root))
    monkeypatch.setenv("NAVIDROME_DATABASE", str(navidrome))
    monkeypatch.setenv("NAVIDROME_URL", "https://n/")
    return monkeypatch


def invoke(*args):
    return CliRunner().invoke(app, args)


def test_command_previews_by_default(setup, environment):
    db = setup[0]
    preview = invoke("sync")
    assert preview.exit_code == 0 and not json.loads(preview.output)["applied"]
    assert not entries(db) and invoke("sync-health").exit_code == 1
    assert invoke("sync", "--apply").exit_code == 0
    assert len(entries(db)) == 2 and invoke("sync-health").exit_code == 0
    environment.delenv("NAVIDROME_URL")
    assert invoke("sync").exit_code == 1


def test_service_continues_after_a_failure(setup, environment):
    db, root, *_ = setup
    hidden = root.with_name("hidden")
    root.rename(hidden)
    pauses = []

    def sleep(seconds):
        pauses.append(seconds)
        if len(pauses) == 2:
            raise KeyboardInterrupt
        hidden.rename(root)

    environment.setattr(cli.time, "sleep", sleep)
    environment.setattr(cli.signal, "signal", lambda *_: None)
    result = invoke("sync", "--every", "15")
    assert "Missing music folder" in result.output and pauses == [900, 900]
    assert len(entries(db)) == 2
    assert invoke("sync", "--every", "15", "--accept-removals").exit_code == 2
