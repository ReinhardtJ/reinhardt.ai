"""Plan against a snapshot, then publish new paths without replacing existing files."""

import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path

from ..metadata import CHECKED
from ..text import folded
from ..web import embedded_image
from . import sha256
from .index import record
from .plan import plan, safe_path


@contextmanager
def _files():
    """Unwind our own files on publication, transaction or commit failure."""
    created = []
    directories = []

    def place(source, root, relative, mode=0o644):
        dest = safe_path(root, relative)
        if dest.exists():
            raise ValueError(f"Destination already exists: {relative}")
        for folder in reversed(dest.parents):
            if folder.is_relative_to(root) and not folder.exists():
                folder.mkdir(mode=0o755 if mode == 0o644 else 0o700)
                directories.append(folder)
        safe_path(root, relative)
        if source.stat().st_dev != root.stat().st_dev:
            # Cache files and archived receipts may live on a different device.
            with tempfile.TemporaryDirectory(dir=root) as staging:
                copy = Path(staging) / "transfer.part"
                shutil.copyfile(source, copy)
                place(copy, root, relative, mode)
            return
        source.chmod(mode)
        inode = source.stat()
        os.link(source, dest)
        created.append((dest, inode))
        source.unlink()

    try:
        yield place
    except BaseException:
        for path, stat in reversed(created):
            if path.exists() and os.path.samestat(path.lstat(), stat):
                path.unlink()
        for folder in reversed(directories):
            try:
                folder.rmdir()
            except OSError:
                pass
        raise


def _backup(db, directory):
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix="before-import-", suffix=".db", delete=False
    ) as file:
        path = Path(file.name)
    with closing(sqlite3.connect(path)) as copy:
        db.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Invalid catalog backup")
    return path


def _artwork(album, place, directory):
    if not album.release:
        return
    relative = Path("covers") / (album.release["release-group"]["id"] + ".jpg")
    if safe_path(directory, relative).exists():
        return
    from io import BytesIO

    from PIL import Image

    first = album.tracks[0]
    if album.cover:
        image = album.cover
    elif first.tags["has_cover"]:
        image = BytesIO(embedded_image(first.path))
    else:
        return
    cached = first.path.parent / "album.jpg"
    with Image.open(image) as img:
        img.thumbnail((800, 800))
        img.convert("RGB").save(cached, quality=90)
    place(cached, directory, relative)


def _summary(album, entries):
    return {
        "applied": False,
        "artist": album.artist,
        "album": album.title,
        "source": album.provider,
        "purchased_on": album.purchased_on,
        "warnings": album.warnings,
        "musicbrainz": (album.release or {}).get("id"),
        "tidal": (album.streaming or {}).get("id"),
        "counts": dict(Counter(e.action for e in entries)),
        "files": [
            {
                "path": str(e.path),
                "action": e.action,
                "track_id": e.track_id,
                "missing_tags": [k for k in CHECKED if not e.track.tags[k]] if e.write_file else [],
            }
            for e in entries
        ],
    }


def _publish(db_path, root, album, entries, summary, place):
    if album.archive:
        name = Path("purchases") / (sha256(album.archive) + ".zip")
        archive = safe_path(db_path.parent, name)
        if archive.exists():
            if sha256(archive) != name.stem:
                raise ValueError("Conflicting purchase archive")
        else:
            place(album.archive, db_path.parent, name, 0o600)
        summary["archive"] = str(archive)
    _artwork(album, place, db_path.parent)
    if album.cover and any(e.write_file for e in entries):
        art = next(e.path.parent for e in entries if e.write_file) / ("cover" + album.cover.suffix)
        if not safe_path(root, art).exists():
            place(album.cover, root, art)
    for e in entries:
        if e.write_file:
            place(e.track.path, root, e.path)


def execute(db_path, root, album, *, apply):
    return execute_many(db_path, root, [album], apply=apply)


def execute_many(db_path, root, albums, *, apply):
    """Validate all inputs against one snapshot and publish in one transaction."""
    if not root.is_dir() or db_path.is_relative_to(root):
        raise ValueError("Set MUSIC_PATH to a directory and DATABASE_PATH outside it")
    mode = "rw" if apply else "ro"
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=" + mode, uri=True, timeout=15)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != 6:
            raise ValueError("Run music scan to initialize or update the catalog first")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA data_version").fetchone()[0]
        batches = []
        summaries = []
        with closing(sqlite3.connect(":memory:")) as preview:
            db.backup(preview)
            preview.row_factory = sqlite3.Row
            preview.execute("PRAGMA foreign_keys=ON")
            for album in albums:
                entries = plan(preview, root, album)
                if len({e.path for e in entries}) != len(entries):
                    raise ValueError("Multiple tracks map to one path")
                detail = _summary(album, entries)
                summaries.append(detail)
                if all(e.action == "skip" for e in entries):
                    continue
                expected = record(preview, album, entries)
                batches.append((album, entries, detail, expected))
        summary = (
            summaries[0]
            if len(summaries) == 1
            else {
                "applied": False,
                "albums": summaries,
                "counts": dict(sum((Counter(s["counts"]) for s in summaries), Counter())),
            }
        )
        if not apply or not batches:
            return summary
        if albums[0].tracks[0].path.stat().st_dev != root.stat().st_dev:
            raise ValueError("Set MUSIC_IMPORT_TMP to a private directory on the music filesystem")
        backup = _backup(db, db_path.parent)
        db.create_function("fold", 1, lambda s: folded(s or ""), deterministic=True)
        with _files() as place, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA data_version").fetchone()[0] != version:
                raise ValueError("Catalog changed during import. Retry.")
            for album, entries, detail, expected in batches:
                _publish(db_path, root, album, entries, detail, place)
                result = record(db, album, entries, root)
                if result != expected:
                    raise ValueError("Catalog identities changed during import")
                detail.update(applied=True, **result)
        return dict(summary, applied=True, backup=str(backup))
