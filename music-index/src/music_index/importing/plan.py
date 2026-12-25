"""Plan file placement and conservative links to existing tracks."""

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import exists, func, select

from .. import scanner
from ..catalog import same_recording
from ..models import (
    Album,
    File,
    FilePath,
    Release,
    ReleaseTrack,
    Research,
    ResourceLink,
    TrackIdentifier,
    TrackMetadata,
)
from ..text import folded
from . import Track, sha256
from .media import audio_digest


@dataclass
class Entry:
    track: Track
    path: Path
    track_id: int | None
    action: str

    @property
    def write_file(self):
        return self.action in ("create", "attach")


def component(name):
    value = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]+', " - ", name)
    value = " ".join(value.split()).strip(" .")
    if not value or len(value.encode()) > 230:
        raise ValueError("Invalid or oversized path component")
    return value


def safe_path(root, relative):
    path = root / relative
    if (
        path.resolve() != path
        or not path.is_relative_to(root)
        or ".." in path.parts
        or path.is_symlink()
    ):
        raise ValueError("Unsafe music path or symbolic link")
    return path


def _match(db, root, t):
    artist, title, seconds = (t.tags[k] for k in ("artist", "title", "duration_seconds"))
    canonical = select(
        TrackMetadata.track_id,
        TrackMetadata.canonical_title,
        TrackMetadata.artist_credit,
        TrackMetadata.duration_seconds,
    )
    candidates = set(db.scalars(same_recording(title, artist, seconds, canonical)))
    candidates.update(db.scalars(select(File.track_id).where(File.sha256 == t.digest)))
    mbid = t.recording["recording"]["id"] if t.recording else None
    if mbid:
        candidates.update(
            db.scalars(
                select(Research.track_id).where(
                    Research.recording_mbid == mbid, Research.outcome == "matched"
                )
            )
        )
        candidates.update(
            db.scalars(
                select(TrackIdentifier.track_id).where(
                    TrackIdentifier.scheme == "recording", TrackIdentifier.value == mbid
                )
            )
        )
    if len(candidates) > 1:
        raise ValueError(
            f"Ambiguous match at {t.disc}.{t.position}. Review tracks {sorted(candidates)}"
        )
    if not candidates:
        return None, None
    tid = candidates.pop()
    if mbid and db.scalar(
        select(
            exists().where(
                Research.track_id == tid,
                Research.outcome == "matched",
                Research.recording_mbid != mbid,
            )
        )
    ):
        raise ValueError(f"Conflicting recording for track {tid}")
    for row in db.execute(
        select(
            FilePath.path,
            FilePath.sha256,
            FilePath.mtime_ns,
            FilePath.ctime_ns,
            File.size_bytes,
            File.album,
        )
        .join(File)
        .where(File.track_id == tid, FilePath.present == 1)
    ):
        p = safe_path(root, Path(row.path))
        if not p.is_file():
            raise ValueError(f"Missing indexed file for track {tid}. Run music scan first.")
        if (
            scanner.signature(p) != (row.size_bytes, row.mtime_ns, row.ctime_ns)
            and sha256(p) != row.sha256
        ):
            raise ValueError(f"File changed for track {tid}. Run music scan first.")
        if row.sha256 == t.digest or (
            t.path.suffix == p.suffix.lower()
            and t.path.suffix in {".flac", ".m4a", ".mp4"}
            and folded(row.album or "") == folded(t.tags["album"] or "")
            and audio_digest(p) == audio_digest(t.path)
        ):
            return tid, p
    return tid, None


def _existing_action(db, album, t, tid, path):
    row = db.execute(
        select(File.original, File.purchased_on, File.source)
        .join(FilePath)
        .where(FilePath.path == str(path), FilePath.present == 1, File.track_id == tid)
    ).one()
    if album.purchased_on:
        if row.original == "no" or row.purchased_on not in (None, album.purchased_on):
            raise ValueError(f"Conflicting provenance on track {tid}")
        if row.original != "yes" or not row.purchased_on:
            return "update"
    positions = (
        select(ReleaseTrack.release_id)
        .select_from(ReleaseTrack)
        .join(Release)
        .join(Album)
        .where(
            ReleaseTrack.track_id == tid,
            ReleaseTrack.disc == t.disc,
            ReleaseTrack.position == t.position,
            func.fold(Album.title) == folded(album.title),
            func.fold(Album.artist) == folded(album.artist),
        )
    )
    if release := (album.release or {}).get("id"):
        positions = positions.where(Release.release_mbid == release)
    assigned = db.execute(positions).first()
    if (not assigned and album.title and t.position) or (
        album.url and row.source in (None, album.provider)
    ):
        return "update"
    if album.streaming and not db.scalar(
        select(
            exists().where(
                ResourceLink.track_id == tid,
                ResourceLink.kind == "stream",
                ResourceLink.provider == "TIDAL",
            )
        )
    ):
        return "update"
    return "skip"


def plan(db, root, album):
    folder = Path(component(album.artist)) / component(album.title or "Singles")
    multi = any(t.disc > 1 for t in album.tracks)
    entries = []
    used = set()
    for t in album.tracks:
        tid, existing = _match(db, root, t)
        if tid is not None:
            if tid in used:
                raise ValueError(f"Multiple positions match track {tid}")
            used.add(tid)
        number = (f"{t.disc}-" if multi else "") + f"{t.position:02}"
        prefix = f"{number} - " if t.position and album.title else ""
        name = component(prefix + t.tags["title"]) + t.path.suffix
        rel = folder / name
        if existing:
            rel = existing.relative_to(root)
            entries.append(Entry(t, rel, tid, _existing_action(db, album, t, tid, rel)))
        else:
            dest = safe_path(root, rel)
            occupied = exists().where(FilePath.path == str(rel), FilePath.present == 1)
            if dest.exists() or db.scalar(select(occupied)):
                raise ValueError(f"Destination already occupied at {number}. No files replaced.")
            entries.append(Entry(t, rel, tid, "attach" if tid else "create"))
    return entries
