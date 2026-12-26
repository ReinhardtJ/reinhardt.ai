"""Inventory one directory tree without modifying it or following symlinks."""

import hashlib
import json
import os
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import mutagen
from sqlalchemy import Connection, bindparam, delete, exists, func, or_, select, text, update
from sqlalchemy.dialects.sqlite import insert

from . import catalog
from .audio_hash import audio_hash
from .database import many
from .metadata import CHECKED, EXTENSIONS, FIELDS, read_metadata
from .models import File, FilePath, SeparateTrack, Tag, Track


class Unsettled(ValueError):
    """Files are being written. A later attempt can succeed."""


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


def save_metadata(db, path, digest, size, track_id, audio=None):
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
    fields["audio_hash"] = audio or audio_hash(path)
    if track_id is None:
        track_id = db.scalar(insert(Track).values(title=None).returning(Track.id))
    db.execute(
        insert(File)
        .values(sha256=digest, track_id=track_id, size_bytes=size, **fields)
        .on_conflict_do_update(index_elements=[File.sha256], set_=fields)
    )
    db.execute(delete(Tag).where(Tag.sha256 == digest))
    many(
        db,
        insert(Tag),
        (
            {"sha256": digest, "name": key, "value_json": json.dumps(val, ensure_ascii=False)}
            for key, val in tags.items()
        ),
    )
    return track_id


def save_paths(db, rows):
    """Record present (path, sha256, mtime_ns, ctime_ns) rows. Leave unchanged ones untouched."""
    new = insert(FilePath)
    stamps = {"mtime_ns": new.excluded.mtime_ns, "ctime_ns": new.excluded.ctime_ns}
    keys = ("path", "sha256", "mtime_ns", "ctime_ns")
    many(
        db,
        new.on_conflict_do_update(
            index_elements=[FilePath.path, FilePath.sha256],
            set_={**stamps, "present": 1},
            where=or_(
                FilePath.present == 0,
                FilePath.mtime_ns != stamps["mtime_ns"],
                FilePath.ctime_ns != stamps["ctime_ns"],
            ),
        ),
        (dict(zip(keys, row, strict=True), present=1) for row in rows),
    )


def existing_entry(db, track_id):
    """The one entry without a local file that a new file plainly belongs to, if any."""
    new = db.execute(
        select(File.title, File.artist, File.duration_seconds).where(
            File.track_id == track_id, File.error.is_(None)
        )
    ).first()
    if not new or not new.title or not new.artist or new.duration_seconds is None:
        return None
    # Same rule as the playlist import: exact artist and title, at most 2 seconds apart.
    names = catalog.same_recording(new.title, new.artist, new.duration_seconds)
    entry = names.selected_columns.id
    candidates = db.scalars(
        names.where(
            entry != track_id,
            ~exists().where(
                File.track_id == entry, FilePath.sha256 == File.sha256, FilePath.present == 1
            ),
            ~exists().where(
                SeparateTrack.a == func.min(entry, track_id),
                SeparateTrack.b == func.max(entry, track_id),
            ),
        )
    ).all()
    return candidates[0] if len(candidates) == 1 else None


@dataclass(frozen=True)
class Indexed:
    """What the catalog knows about files before looking at the disk."""

    present: dict  # path: indexed row
    audio: dict  # digest: audio hash of every known file


@dataclass(frozen=True)
class Inventory:
    """What is on disk, compared with the paths indexed at that time."""

    old: dict  # path: indexed row
    files: dict  # path: (digest, signature)
    audio: dict  # digest: audio hash, only where it was determined anew
    hashed: int

    def lost(self):
        """Indexed paths whose audio is nowhere to be found, so not moved, retagged or replaced."""
        current = {digest for digest, _ in self.files.values()}
        heard = {r.audio_hash for r in self.old.values() if r.sha256 in current}
        heard.update(self.audio.values())
        heard.discard(None)
        return [
            path
            for path, r in self.old.items()
            if path not in self.files and r.sha256 not in current and r.audio_hash not in heard
        ]


def scan(db: Connection, root: Path, *, full=False, allow_empty=False):
    inventory = take_inventory(read_indexed(db), root, full=full, allow_empty=allow_empty)
    return record(db, root, inventory, full=full)


def read_indexed(db):
    known = db.execute(select(File.sha256, File.audio_hash)).all()
    return Indexed(present_paths(db), dict(known))


def present_paths(db):
    indexed = (
        select(
            FilePath.path,
            FilePath.sha256,
            FilePath.mtime_ns,
            FilePath.ctime_ns,
            File.size_bytes,
            File.track_id,
            File.audio_hash,
        )
        .join(File)
        .where(FilePath.present == 1)
    )
    return {r.path: r for r in db.execute(indexed)}


def take_inventory(
    indexed: Indexed, root: Path, *, full=False, allow_empty=False, settle_seconds=0
):
    """Read and hash the files. This can take minutes and needs no database connection.

    Raise `Unsettled` if a new or changed file was touched within the last `settle_seconds`.
    """
    if not root.is_dir():
        raise ValueError(f"Missing music folder: {root}")
    old = indexed.present
    files = {}
    hashed = 0
    for path in media_paths(root):
        relative = path.relative_to(root).as_posix()
        previous = old.get(relative)
        stamp = signature(path)
        if (
            not full
            and previous
            and stamp == (previous.size_bytes, previous.mtime_ns, previous.ctime_ns)
        ):
            digest = previous.sha256
        else:
            if time.time_ns() - stamp[2] < settle_seconds * 1_000_000_000:
                raise Unsettled(f"File may still be written: {relative}")
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            hashed += 1
        files[relative] = (digest, stamp)

    if not files and not allow_empty:
        raise ValueError("No media found. Check the mount or explicitly use --allow-empty.")

    audio = {}
    for relative, (digest, _) in files.items():
        if digest not in audio and (full or indexed.audio.get(digest) is None):
            audio[digest] = audio_hash(root / relative)
    return Inventory(old, files, audio, hashed)


def record(db, root: Path, inventory: Inventory, *, full=False):
    """Write an inventory to the catalog, unless other changes have outdated it."""
    old, files = inventory.old, inventory.files
    if present_paths(db) != old:
        raise ValueError("The index changed while reading files. Please retry.")
    old_counts = Counter(r.sha256 for r in old.values())
    # Resolve all hashes first so a rename, swap or copy wins over path matching.
    current = {digest for digest, _ in files.values()}
    versions = {
        r.sha256: r
        for r in db.execute(
            select(
                File.sha256,
                File.track_id,
                File.audio_hash,
                File.original,
                File.source,
                File.purchased_on,
            ).order_by(text("files.rowid"))
        )
    }
    known = {digest: r.track_id for digest, r in versions.items()}
    audio = {digest: r.audio_hash for digest, r in versions.items()} | inventory.audio
    many(
        db,
        update(File)
        .where(File.sha256 == bindparam("digest"))
        .values(audio_hash=bindparam("audio")),
        (
            {"digest": digest, "audio": value}
            for digest, value in inventory.audio.items()
            if digest in versions and value != versions[digest].audio_hash
        ),
    )
    sources = retagged(files, old, versions, audio)
    claimed = {source.sha256 for source in sources.values()}
    changed = [p for p in old if p not in files or files[p][0] != old[p].sha256]
    many(
        db,
        update(FilePath)
        .where(FilePath.path == bindparam("old_path"), FilePath.present == 1)
        .values(present=0),
        ({"old_path": p} for p in changed),
    )
    new = len(current - known.keys())
    scanned, created = set(), []
    for relative, (digest, stamp) in files.items():
        path = root / relative
        if digest not in known or (full and digest not in scanned):
            previous = old.get(relative)
            track_id = known.get(digest)
            if track_id is None and digest in sources:
                track_id = sources[digest].track_id
            if track_id is None and previous:
                prior = previous.sha256
                if prior not in current and prior not in claimed and old_counts[prior] == 1:
                    # Other audio at a unique path keeps its track but not its provenance.
                    track_id = previous.track_id
            known[digest] = save_metadata(db, path, digest, stamp[0], track_id, audio[digest])
            if track_id is None:
                created.append(known[digest])
            scanned.add(digest)
        if stamp != signature(path):
            raise ValueError(f"File changed while scanning: {relative}. Please retry.")
    save_paths(db, ((path, digest, *stamp[1:]) for path, (digest, stamp) in files.items()))
    for digest, source in sources.items():
        if source.original != "unknown":
            db.execute(
                update(File)
                .where(File.sha256 == digest)
                .values(
                    original=source.original,
                    source=source.source,
                    purchased_on=source.purchased_on,
                )
            )
    # A new file for a known song (e.g. a purchase) completes that entry.
    attached = 0
    for track_id in created:
        if entry := existing_entry(db, track_id):
            catalog.merge(db, entry, track_id)
            attached += 1
    # Refresh the display fields from the active version, preserving notes.
    catalog.refresh_titles(db)
    errors = db.scalar(
        select(func.count())
        .select_from(FilePath)
        .join(File)
        .where(FilePath.present == 1, File.error.is_not(None))
    )
    return {
        "paths": len(files),
        "hashed": inventory.hashed,
        "new_files": new,
        "retagged": len(sources),
        "attached": attached,
        "new_tracks": len(created) - attached,
        "removed_paths": len(old.keys() - files.keys()),
        "errors": errors,
    }


def retagged(files, old, versions, audio):
    """Map digests that just appeared to the earlier version with the same audio, if it is clear.

    `versions` lists all known files, oldest first. A copy with other tags next to an unchanged
    file is not a retagged version of it.
    """
    current = {digest for digest, _ in files.values()}
    vanished = {r.sha256 for r in old.values()} - current
    live = {versions[digest].track_id for digest in current if digest in versions}
    gone = {}
    for digest, version in versions.items():
        if digest in vanished or (digest not in current and version.track_id not in live):
            gone.setdefault(version.audio_hash, []).append(version)
    before = {r.sha256 for r in old.values()}
    sources = {}
    for relative, (digest, _) in files.items():
        if digest in before or digest in sources or not audio[digest]:
            continue
        previous = versions.get(old[relative].sha256) if relative in old else None
        if previous and audio[previous.sha256] == audio[digest]:
            candidates = [previous]
        else:
            candidates = gone.get(audio[digest], [])
            candidates = [c for c in candidates if c.sha256 in vanished] or candidates
        if digest in versions:
            candidates = [c for c in candidates if c.track_id == versions[digest].track_id]
        if len({c.track_id for c in candidates}) == 1:
            sources[digest] = candidates[-1]
    return sources
