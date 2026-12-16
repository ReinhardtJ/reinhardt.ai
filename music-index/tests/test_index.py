import json
import shutil
import sqlite3
import subprocess
import wave
from contextlib import closing
from io import BytesIO

import pytest
from mutagen.id3 import APIC, TALB, TIT2, TPE1, TXXX, UFID
from mutagen.wave import WAVE
from PIL import Image
from starlette.testclient import TestClient
from typer.testing import CliRunner

from music_index import catalog, scanner, web
from music_index.cli import app
from music_index.database import connect


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "index.db", create=True)
    yield conn
    conn.close()


def song(path, title="Überall", artist="Fünf", extra="1"):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(1600))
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


def test_read_only_and_incremental(db, root):
    path = song(root / "track.WAV")
    before = path.read_bytes(), path.stat().st_mtime_ns
    (root / ".stversions").mkdir()
    song(root / ".stversions" / "old.wav")
    (root / "alias.wav").symlink_to(path)
    (root / "readme.txt").write_text("ignored")
    assert scanner.scan(db, root)["paths"] == 1
    (t,) = catalog.matches(db, "u\u0308berall")
    assert t["path"] == "track.WAV"
    assert t["original"] == "unknown" and t["present"]
    assert t["recording_mbid"] == "abc" and t["has_cover"]
    assert t["lossless"] and t["bit_depth"] == 16
    assert catalog.details(db, t)["tags"]["TXXX:test"] == ["1", "2"]
    assert not list(catalog.matches(db, review=True))
    changes = db.total_changes
    assert scanner.scan(db, root)["hashed"] == 0
    assert db.total_changes == changes
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)


def test_move_copy_and_restore(db, root):
    path = song(root / "a.wav")
    scanner.scan(db, root)
    (track,) = catalog.library(db)
    catalog.mark_original(db, track["id"], "yes", "Bandcamp", "2026-01-05")
    moved = path.rename(root / "b.wav")
    scanner.scan(db, root)
    shutil.copyfile(moved, path)
    scanner.scan(db, root)
    (copy,) = catalog.duplicates(db)
    assert copy["match"] == "sha256" and copy["items"] == ["a.wav", "b.wav"]
    assert len(list(catalog.library(db))) == 1
    path.unlink()
    moved.rename(root.parent / "outside.wav")
    with pytest.raises(ValueError):
        scanner.scan(db, root)
    assert catalog.stats(db)["paths"] == 2
    scanner.scan(db, root, allow_empty=True)
    assert len(list(catalog.matches(db, missing=True))) == 1
    (root.parent / "outside.wav").rename(path)
    scanner.scan(db, root, full=True)
    (restored,) = catalog.library(db)
    assert restored["id"] == track["id"]
    assert restored["original"] == "yes" and restored["source"] == "Bandcamp"
    assert restored["purchased_on"] == "2026-01-05" and restored["present"]


def test_new_version_does_not_inherit_provenance(db, root):
    path = song(root / "a.wav")
    initial = path.read_bytes()
    scanner.scan(db, root)
    db.execute("UPDATE tracks SET notes='keep'")
    db.commit()
    catalog.mark_original(db, 1, "no")
    song(path, "New tag")
    scanner.scan(db, root)
    (new,) = catalog.library(db)
    assert new["id"] == 1 and new["title"] == "New tag"
    assert new["original"] == "unknown" and new["notes"] == "keep"
    path.write_bytes(initial)
    scanner.scan(db, root)
    (restored,) = catalog.matches(db, non_original=True)
    assert restored["title"] == "Überall"


def test_identical_names_or_ids_are_only_candidates(db, root):
    song(root / "a.wav")
    song(root / "b.wav", extra="different data")
    scanner.scan(db, root)
    assert {g["match"] for g in catalog.duplicates(db)} == {"recording_mbid", "artist_title"}
    assert catalog.stats(db)["tracks"] == 2


def test_swap_paths(db, root):
    a = song(root / "a.wav", "A")
    b = song(root / "b.wav", "B")
    scanner.scan(db, root)
    tmp = a.rename(root / "tmp")
    b.rename(a)
    tmp.rename(b)
    scanner.scan(db, root)
    assert [(t["id"], t["path"]) for t in catalog.library(db)] == [(1, "b.wav"), (2, "a.wav")]


def test_error_and_placeholder(db, root):
    (root / "bad.mp3").write_bytes(b"not audio")
    song(root / "good.wav", artist="Unknown")
    assert scanner.scan(db, root)["errors"] == 1
    assert catalog.stats(db)["placeholders"] == 1
    assert len(list(catalog.matches(db, review=True))) == 2
    (broken,) = catalog.matches(db, errors=True)
    assert broken["title"] is None and broken["display_title"] == "bad"
    assert broken["present"]


def test_offline_entry_and_rollback(db, root, monkeypatch):
    song(root / "local.wav")
    scanner.scan(db, root)
    db.execute("INSERT INTO tracks(title) VALUES ('Remote only')")
    db.commit()
    (remote,) = catalog.matches(db, missing=True)
    assert remote["title"] == "Remote only"
    assert catalog.details(db, remote)["tags"] == {}
    with pytest.raises(ValueError):
        catalog.mark_original(db, remote["id"], "yes")
    (root / "local.wav").unlink()
    song(root / "new.wav", title="B")

    def abort(path):
        raise PermissionError("offline")

    monkeypatch.setattr(scanner, "read_metadata", abort)
    with pytest.raises(PermissionError):
        scanner.scan(db, root)
    assert [t["path"] for t in catalog.matches(db, "Überall")] == ["local.wav"]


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
    assert scanner.scan(db, root)["errors"] == 0
    (t,) = catalog.library(db)
    assert t["format"] == ext.upper() and t["is_video"] == video
    assert t["lossless"] == (ext == "flac")
    assert t["title"] == "Song" and t["artist"] == "Test" and t["album"] == "Demo"
    assert t["date"] == "2020" and t["track_number"].split("/")[0] == "1"
    assert t["sample_rate_hz"] and t["duration_seconds"] > 0


def test_web_is_read_only(root, db, tmp_path):
    path = song(root / "track.wav")
    scanner.scan(db, root)
    database = tmp_path / "index.db"
    before = (database.read_bytes(), path.read_bytes())
    with (
        closing(web.reader(database)) as conn,
        pytest.raises(sqlite3.OperationalError, match="readonly"),
    ):
        conn.execute("UPDATE tracks SET notes='no write'")
    with TestClient(web.create_app(database, root), base_url="http://localhost") as client:
        for route in ["/", "/style.css", "/app.js", "/icon.svg"]:
            assert client.get(route).status_code == 200
        assert client.get("/api/library", headers={"Host": "invalid.local"}).status_code == 400
        for method in ["POST", "DELETE", "PATCH", "PUT"]:
            assert client.request(method, "/api/tracks/1").status_code == 405
        (row,) = client.get("/api/library").json()["tracks"]
        assert row["present"] and row["review"] is False
        assert client.get("/api/tracks/1").json()["tags"]["TIT2"] == ["Überall"]
        assert client.get("/api/tracks/999").status_code == 404
        assert client.get("/api/covers/" + row["sha256"]).status_code == 404
        assert client.get("/track.wav").status_code == 404
    assert before == (database.read_bytes(), path.read_bytes())


def test_web_thumbnail_and_reload(root, db, tmp_path):
    path = song(root / "a.wav")
    image = BytesIO()
    Image.new("RGB", (640, 640)).save(image, "PNG")
    wav = WAVE(path)
    wav.tags.setall("APIC", [APIC(type=3, mime="image/png", data=image.getvalue())])
    wav.save()
    scanner.scan(db, root)
    with TestClient(
        web.create_app(tmp_path / "index.db", root), base_url="http://127.0.0.1"
    ) as client:
        (row,) = client.get("/api/library").json()["tracks"]
        url = "/api/covers/" + row["sha256"]
        result = client.get(url)
        assert result.headers["content-type"] == "image/jpeg"
        assert Image.open(BytesIO(result.content)).size == (448, 448)
        catalog.mark_original(db, row["id"], "yes")
        assert client.get("/api/library").json()["tracks"][0]["original"] == "yes"
        moved = path.rename(tmp_path / "outside.wav")
        path.symlink_to(moved)
        assert client.get(url).status_code == 404


def test_container_access(root, db, tmp_path):
    song(root / "test.wav")
    scanner.scan(db, root)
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
