"""Album import tests, entirely offline and independent of the host music folder."""

import html
import json
import shutil
import sqlite3
import subprocess
import wave
from contextlib import closing
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest
from mutagen.id3 import TALB, TIT2, TPE1, TRCK
from mutagen.wave import WAVE
from PIL import Image
from typer.testing import CliRunner

from music_index import catalog, scanner
from music_index.cli import app
from music_index.database import connect
from music_index.importing import bandcamp, lookup, publish
from music_index.importing.media import audio_digest

PAGE = "https://artist.bandcamp.com/album/spring"
RECEIPT = "https://bandcamp.com/download?from=receipt&payment_id=test&sig=private-test-value"


def wav(tmp, number, title):
    p = tmp / f"{number}.wav"
    with wave.open(str(p), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        file.writeframes(bytes(16000))
    audio = WAVE(p)
    audio.add_tags()
    for tag in [TPE1(text="Artist"), TALB(text="Spring"), TIT2(text=title), TRCK(text=str(number))]:
        audio.tags.add(tag)
    audio.save()
    return p.read_bytes()


def make_zip(tmp, extra=None):
    archive = tmp / "Album.zip"
    img = BytesIO()
    Image.new("RGB", (24, 24), "blue").save(img, format="PNG")
    with ZipFile(archive, "w") as z:
        z.writestr("a/first.wav", wav(tmp, 1, "First"))
        z.writestr("a/second.wav", wav(tmp, 2, "Second"))
        z.writestr("a/cover.png", img.getvalue())
        z.writestr("a/Booklet.pdf", b"digital booklet")
        if extra:
            extra(z)
    return archive


@pytest.fixture
def env(tmp_path, monkeypatch):
    folder = tmp_path / "music"
    folder.mkdir()
    database = tmp_path / "catalog.db"
    connect(database, create=True).close()
    monkeypatch.setenv("DATABASE_PATH", str(database))
    monkeypatch.setenv("MUSIC_PATH", str(folder))
    for k in ("MUSIC_IMPORT_TMP", "MUSIC_FFMPEG", "TIDAL_CLIENT_ID", "TIDAL_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    return folder, database, make_zip(tmp_path)


def run(archive, *args, secret=None):
    path = [str(archive)] if archive else []
    return CliRunner().invoke(app, ["import", "--from", "bandcamp", *path, *args], input=secret)


def result(output):
    assert output.exit_code == 0, (output.output, output.exception)
    return json.loads(output.stdout)


def seed(db):
    tid = db.execute(
        "INSERT INTO tracks(title,artist,notes) VALUES ('First','Artist','keep')"
    ).lastrowid
    db.execute(
        """INSERT INTO external_tracks(track_id,title,artist,platform,external_id,duration_seconds)
                    VALUES(?,'First','Artist','Example',?,1)""",
        (tid, str(tid)),
    )
    return tid


def test_preview_apply_repeat_scan(env):
    music, path, z = env
    before = z.read_bytes()
    with closing(connect(path)) as db, db:
        tid = seed(db)
    old = path.read_bytes()
    preview = result(run(z))
    assert preview["counts"] == {"create": 1, "attach": 1}
    assert not preview["applied"] and not list(music.iterdir()) and path.read_bytes() == old
    saved = result(run(z, "--apply", "--purchased-on", "2025-01-03"))
    assert saved["applied"] and saved["tracks"][0] == tid
    assert (music / "Artist/Spring/cover.png").is_file()
    assert len(list(music.rglob("*.wav"))) == 2 and not list(music.rglob("*.pdf"))
    assert z.read_bytes() == before
    with closing(connect(Path(saved["backup"]))) as old_db:
        assert catalog.stats(old_db)["local"] == 0
    with closing(connect(path)) as db:
        records = list(catalog.library(db))
        assert len(records) == 2
        assert records[0]["id"] == tid and records[0]["notes"] == "keep"
        assert all(
            t["present"] and t["original"] == "yes" and t["purchased_on"] == "2025-01-03"
            for t in records
        )
        assert db.execute("SELECT COUNT(*) FROM albums").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM release_tracks WHERE verified").fetchone()[0] == 2
        assert scanner.scan(db, music)["hashed"] == 0
    old = path.read_bytes()
    assert result(run(z, "--apply"))["counts"] == {"skip": 2}
    assert path.read_bytes() == old


def test_no_purchase_inference(env):
    _, path, z = env
    result(run(z, "--apply"))
    with closing(connect(path)) as db:
        assert all(
            t["original"] == "unknown" and not t["purchased_on"] for t in catalog.library(db)
        )


def test_ambiguous_match_blocks_entire_album(env):
    music, path, z = env
    with closing(connect(path)) as db, db:
        seed(db)
        seed(db)
    out = run(z, "--apply")
    assert out.exit_code == 1 and "Ambiguous" in out.output
    assert not list(music.iterdir())


def test_rolls_back_after_library_write(env, monkeypatch):
    music, path, z = env
    old = path.read_bytes()
    real = publish.record

    def fail(db, album, entries, root=None):
        data = real(db, album, entries, root)
        if root:
            assert len(list(root.rglob("*.wav"))) == 2
            raise sqlite3.IntegrityError("injected failure")
        return data

    monkeypatch.setattr(publish, "record", fail)
    out = run(z, "--apply")
    assert out.exit_code == 1 and "injected failure" in out.output
    assert not list(music.iterdir()) and path.read_bytes() == old


@pytest.mark.parametrize(
    "name", ["../escape.wav", "..\\bad.wav", "/bad.wav", "C:/bad.wav", "a/FIRST.wav"]
)
def test_unsafe_zip_member(env, tmp_path, name):
    music, _path, _ = env
    z = make_zip(tmp_path, lambda f: f.writestr(name, b"bad"))
    out = run(z, "--apply")
    assert out.exit_code == 1 and "ZIP entry" in out.output
    assert not list(music.iterdir()) and not (tmp_path / "escape.wav").exists()


def test_link_in_zip(env, tmp_path):
    info = ZipInfo("audio.wav")
    info.external_attr = 0o120777 << 16
    z = make_zip(tmp_path, lambda f: f.writestr(info, "other"))
    assert run(z, "--apply").exit_code == 1


def test_symlink_and_existing_target(env, tmp_path):
    music, _, z = env
    (music / "Artist").symlink_to(tmp_path, target_is_directory=True)
    assert run(z, "--apply").exit_code == 1
    assert not (tmp_path / "Spring").exists()
    (music / "Artist").unlink()
    f = music / "Artist/Spring/02 - Second.wav"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"untouched")
    assert run(z, "--apply").exit_code == 1
    assert f.read_bytes() == b"untouched" and len(list(music.rglob("*.*"))) == 1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed for synthetic audio")
def test_receipt_download_private(env, monkeypatch, tmp_path):
    _, path, z = env
    with ZipFile(z, "w") as archive:
        for i in (1, 2):
            song = tmp_path / f"{i}.flac"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"sine=frequency={330 * i}:duration=0.25",
                    "-metadata",
                    f"title=Track {i}",
                    "-metadata",
                    "album=Spring",
                    "-metadata",
                    "artist=Artist",
                    "-metadata",
                    f"track={i}",
                    str(song),
                ],
                check=True,
            )
            archive.write(song, song.name)
    data = {
        "has_downloads": True,
        "digital_items": [
            {
                "item_type": "a",
                "title": "Spring",
                "track_count": 2,
                "page_url": PAGE,
                "sold_date": "03 Jan 2025 20:05:00 GMT",
                "downloads": {"flac": {"url": "https://dl.bandcamp.com/sample?sig=sample-secret"}},
            }
        ],
    }

    class Opener:
        def open(self, req, timeout):
            if req.full_url == RECEIPT:
                return BytesIO(f'<div data-blob="{html.escape(json.dumps(data))}"></div>'.encode())
            assert req.full_url == "https://dl.bandcamp.com/sample?sig=sample-secret"
            return BytesIO(z.read_bytes())

    monkeypatch.setattr(bandcamp, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(lookup, "enrich", lambda a: (None, None))
    out = run(None, "--apply", secret=RECEIPT + "\n")
    summary = result(out)
    assert Path(summary["archive"]).read_bytes() == z.read_bytes()
    assert Path(summary["archive"]).stat().st_mode & 0o077 == 0
    with closing(connect(path)) as db:
        assert all(
            t["source"] == PAGE and t["purchased_on"] == "2025-01-03" for t in catalog.library(db)
        )
    for secret in ("private-test-value", "sample-secret"):
        assert secret not in out.output and secret.encode() not in path.read_bytes()


def test_invalid_receipt_not_printed(env, monkeypatch):
    def fail(*args):
        raise OSError(RECEIPT)

    monkeypatch.setattr(bandcamp, "build_opener", fail)
    out = run(None, secret=RECEIPT)
    assert out.exit_code == 1 and "private-test-value" not in out.output
    for url in (
        "http://bandcamp.com/item",
        "https://bad.bandcamp.com.invalid/",
        "https://bandcamp.com@localhost/",
    ):
        with pytest.raises(ValueError):
            bandcamp._safe(url)


def test_later_purchase_confirmation_keeps_exact_files(env):
    music, path, z = env
    result(run(z, "--apply"))
    old = {p: p.stat() for p in music.rglob("*.wav")}
    second = result(run(z, "--purchased-on", "2026-03-16", "--apply"))
    assert second["counts"] == {"update": 2}
    assert {p: p.stat() for p in music.rglob("*.wav")} == old
    with closing(connect(path)) as db:
        assert all(
            t["original"] == "yes" and t["purchased_on"] == "2026-03-16"
            for t in catalog.library(db)
        )
        assert db.execute("SELECT COUNT(*) FROM releases").fetchone()[0] == 1
    assert result(run(z, "--purchased-on", "2026-03-16", "--apply"))["counts"] == {"skip": 2}
    assert run(z, "--purchased-on", "2026-03-17", "--apply").exit_code == 1


def test_bad_public_link_or_date_is_not_logged_or_applied(env):
    music, _, z = env
    for args in [(str(z), "--album-url", RECEIPT), (RECEIPT,), (str(z), "--purchased-on", "bad")]:
        out = CliRunner().invoke(app, ["import", "--from", "bandcamp", "--apply", *args])
        assert out.exit_code and "private-test-value" not in out.output
    assert not list(music.iterdir())


def test_preexisting_scan_only_adds_album_and_purchase(env):
    music, path, z = env
    with ZipFile(z) as archive:
        for i, k in enumerate(("a/first.wav", "a/second.wav")):
            (music / f"old{i}.wav").write_bytes(archive.read(k))
    with closing(connect(path)) as db:
        scanner.scan(db, music)
    assert result(run(z, "--purchased-on", "2025-01-03", "--apply"))["counts"] == {"update": 2}
    assert len(list(music.rglob("*.wav"))) == 2
    with closing(connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM release_tracks").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 2


def test_bad_archive_and_duplicate_numbers(env, tmp_path):
    music, _, z = env
    z.write_bytes(b"bad")
    assert run(z, "--apply").exit_code == 1
    z = make_zip(tmp_path, lambda f: f.writestr("a/duplicate.wav", wav(tmp_path, 1, "Another")))
    assert run(z, "--apply").exit_code == 1
    assert not list(music.iterdir())


def test_bandcamp_public_page_checks_all_tracks(env, tmp_path, monkeypatch):
    _, _, z = env
    album = bandcamp.load(z, tmp_path, url=PAGE)
    data = {
        "artist": "Artist",
        "current": {"title": "Spring", "release_date": "20 Mar 2025 00:00:00 GMT"},
        "trackinfo": [{"title": "First", "duration": 1}, {"title": "Second", "duration": 1}],
    }

    class Page:
        def open(self, req, timeout):
            content = f'<div data-tralbum="{html.escape(json.dumps(data))}"></div><a class="tag">electronic</a>'
            return BytesIO(content.encode())

    monkeypatch.setattr(lookup, "build_opener", lambda *a: Page())
    monkeypatch.setattr(lookup, "_release", lambda a: None)
    assert lookup.enrich(album) == ("Electronic", "2025-03-20")
    assert album.release is None and album.warnings
    data["trackinfo"][1]["duration"] = 22
    with pytest.raises(ValueError, match="differs"):
        lookup.enrich(album)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed for synthetic audio")
@pytest.mark.parametrize("ext", ["flac", "mp3"])
def test_audio_archive_and_reimport(env, tmp_path, ext):
    music, path, z = env
    src = tmp_path / ("source." + ext)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=0.25",
            "-metadata",
            "title=Track",
            "-metadata",
            "album=Spring",
            "-metadata",
            "artist=Artist",
            "-metadata",
            "date=2025",
            "-metadata",
            "track=1",
            str(src),
        ],
        check=True,
    )
    with ZipFile(z, "w") as archive:
        archive.write(src, arcname=src.name)
    before = z.read_bytes()
    result(run(z, "--apply", "--genre", "Electronic"))
    (imported,) = music.rglob("*." + ext)
    if ext == "flac":
        assert audio_digest(imported) == audio_digest(src)
        with closing(connect(path)) as db:
            (rec,) = catalog.library(db)
            assert rec["genre"] == "Electronic" and not rec["missing_tags"]
        # A repeat without the extra tags should detect the original frame stream.
    else:
        assert imported.read_bytes() == src.read_bytes()
    assert result(run(z, "--apply"))["counts"] == {"skip": 1}
    assert z.read_bytes() == before


def run_files(*args):
    return CliRunner().invoke(app, ["import", "--from", "files", *map(str, args)])


def test_file_selection_preview_purchase_and_repeat(env, tmp_path):
    music, path, _ = env
    one, two = tmp_path / "1.wav", tmp_path / "2.wav"
    before = [p.read_bytes() for p in (one, two)]
    with closing(connect(path)) as db, db:
        tid = seed(db)
    preview = result(run_files(two, one))
    assert preview["counts"] == {"attach": 1, "create": 1}
    assert not list(music.iterdir())
    first = result(run_files(two, "--apply"))
    assert first["counts"] == {"create": 1}
    with closing(connect(path)) as db:
        assert db.execute("SELECT total_tracks FROM releases").fetchone()[0] is None
        assert db.execute("SELECT original FROM files").fetchone()[0] == "unknown"
    args = (two, one, "--purchased-on", "2025-02-01", "--apply")
    imported = result(run_files(*args))
    assert imported["counts"] == {"attach": 1, "update": 1}
    assert imported["release_id"] == first["release_id"]
    assert imported["tracks"][0] == tid
    assert result(run_files(*args))["counts"] == {"skip": 2}
    assert [p.read_bytes() for p in (one, two)] == before
    with closing(connect(path)) as db:
        assert (
            db.execute(
                "SELECT count(*) FROM files WHERE original='yes' AND purchased_on='2025-02-01'"
            ).fetchone()[0]
            == 2
        )
        assert db.execute("SELECT count(*) FROM release_tracks").fetchone()[0] == 2


def test_file_batches_are_atomic(env, tmp_path, monkeypatch):
    music, path, _ = env
    one, two = tmp_path / "1.wav", tmp_path / "2.wav"
    audio = WAVE(two)
    del audio.tags["TALB"]
    del audio.tags["TRCK"]
    audio.save()
    assert run_files(one, one, "--apply").exit_code == 1
    assert run_files(one, tmp_path / "bad.mp3", "--apply").exit_code == 1
    assert not list(music.iterdir())
    real = publish.record

    def fail(db, album, entries, root=None):
        value = real(db, album, entries, root)
        if root and not album.title:
            raise ValueError("late failure")
        return value

    with monkeypatch.context() as m:
        m.setattr(publish, "record", fail)
        assert "late failure" in run_files(one, two, "--apply").output
    assert not list(music.iterdir())
    with closing(connect(path)) as db:
        assert db.execute("SELECT count(*) FROM files").fetchone()[0] == 0
    out = result(run_files(one, two, "--apply"))
    assert out["counts"] == {"create": 2}
    assert out["albums"][1]["release_id"] is None
    assert (music / "Artist/Singles/Second.wav").is_file()
    assert result(run_files(one, two, "--apply"))["counts"] == {"skip": 2}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed for synthetic audio")
def test_store_file_privacy_and_audio(env, tmp_path):
    from mutagen.mp4 import MP4

    music, path, _ = env
    src = tmp_path / "source.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=0.25",
            "-metadata",
            "title=Track",
            "-metadata",
            "album=Spring",
            "-metadata",
            "artist=Artist",
            "-metadata",
            "track=3/8",
            str(src),
        ],
        check=True,
    )
    audio = MP4(src)
    audio["apID"] = ["private-owner"]
    audio["ownr"] = ["private-owner"]
    audio["purd"] = ["2025-04-04"]
    audio["plID"] = [12345]
    audio.save()
    before = src.read_bytes()
    cover = tmp_path / "cover.png"
    Image.new("RGB", (32, 32), "red").save(cover)
    artwork = cover.read_bytes()
    out = result(run_files(src, "--cover", cover, "--apply"))
    assert out["source"] == "iTunes Store"
    assert out["purchased_on"] is None
    (dest,) = music.rglob("*.m4a")
    assert audio_digest(src) == audio_digest(dest)
    assert not {"apID", "ownr", "purd"}.intersection(MP4(dest).keys())
    assert b"private-owner" not in path.read_bytes()
    assert MP4(dest)["covr"][0] == artwork
    assert MP4(dest)["plID"] == [12345]
    assert result(run_files(src, "--apply"))["counts"] == {"skip": 1}
    assert src.read_bytes() == before and cover.read_bytes() == artwork
