import json
import shutil
import subprocess
import wave
from io import BytesIO

import pytest
from helpers import open_catalog, run, sql
from mutagen.id3 import APIC, TALB, TIT2, TPE1, TXXX, UFID
from mutagen.wave import WAVE
from PIL import Image
from sqlalchemy.exc import OperationalError
from starlette.testclient import TestClient
from typer.testing import CliRunner

from music_index import catalog, scanner, web
from music_index.cli import app
from music_index.database import open_engine


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


@pytest.fixture
def db(tmp_path):
    return open_catalog(tmp_path / "index.db", create=True)


def song(path, title="Überall", artist="Fünf", extra="1", sample=0):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        stream.writeframes(bytes([sample]) * 1600)
    sound = WAVE(path)
    sound.add_tags()
    for item in [
        TPE1(text=artist),
        TIT2(text=title),
        TALB(text="Test"),
        APIC(type=3, mime="image/jpeg", data=b"image"),
        UFID(owner="http://musicbrainz.org", data=b"abc"),
        TXXX(desc="test", text=[extra, "2"]),
    ]:
        sound.tags.add(item)
    sound.save()
    return path


def test_read_only_and_incremental(db, root, tmp_path):
    path = song(root / "track.WAV")
    before = path.read_bytes(), path.stat().st_mtime_ns
    (root / ".stversions").mkdir()
    song(root / ".stversions" / "old.wav")
    (root / "alias.wav").symlink_to(path)
    (root / "readme.txt").write_text("ignored")
    assert run(db, scanner.scan, root)["paths"] == 1
    (t,) = run(db, catalog.matches, "u\u0308berall")
    assert t["path"] == "track.WAV"
    assert t["original"] == "unknown" and t["present"]
    assert t["recording_mbid"] == "abc" and t["has_cover"]
    assert t["lossless"] and t["bit_depth"] == 16
    assert run(db, catalog.details, t)["tags"]["TXXX:test"] == ["1", "2"]
    assert not run(db, catalog.matches, review=True)
    catalog_file = tmp_path / "index.db"
    unchanged = catalog_file.read_bytes(), catalog_file.stat().st_mtime_ns
    assert run(db, scanner.scan, root)["hashed"] == 0
    assert unchanged == (catalog_file.read_bytes(), catalog_file.stat().st_mtime_ns)
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)


def test_move_copy_and_restore(db, root):
    path = song(root / "a.wav")
    run(db, scanner.scan, root)
    (track,) = run(db, catalog.library)
    run(db, catalog.mark_original, track["id"], "yes", "Bandcamp", "2026-01-05")
    moved = path.rename(root / "b.wav")
    run(db, scanner.scan, root)
    shutil.copyfile(moved, path)
    run(db, scanner.scan, root)
    (copy,) = run(db, catalog.duplicates)
    assert copy["match"] == "sha256" and copy["items"] == ["a.wav", "b.wav"]
    assert len(run(db, catalog.library)) == 1
    path.unlink()
    moved.rename(root.parent / "outside.wav")
    with pytest.raises(ValueError):
        run(db, scanner.scan, root)
    assert run(db, catalog.stats)["paths"] == 2
    run(db, scanner.scan, root, allow_empty=True)
    assert len(run(db, catalog.matches, missing=True)) == 1
    (root.parent / "outside.wav").rename(path)
    run(db, scanner.scan, root, full=True)
    (restored,) = run(db, catalog.library)
    assert restored["id"] == track["id"]
    assert restored["original"] == "yes" and restored["source"] == "Bandcamp"
    assert restored["purchased_on"] == "2026-01-05" and restored["present"]


def test_new_audio_does_not_inherit_provenance(db, root):
    path = song(root / "a.wav")
    initial = path.read_bytes()
    run(db, scanner.scan, root)
    sql(db, "UPDATE tracks SET notes='keep'")
    run(db, catalog.mark_original, 1, "no")
    song(path, "New audio", sample=1)
    assert run(db, scanner.scan, root)["retagged"] == 0
    (new,) = run(db, catalog.library)
    assert new["id"] == 1 and new["title"] == "New audio"
    assert new["original"] == "unknown" and new["notes"] == "keep"
    path.write_bytes(initial)
    run(db, scanner.scan, root)
    (restored,) = run(db, catalog.matches, non_original=True)
    assert restored["title"] == "Überall"


def provenance(db):
    return [
        (t["id"], t["path"], t["title"], t["original"], t["source"], t["purchased_on"])
        for t in run(db, catalog.library)
        if t["present"]
    ]


def test_tag_edit_and_rename_keep_provenance(db, root):
    path = song(root / "a.wav")
    initial = path.read_bytes()
    run(db, scanner.scan, root)
    run(db, catalog.mark_original, 1, "yes", "Bandcamp", "2026-01-05")
    bought = ("yes", "Bandcamp", "2026-01-05")

    song(path, "Tags")
    assert run(db, scanner.scan, root)["retagged"] == 1
    assert provenance(db) == [(1, "a.wav", "Tags", *bought)]

    path.unlink()
    song(root / "b.wav", "Tags and name")
    assert run(db, scanner.scan, root)["new_tracks"] == 0
    assert provenance(db) == [(1, "b.wav", "Tags and name", *bought)]

    # A later decision also applies when earlier tags come back.
    run(db, catalog.mark_original, 1, "no", "YouTube")
    (root / "b.wav").write_bytes(initial)
    run(db, scanner.scan, root)
    assert provenance(db) == [(1, "b.wav", "Überall", "no", "YouTube", "2026-01-05")]

    # The track is recognized after an absence as well.
    (root / "b.wav").unlink()
    run(db, scanner.scan, root, allow_empty=True)
    song(root / "c.wav", "Back")
    run(db, scanner.scan, root)
    assert provenance(db) == [(1, "c.wav", "Back", "no", "YouTube", "2026-01-05")]


def test_retagged_files_with_swapped_paths(db, root):
    song(root / "a.wav", "A", sample=1)
    song(root / "b.wav", "B", sample=2)
    run(db, scanner.scan, root)
    run(db, catalog.mark_original, 1, "yes", "Bandcamp")
    song(root / "a.wav", "New B", sample=2)
    song(root / "b.wav", "New A", sample=1)
    run(db, scanner.scan, root)
    assert sorted(provenance(db)) == [
        (1, "b.wav", "New A", "yes", "Bandcamp", None),
        (2, "a.wav", "New B", "unknown", None, None),
    ]


def test_moved_audio_leaves_its_old_path_to_a_new_track(db, root):
    song(root / "a.wav", "A", sample=1)
    run(db, scanner.scan, root)
    song(root / "b.wav", "Moved", sample=1)
    song(root / "a.wav", "Other", sample=2)
    run(db, scanner.scan, root)
    assert [(t[0], t[1]) for t in sorted(provenance(db))] == [(1, "b.wav"), (2, "a.wav")]


def test_unclear_audio_matches_are_not_assigned(db, root):
    song(root / "a.wav", "A")
    song(root / "b.wav", "B")
    run(db, scanner.scan, root)
    # A copy with other tags stays a track of its own.
    song(root / "c.wav", "C")
    assert run(db, scanner.scan, root)["new_tracks"] == 1
    for name in "abc":
        (root / f"{name}.wav").unlink()
    song(root / "d.wav", "D")
    result = run(db, scanner.scan, root)
    assert result["retagged"] == 0 and result["new_tracks"] == 1


def test_scan_completes_missing_audio_hashes(db, root):
    song(root / "a.wav")
    run(db, scanner.scan, root)
    complete = sql(db, "SELECT audio_hash FROM files")
    assert complete[0][0]
    sql(db, "UPDATE files SET audio_hash=NULL")
    assert run(db, scanner.scan, root)["hashed"] == 0
    assert sql(db, "SELECT audio_hash FROM files") == complete


def test_identical_names_or_ids_are_only_candidates(db, root):
    song(root / "a.wav")
    song(root / "b.wav", extra="different data")
    run(db, scanner.scan, root)
    assert {g["match"] for g in run(db, catalog.duplicates)} == {
        "recording_mbid",
        "artist_title",
        "similar",
    }
    assert run(db, catalog.stats)["tracks"] == 2


def test_swap_paths(db, root):
    a = song(root / "a.wav", "A")
    b = song(root / "b.wav", "B")
    run(db, scanner.scan, root)
    tmp = a.rename(root / "tmp")
    b.rename(a)
    tmp.rename(b)
    run(db, scanner.scan, root)
    assert [(t["id"], t["path"]) for t in run(db, catalog.library)] == [(1, "b.wav"), (2, "a.wav")]


def test_error_and_placeholder(db, root):
    (root / "bad.mp3").write_bytes(b"not audio")
    song(root / "good.wav", artist="Unknown")
    assert run(db, scanner.scan, root)["errors"] == 1
    assert run(db, catalog.stats)["placeholders"] == 1
    assert len(run(db, catalog.matches, review=True)) == 2
    (broken,) = run(db, catalog.matches, errors=True)
    assert broken["title"] is None and broken["display_title"] == "bad"
    assert broken["present"]


def test_offline_entry_and_rollback(db, root, monkeypatch):
    song(root / "local.wav")
    run(db, scanner.scan, root)
    sql(db, "INSERT INTO tracks(title) VALUES ('Remote only')")
    (remote,) = run(db, catalog.matches, missing=True)
    assert remote["title"] == "Remote only"
    assert run(db, catalog.details, remote)["tags"] == {}
    with pytest.raises(ValueError):
        run(db, catalog.mark_original, remote["id"], "yes")
    (root / "local.wav").unlink()
    song(root / "new.wav", title="B")

    def abort(path):
        raise PermissionError("offline")

    monkeypatch.setattr(scanner, "read_metadata", abort)
    with pytest.raises(PermissionError):
        run(db, scanner.scan, root)
    assert [t["path"] for t in run(db, catalog.matches, "Überall")] == ["local.wav"]


def test_cli(root, tmp_path):
    song(root / "a.wav")
    runner = CliRunner(env={"MUSIC_PATH": str(root), "DATABASE_PATH": str(tmp_path / "catalog.db")})
    assert runner.invoke(app, ["scan"]).exit_code == 0
    assert runner.invoke(app, ["mark-original", "1", "--source", "Bandcamp"]).exit_code == 0
    assert runner.invoke(app, ["mark-original", "1", "--purchased-on", "not-a-date"]).exit_code == 1
    result = runner.invoke(app, ["list", "--json"])
    assert json.loads(result.stdout)[0]["source"] == "Bandcamp"
    assert json.loads(runner.invoke(app, ["show", "1"]).stdout)["title"] == "Überall"
    assert (
        json.loads(runner.invoke(app, ["search", "fünf", "--json"]).stdout)[0]["original"] == "yes"
    )
    assert runner.invoke(app, ["scan"], env={"DATABASE_PATH": str(root / "test.db")}).exit_code == 1
    assert not (root / "test.db").exists()


def test_report_keeps_metadata_as_text(root, tmp_path):
    song(root / "test.wav", title="</script><script>alert(1)</script>")
    runner = CliRunner(env={"MUSIC_PATH": str(root), "DATABASE_PATH": str(tmp_path / "report.db")})
    assert runner.invoke(app, ["scan"]).exit_code == 0
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 0
    assert "</script><script>" not in result.stdout
    assert r"\u003c/script>" in result.stdout


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed for synthetic audio")
@pytest.mark.parametrize(
    "ext,video", [("mp3", False), ("flac", False), ("m4a", False), ("mp4", True)]
)
def test_formats(db, root, ext, video):
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=0.25"]
    if video:
        cmd += ["-f", "lavfi", "-i", "color=size=16x16:duration=0.25", "-c:v", "mpeg4"]
    subprocess.run(
        [
            *cmd,
            "-metadata",
            "title=Song",
            "-metadata",
            "artist=Test",
            "-metadata",
            "album=Demo",
            "-metadata",
            "track=1/10",
            "-metadata",
            "date=2020",
            str(root / f"song.{ext}"),
        ],
        check=True,
    )
    assert run(db, scanner.scan, root)["errors"] == 0
    (t,) = run(db, catalog.library)
    assert t["format"] == ext.upper() and t["is_video"] == video
    assert t["lossless"] == (ext == "flac")
    assert t["title"] == "Song" and t["artist"] == "Test" and t["album"] == "Demo"
    assert t["date"] == "2020" and t["track_number"].split("/")[0] == "1"
    assert t["sample_rate_hz"] and t["duration_seconds"] > 0


def test_web_is_read_only(root, db, tmp_path):
    path = song(root / "track.wav")
    run(db, scanner.scan, root)
    database = tmp_path / "index.db"
    before = (database.read_bytes(), path.read_bytes())
    with (
        open_engine(database).connect() as conn,
        pytest.raises(OperationalError, match="readonly"),
    ):
        conn.exec_driver_sql("UPDATE tracks SET notes='no write'")
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    for name in ["index.html", "icon.svg", "assets/index-abc.js", "assets/index-abc.css"]:
        (ui / name).write_text("x")
    with TestClient(web.create_app(database, root, ui=ui), base_url="http://localhost") as client:
        for route in ["/", "/icon.svg", "/assets/index-abc.js", "/assets/index-abc.css"]:
            assert client.get(route).status_code == 200
        script = client.get("/assets/index-abc.js")
        assert script.headers["content-type"].startswith("text/javascript")
        assert "immutable" in client.get("/assets/index-abc.css").headers["cache-control"]
        assert client.get("/").headers["cache-control"] == "no-store"
        for route in ["/assets", "/assets/missing.js", "/assets/%2e%2e", "/app.js", "/.hidden"]:
            assert client.get(route).status_code == 404
        assert client.get("/api/library", headers={"Host": "invalid.local"}).status_code == 400
        for method in ["POST", "DELETE", "PATCH", "PUT"]:
            assert client.request(method, "/api/tracks/1").status_code == 405
        (row,) = client.get("/api/library").json()["tracks"]
        assert row["present"] and "review" not in row
        assert client.get("/api/tracks/1").json()["tags"]["TIT2"] == ["Überall"]
        assert client.get("/api/tracks/999").status_code == 404
        assert client.get("/api/covers/" + row["sha256"]).status_code == 404
        assert client.get("/track.wav").status_code == 404
    assert before == (database.read_bytes(), path.read_bytes())


def test_audio_uses_only_present_unchanged_indexed_files(root, db, tmp_path):
    path = song(root / "track.WAV")
    data = path.read_bytes()
    run(db, scanner.scan, root)
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://localhost"
    ) as client:
        (track,) = client.get("/api/library").json()["tracks"]
        url = "/api/audio/" + track["sha256"]
        assert client.get("/api/audio/track.WAV").status_code == 404
        assert client.post(url).status_code == 405
        assert client.head(url).headers["content-type"] == "audio/wav"
        assert client.get(url).content == data
        piece = client.get(url, headers={"Range": "bytes=0-1"})
        assert piece.status_code == 206 and piece.content == data[:2]
        assert piece.headers["content-range"] == f"bytes 0-1/{len(data)}"
        assert piece.headers["cross-origin-resource-policy"] == "same-origin"

        moved = path.rename(tmp_path / "outside.wav")
        path.symlink_to(moved)
        assert client.get(url).status_code == 404
        path.unlink()
        assert client.get(url).status_code == 404
        run(db, scanner.scan, root, allow_empty=True)
        moved.rename(path)
        assert client.get(url).status_code == 404
        run(db, scanner.scan, root)
        assert client.get(url).status_code == 200
        path.write_bytes(data + b"changed")
        assert client.get(url).status_code == 404


def test_edit_original_status(root, db, tmp_path):
    path = song(root / "a.wav")
    before = path.read_bytes()
    shutil.copyfile(path, root / "copy.wav")
    run(db, scanner.scan, root)
    run(db, catalog.mark_original, 1, "yes", "Bandcamp", "2026-01-05")
    own = {"Origin": "http://localhost"}
    url = "/api/tracks/1/original"
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://localhost"
    ) as client:
        (track,) = client.get("/api/library").json()["tracks"]
        assert not track["multiple_versions"]
        body = {"sha256": track["sha256"], "previous": "yes", "original": "no"}

        def save(data, headers=own):
            return client.put(url, json=data, headers=headers)

        assert save(body, {}).status_code == 403
        assert save(body, {"Origin": "https://evil.example"}).status_code == 403
        assert client.put(url, headers=own, content="{}").status_code == 415
        for invalid in [
            [],
            {},
            {**body, "source": "other"},
            {**body, "original": []},
            {**body, "original": "maybe"},
            {**body, "previous": None},
        ]:
            assert save(invalid).status_code == 400
        assert save({**body, "sha256": "0" * 64}).status_code == 409
        assert save(body).json()["original"] == "no"
        assert save({**body, "original": "unknown"}).status_code == 409
        for previous, original in [("no", "unknown"), ("unknown", "yes")]:
            assert save({**body, "previous": previous, "original": original}).status_code == 200
            (updated,) = client.get("/api/library").json()["tracks"]
            assert updated["original"] == original
            assert updated["source"] == "Bandcamp" and updated["purchased_on"] == "2026-01-05"
        assert path.read_bytes() == before


def test_original_status_requires_one_present_version(root, db, tmp_path):
    first = song(root / "a.wav")
    second = song(root / "b.wav", title="Another")
    run(db, scanner.scan, root)
    run(db, catalog.merge, 1, 2)
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://localhost"
    ) as client:
        (track,) = client.get("/api/library").json()["tracks"]
        assert track["multiple_versions"]
        body = {"sha256": track["sha256"], "previous": "unknown", "original": "yes"}

        def save():
            return client.put(
                "/api/tracks/1/original", headers={"Origin": "http://localhost"}, json=body
            )

        assert save().status_code == 409
        first.unlink()
        second.unlink()
        run(db, scanner.scan, root, allow_empty=True)
        assert save().status_code == 409
        assert not sql(db, "SELECT 1 FROM files WHERE original!='unknown'")


def test_web_edits_the_shopping_list(root, db, tmp_path):
    song(root / "a.wav")
    song(root / "b.wav", title="Anders")
    run(db, scanner.scan, root)
    sql(db, "INSERT INTO albums(id, title, artist) VALUES (7, 'Album', 'Fünf')")
    own = {"Origin": "http://localhost"}
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://localhost"
    ) as client:

        def ids(response, status=200):
            assert response.status_code == status
            return [(e["track_id"], e["album_id"]) for e in response.json()["items"]]

        add = lambda body, headers=own: client.post("/api/procurement", json=body, headers=headers)
        assert add({"track_id": 1}, {}).status_code == 403
        assert add({"track_id": 1}, {"Origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/procurement", content="{}", headers=own).status_code == 415
        for body in [{"track_id": "1"}, {"track_id": True}, {"track_id": 1, "album_id": 7}, []]:
            assert add(body).status_code == 400
        assert add({"track_id": 99}).status_code == 404
        ids(add({"track_id": 1}))
        ids(add({"album_id": 7}))
        assert ids(add({"track_id": 1})) == [(1, None), (None, 7)]
        items = client.get("/api/library").json()["procurement"]
        order = [items[1]["id"], items[0]["id"]]
        assert (
            client.put("/api/procurement", json={"ids": order[:1]}, headers=own).status_code == 409
        )
        reordered = client.put("/api/procurement", json={"ids": order}, headers=own)
        assert ids(reordered) == [(None, 7), (1, None)]
        assert client.delete(f"/api/procurement/{order[0]}").status_code == 403
        assert ids(client.delete(f"/api/procurement/{order[0]}", headers=own)) == [(1, None)]
        assert client.delete(f"/api/procurement/{order[0]}", headers=own).status_code == 404
        assert client.patch("/api/procurement", headers=own).status_code == 405


def test_web_thumbnail_and_reload(root, db, tmp_path):
    path = song(root / "a.wav")
    image = BytesIO()
    Image.new("RGB", (640, 640)).save(image, "PNG")
    wav = WAVE(path)
    wav.tags.setall("APIC", [APIC(type=3, mime="image/png", data=image.getvalue())])
    wav.save()
    run(db, scanner.scan, root)
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://127.0.0.1"
    ) as client:
        (row,) = client.get("/api/library").json()["tracks"]
        url = "/api/covers/" + row["sha256"]
        result = client.get(url)
        assert result.headers["content-type"] == "image/jpeg"
        assert Image.open(BytesIO(result.content)).size == (448, 448)
        run(db, catalog.mark_original, row["id"], "yes")
        assert client.get("/api/library").json()["tracks"][0]["original"] == "yes"
        moved = path.rename(tmp_path / "outside.wav")
        path.symlink_to(moved)
        assert client.get(url).status_code == 404


def test_container_access(root, db, tmp_path):
    song(root / "test.wav")
    run(db, scanner.scan, root)
    app = web.create_app(tmp_path / "index.db", root, "music.example.ts.net")
    with TestClient(app, base_url="https://music.example.ts.net:8765") as client:
        assert client.get("/health").status_code == 204
        assert client.get("/api/library").status_code == 200
        assert client.get("/", headers={"host": "other.example.ts.net"}).status_code == 400
        assert client.get("/health", headers={"host": "127.0.0.1:8765"}).status_code == 204


def test_health_does_not_create_database(tmp_path):
    path = tmp_path / "missing.db"
    with TestClient(web.create_app(path, tmp_path), base_url="http://localhost") as client:
        assert client.get("/health").status_code == 503
    assert not path.exists()


def entry(db, external_id, title="Überall", artist="Fünf", duration=0):
    from music_index.playlists import import_playlist

    item = {
        "external_id": external_id,
        "url": f"https://example.org/{external_id}",
        "title": title,
        "artist": artist,
        "duration_seconds": duration,
    }
    run(
        db,
        import_playlist,
        {
            "platform": "Test",
            "external_id": external_id,
            "name": external_id,
            "url": "https://example.org",
            "count": 1,
            "entries": [item],
        },
    )


def test_purchase_completes_existing_entry(db, root):
    entry(db, "a")
    sql(db, "UPDATE tracks SET notes='wanted'")
    song(root / "Fünf - Überall.wav")
    result = run(db, scanner.scan, root)
    assert result["attached"] == 1 and result["new_tracks"] == 0
    (track,) = run(db, catalog.library)
    assert track["present"] and track["notes"] == "wanted" and track["playlists"]
    # A replacement under a new name, e.g. a lossless purchase for a rip, keeps the entry.
    (root / "Fünf - Überall.wav").unlink()
    song(root / "Überall.wav", extra="purchase", sample=1)
    assert run(db, scanner.scan, root)["attached"] == 1
    (replaced,) = run(db, catalog.library)
    assert replaced["id"] == track["id"] and replaced["path"] == "Überall.wav"
    assert replaced["original"] == "unknown" and replaced["playlists"]


def test_unclear_files_are_only_candidates(db, root):
    entry(db, "a")
    entry(db, "b", duration=30)
    entry(db, "c", title="Überall (Remix)")
    song(root / "a.wav")
    assert run(db, scanner.scan, root)["new_tracks"] == 0
    sql(
        db,
        "DELETE FROM tracks WHERE id NOT IN (SELECT track_id FROM files)"
        " AND id NOT IN (SELECT track_id FROM external_tracks)",
    )
    entry(db, "d", title="Uberall")  # different spelling never attaches
    song(root / "b.wav", extra="other")  # the entry already has a local file
    assert run(db, scanner.scan, root)["new_tracks"] == 1
    assert len(run(db, catalog.library)) == 5


def test_merge_and_separate(db, root):
    entry(db, "a", title="Überall (Official Video)")
    entry(db, "b", title="Fünf - Überall (feat. Gast)", duration=1)
    entry(db, "c", title="Überall", artist="Andere", duration=40)
    sql(db, "UPDATE tracks SET notes='note ' || id")
    similar = [d["items"] for d in run(db, catalog.duplicates) if d["match"] == "similar"]
    assert similar == [[1, 2]]
    run(db, catalog.separate, 2, 3)
    run(db, catalog.separate, 2, 1)
    assert not run(db, catalog.similar)
    with pytest.raises(ValueError):
        run(db, catalog.merge, 1, 2)
    run(db, catalog.separate, 1, 2, undo=True)
    sql(db, "INSERT INTO procurement(track_id, position) VALUES (1, 5), (2, 2), (3, 3)")
    run(db, catalog.merge, 1, 2)
    listed = sql(db, "SELECT track_id, position FROM procurement ORDER BY position")
    assert [tuple(r) for r in listed] == [(1, 2), (3, 3)]
    (track,) = [t for t in run(db, catalog.library) if t["id"] == 1]
    assert track["notes"] == "note 1\nnote 2" and len(track["playlists"]) == 2
    assert run(db, catalog.separated) == {(1, 3)}
    with pytest.raises(ValueError):
        run(db, catalog.merge, 1, 1)
    with pytest.raises(ValueError):
        run(db, catalog.merge, 1, 9)
    assert not sql(db, "PRAGMA foreign_key_check")


def test_merge_cli(root, tmp_path, monkeypatch):
    monkeypatch.setenv("MUSIC_PATH", str(root))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "cli.db"))
    song(root / "a.wav")
    song(root / "b.wav", "Other")
    runner = CliRunner()
    assert runner.invoke(app, ["scan"]).exit_code == 0
    assert runner.invoke(app, ["separate", "1", "2"]).exit_code == 0
    assert runner.invoke(app, ["merge", "1", "2"]).exit_code == 1
    assert runner.invoke(app, ["separate", "1", "2", "--undo"]).exit_code == 0
    assert runner.invoke(app, ["merge", "1", "2"]).exit_code == 0
    db = open_catalog(tmp_path / "cli.db")
    assert len(run(db, catalog.library)) == 1
    assert sql(db, "SELECT count(*) FROM files WHERE track_id=1") == [(2,)]
