"""Plan file placement and conservative links to existing tracks."""

import re
from dataclasses import dataclass
from pathlib import Path

from .. import scanner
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
    candidates = {
        r[0]
        for r in db.execute(
            """
        SELECT id FROM (
          SELECT id,title,artist,duration_seconds FROM library
          UNION ALL SELECT track_id,title,artist,duration_seconds FROM external_tracks
          UNION ALL SELECT track_id,canonical_title,artist_credit,duration_seconds FROM track_metadata
        ) WHERE fold(title)=? AND fold(artist)=? AND abs(duration_seconds-?)<=2
        UNION SELECT track_id FROM files WHERE sha256=?
    """,
            (folded(title), folded(artist), seconds, t.digest),
        )
    }
    mbid = t.recording["recording"]["id"] if t.recording else None
    if mbid:
        candidates.update(
            r[0]
            for r in db.execute(
                """
            SELECT track_id FROM research WHERE recording_mbid=? AND outcome='matched'
            UNION SELECT track_id FROM track_identifiers WHERE scheme='recording' AND value=?
        """,
                (mbid, mbid),
            )
        )
    if len(candidates) > 1:
        raise ValueError(
            f"Ambiguous match at {t.disc}.{t.position}. Review tracks {sorted(candidates)}"
        )
    if not candidates:
        return None, None
    tid = candidates.pop()
    if (
        mbid
        and db.execute(
            """SELECT 1 FROM research WHERE track_id=? AND outcome='matched'
                               AND recording_mbid!=?""",
            (tid, mbid),
        ).fetchone()
    ):
        raise ValueError(f"Conflicting recording for track {tid}")
    for row in db.execute(
        """SELECT * FROM files JOIN paths USING(sha256)
                             WHERE track_id=? AND present""",
        (tid,),
    ):
        p = safe_path(root, Path(row["path"]))
        if not p.is_file():
            raise ValueError(f"Missing indexed file for track {tid}. Run music scan first.")
        if (
            scanner.signature(p) != (row["size_bytes"], row["mtime_ns"], row["ctime_ns"])
            and sha256(p) != row["sha256"]
        ):
            raise ValueError(f"File changed for track {tid}. Run music scan first.")
        if row["sha256"] == t.digest or (
            t.path.suffix == p.suffix.lower()
            and t.path.suffix in {".flac", ".m4a", ".mp4"}
            and folded(row["album"] or "") == folded(t.tags["album"] or "")
            and audio_digest(p) == audio_digest(t.path)
        ):
            return tid, p
    return tid, None


def _existing_action(db, album, t, tid, path):
    row = db.execute(
        """SELECT f.* FROM paths p JOIN files f USING(sha256)
                      WHERE p.path=? AND p.present AND f.track_id=?""",
        (str(path), tid),
    ).fetchone()
    if album.purchased_on:
        if row["original"] == "no" or row["purchased_on"] not in (None, album.purchased_on):
            raise ValueError(f"Conflicting provenance on track {tid}")
        if row["original"] != "yes" or not row["purchased_on"]:
            return "update"
    assigned = db.execute(
        """SELECT 1 FROM release_tracks rt JOIN releases r ON r.id=rt.release_id
           JOIN albums a ON a.id=r.album_id WHERE rt.track_id=? AND rt.disc=? AND rt.position=?
           AND fold(a.title)=? AND fold(a.artist)=? AND (? IS NULL OR r.release_mbid=?)""",
        (
            tid,
            t.disc,
            t.position,
            folded(album.title),
            folded(album.artist),
            (album.release or {}).get("id"),
            (album.release or {}).get("id"),
        ),
    ).fetchone()
    if (not assigned and album.title and t.position) or (
        album.url and row["source"] in (None, album.provider)
    ):
        return "update"
    if (
        album.streaming
        and not db.execute(
            """SELECT 1 FROM resource_links WHERE track_id=?
           AND kind='stream' AND provider='TIDAL'""",
            (tid,),
        ).fetchone()
    ):
        return "update"
    return "skip"


def plan(db, root, album):
    db.create_function("fold", 1, lambda s: folded(s or ""), deterministic=True)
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
            if (
                dest.exists()
                or db.execute(
                    "SELECT 1 FROM paths WHERE path=? AND present", (str(rel),)
                ).fetchone()
            ):
                raise ValueError(f"Destination already occupied at {number}. No files replaced.")
            entries.append(Entry(t, rel, tid, "attach" if tid else "create"))
    return entries
