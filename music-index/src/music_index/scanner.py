"""Inventory one directory tree without modifying it or following symlinks."""

import hashlib
import json
import os
import sqlite3
from collections import Counter
from pathlib import Path

import mutagen

from . import catalog
from .metadata import CHECKED, EXTENSIONS, FIELDS, read_metadata
from .text import folded


def fail(error):
    raise error


def media_paths(root: Path):
    for directory, folders, names in os.walk(root, onerror=fail):
        folders[:] = sorted(f for f in folders if f not in {".stfolder", ".stversions"})
        for name in sorted(names):
            path = Path(directory) / name
            if path.suffix.lower() in EXTENSIONS and not path.is_symlink():
                yield path


def signature(path: Path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def save_metadata(db, path, digest, size, track_id):
    fields = dict.fromkeys(
        (
            *FIELDS,
            "codec",
            "duration_seconds",
            "bitrate_bps",
            "sample_rate_hz",
            "channels",
            "bit_depth",
            "lossless",
            "is_video",
            "has_cover",
            "error",
        )
    )
    try:
        metadata, tags = read_metadata(path)
        fields.update(metadata)
    except (mutagen.MutagenError, ValueError, EOFError) as exc:
        fields["error"] = f"{type(exc).__name__}: {exc}"
        tags = {}
    fields["missing_tags"] = json.dumps([k for k in CHECKED if not fields.get(k)])
    if track_id is None:
        track_id = db.execute("INSERT INTO tracks DEFAULT VALUES").lastrowid
    # Column names come only from the fixed metadata mapping, never from tag names.
    columns = ", ".join(fields)
    params = ", ".join("?" for _ in fields)
    updates = ", ".join(f"{key}=excluded.{key}" for key in fields)
    db.execute(
        f"""INSERT INTO files(sha256, track_id, size_bytes, {columns}) VALUES (?,?,?,{params})
            ON CONFLICT(sha256) DO UPDATE SET {updates}""",
        (digest, track_id, size, *fields.values()),
    )
    db.execute("DELETE FROM tags WHERE sha256=?", (digest,))
    db.executemany(
        "INSERT INTO tags VALUES (?,?,?)",
        ((digest, key, json.dumps(val, ensure_ascii=False)) for key, val in tags.items()),
    )
    return track_id


def existing_entry(db, track_id):
    """The one entry without a local file that a new file plainly belongs to, if any."""
    new = db.execute(
        "SELECT title, artist, duration_seconds FROM files WHERE track_id=? AND error IS NULL",
        (track_id,),
    ).fetchone()
    if not new or not new["title"] or not new["artist"] or new["duration_seconds"] is None:
        return None
    # Same rule as the playlist import: exact artist and title, at most 2 seconds apart.
    candidates = db.execute(
        """SELECT DISTINCT c.id FROM (
               SELECT id, title, artist, duration_seconds FROM library
               UNION ALL SELECT track_id, title, artist, duration_seconds FROM external_tracks
           ) c
           WHERE c.id != :id AND fold(c.title)=:title AND fold(c.artist)=:artist
           AND abs(c.duration_seconds-:duration) <= 2
           AND NOT EXISTS (SELECT 1 FROM files f JOIN paths p USING(sha256)
                           WHERE f.track_id=c.id AND p.present)
           AND NOT EXISTS (SELECT 1 FROM separate_tracks
                           WHERE a=min(c.id, :id) AND b=max(c.id, :id))""",
        {
            "id": track_id,
            "title": folded(new["title"]),
            "artist": folded(new["artist"]),
            "duration": new["duration_seconds"],
        },
    ).fetchall()
    return candidates[0][0] if len(candidates) == 1 else None


def scan(db: sqlite3.Connection, root: Path, *, full=False, allow_empty=False):
    if not root.is_dir():
        raise ValueError(f"Missing music folder: {root}")
    db.create_function("fold", 1, lambda s: folded(s or ""), deterministic=True)
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = {
            r["path"]: r
            for r in db.execute("SELECT * FROM paths JOIN files USING (sha256) WHERE present=1")
        }
        old_counts = Counter(r["sha256"] for r in old.values())
        files = {}
        hashed = 0
        for path in media_paths(root):
            relative = path.relative_to(root).as_posix()
            previous = old.get(relative)
            stamp = signature(path)
            if (
                not full
                and previous
                and stamp == (previous["size_bytes"], previous["mtime_ns"], previous["ctime_ns"])
            ):
                digest = previous["sha256"]
            else:
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                hashed += 1
            files[relative] = (digest, stamp)

        if not files and not allow_empty:
            raise ValueError("No media found. Check the mount or explicitly use --allow-empty.")

        # Resolve all hashes first so a rename, swap or copy wins over path matching.
        current = {digest for digest, _ in files.values()}
        known = dict(db.execute("SELECT sha256, track_id FROM files"))
        changed = [p for p in old if p not in files or files[p][0] != old[p]["sha256"]]
        db.executemany(
            "UPDATE paths SET present=0 WHERE path=? AND present=1", ((p,) for p in changed)
        )
        new = len(current - known.keys())
        scanned, created = set(), []
        for relative, (digest, stamp) in files.items():
            path = root / relative
            if digest not in known or (full and digest not in scanned):
                previous = old.get(relative)
                track_id = known.get(digest)
                if track_id is None and previous:
                    prior = previous["sha256"]
                    if prior not in current and old_counts[prior] == 1:
                        # A replacement at a unique path keeps its track but not its provenance.
                        track_id = previous["track_id"]
                known[digest] = save_metadata(db, path, digest, stamp[0], track_id)
                if track_id is None:
                    created.append(known[digest])
                scanned.add(digest)
            if stamp != signature(path):
                raise ValueError(f"File changed while scanning: {relative}. Please retry.")
            db.execute(
                """INSERT INTO paths VALUES (?,?,?,?,1)
                   ON CONFLICT(path,sha256) DO UPDATE SET
                   mtime_ns=excluded.mtime_ns, ctime_ns=excluded.ctime_ns, present=1
                   WHERE present=0 OR mtime_ns!=excluded.mtime_ns OR ctime_ns!=excluded.ctime_ns""",
                (relative, digest, stamp[1], stamp[2]),
            )
        # A new file for a known song (e.g. a purchase) completes that entry.
        attached = 0
        for track_id in created:
            if entry := existing_entry(db, track_id):
                catalog.merge(db, entry, track_id)
                attached += 1
        # Refresh the display fields from the active version, preserving notes.
        catalog.refresh_titles(db)
        errors = db.execute(
            "SELECT count(*) FROM paths JOIN files USING(sha256) WHERE present AND error IS NOT NULL"
        ).fetchone()[0]
        return {
            "paths": len(files),
            "hashed": hashed,
            "new_files": new,
            "attached": attached,
            "new_tracks": len(created) - attached,
            "removed_paths": len(old.keys() - files.keys()),
            "errors": errors,
        }
