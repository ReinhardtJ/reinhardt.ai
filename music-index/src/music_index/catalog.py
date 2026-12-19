"""Queries and manual provenance. No file-system or CLI dependencies."""

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import PurePosixPath

from .enrichment import move_research
from .metadata import CHECKED, CORE
from .text import core_title, folded

PLACEHOLDERS = {"unknown", "unknown artist", "unknown album", "unknown title", "unbekannt"}


def library(db):
    memberships = defaultdict(list)
    if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
        for item in db.execute("""
            SELECT e.track_id, p.id, p.name, p.platform, p.url AS playlist_url,
                   pe.position, e.external_id, e.url, e.duration_seconds
            FROM playlist_entries pe JOIN playlists p ON p.id=pe.playlist_id
            JOIN external_tracks e ON e.id=pe.external_track_id
            ORDER BY p.id, pe.position
        """):
            memberships[item["track_id"]].append(dict(item))
    for row in db.execute(
        "SELECT * FROM library ORDER BY artist COLLATE NOCASE, title COLLATE NOCASE, id"
    ):
        track = dict(row)
        track["playlists"] = memberships[row["id"]]
        if not track["sha256"] and track["playlists"]:
            track["duration_seconds"] = track["playlists"][0]["duration_seconds"]
        del track["position"]
        for flag in ("present", "lossless", "has_cover", "is_video"):
            if track[flag] is not None:
                track[flag] = bool(track[flag])
        track["missing_tags"] = json.loads(track["missing_tags"] or "[]")
        track["placeholders"] = [key for key in CORE if folded(track[key] or "") in PLACEHOLDERS]
        path = PurePosixPath(track["path"] or "")
        track["display_title"] = track["title"] or path.stem or "—"
        track["format"] = path.suffix[1:].upper() or None
        yield track


def needs_review(t):
    return bool(t["error"] or t["placeholders"] or set(CORE).intersection(t["missing_tags"]))


def matches(
    db,
    query="",
    *,
    missing=False,
    incomplete_tags=False,
    review=False,
    non_original=False,
    unknown_original=False,
    videos=False,
    errors=False,
):
    for t in library(db):
        if missing and t["present"]:
            continue
        if incomplete_tags and not t["missing_tags"]:
            continue
        if review and not needs_review(t):
            continue
        if non_original and t["original"] != "no":
            continue
        if unknown_original and t["original"] != "unknown":
            continue
        if videos and not t["is_video"]:
            continue
        if errors and not t["error"]:
            continue
        if query and not any(
            folded(query) in folded(t[key] or "")
            for key in ("artist", "title", "album", "album_artist", "path", "recording_mbid")
        ):
            continue
        yield t


def details(db, track):
    digest = track["sha256"]
    paths = [
        r[0]
        for r in db.execute(
            "SELECT path FROM paths WHERE sha256=? AND present ORDER BY path", (digest,)
        )
    ]
    tags = {
        name: json.loads(value)
        for name, value in db.execute(
            "SELECT name, value_json FROM tags WHERE sha256=? ORDER BY name", (digest,)
        )
    }
    return dict(track, paths=paths, tags=tags)


def stats(db):
    tracks = list(library(db))
    local = [t for t in tracks if t["present"]]
    missing = Counter(key for t in local for key in t["missing_tags"])
    return {
        "tracks": len(tracks),
        "local": len(local),
        "missing": len(tracks) - len(local),
        "paths": db.execute("SELECT count(*) FROM paths WHERE present").fetchone()[0],
        "videos": sum(bool(t["is_video"]) for t in local),
        "codecs": dict(Counter(t["codec"] for t in local)),
        "original": dict(Counter(t["original"] for t in local)),
        "errors": sum(bool(t["error"]) for t in local),
        "with_cover": sum(bool(t["has_cover"]) for t in local),
        "with_recording_mbid": sum(bool(t["recording_mbid"]) for t in local),
        "core_present": sum(not set(CORE).intersection(t["missing_tags"]) for t in local),
        "placeholders": sum(bool(t["placeholders"]) for t in local),
        "review": sum(needs_review(t) for t in local),
        "missing_tags": {k: missing[k] for k in CHECKED},
        "duration_seconds": round(sum(t["duration_seconds"] or 0 for t in local)),
    }


def separated(db):
    return {tuple(r) for r in db.execute("SELECT a, b FROM separate_tracks")}


def similar(db, tolerance=3):
    """Pairs of tracks with the same core title (any of their names) and similar length."""
    names, lengths = defaultdict(set), defaultdict(set)
    for track_id, title, artist, duration in db.execute(
        """SELECT id, title, artist, NULL FROM tracks
           UNION ALL SELECT track_id, title, artist, duration_seconds FROM files
           UNION ALL SELECT track_id, title, artist, duration_seconds FROM external_tracks"""
    ):
        if key := core_title(title, artist):
            names[key].add(track_id)
        if duration is not None:
            lengths[track_id].add(duration)
    skip, pairs = separated(db), {}
    for key, ids in names.items():
        ids = sorted(ids)
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                if (a, b) in skip or (a, b) in pairs:
                    continue
                deltas = [abs(x - y) for x in lengths[a] for y in lengths[b]]
                delta = round(min(deltas), 1) if deltas else None
                if delta is None or delta <= tolerance:
                    pairs[a, b] = {
                        "match": "similar",
                        "key": key,
                        "items": [a, b],
                        "delta_seconds": delta,
                    }
    return list(pairs.values())


def duplicates(db):
    groups = defaultdict(list)
    for row in db.execute("SELECT sha256,path FROM paths WHERE present ORDER BY path"):
        groups["sha256", row["sha256"]].append(row["path"])
    for t in library(db):
        if not t["present"]:
            continue
        if t["recording_mbid"]:
            groups["recording_mbid", t["recording_mbid"]].append(t["id"])
        if t["title"] and t["artist"] and not t["placeholders"]:
            groups["artist_title", (folded(t["artist"]), folded(t["title"]))].append(t["id"])
    exact = [
        {"match": match, "key": key, "items": values}
        for (match, key), values in groups.items()
        if len(values) > 1
    ]
    return exact + similar(db)


def refresh_titles(db, track_id=None):
    """Show the tags of the active local version, if there is a readable one."""
    db.execute(
        """UPDATE tracks SET (title,artist,album)=(f.title,f.artist,f.album)
           FROM library l JOIN files f ON f.sha256=l.sha256
           WHERE tracks.id=l.id AND l.present AND f.error IS NULL AND (:id IS NULL OR l.id=:id)
           AND (tracks.title,tracks.artist,tracks.album) IS NOT (f.title,f.artist,f.album)""",
        {"id": track_id},
    )


def merge(db, keep, drop):
    """Move files, platform entries and notes of one track into another, then remove it."""
    if keep == drop:
        raise ValueError("Cannot merge a track into itself")
    rows = {
        r["id"]: r
        for r in db.execute("SELECT id, notes FROM tracks WHERE id IN (?,?)", (keep, drop))
    }
    if len(rows) != 2:
        raise ValueError(f"Unknown track {drop if keep in rows else keep}")
    if (min(keep, drop), max(keep, drop)) in separated(db):
        raise ValueError(f"Tracks {keep} and {drop} are marked as separate")
    notes = "\n".join(n for n in (rows[keep]["notes"], rows[drop]["notes"]) if n) or None
    move_research(db, keep, drop)
    for table in ("files", "external_tracks"):
        db.execute(f"UPDATE {table} SET track_id=? WHERE track_id=?", (keep, drop))
    # A shopping-list entry follows the merged track; if both were listed, the better place stays.
    db.execute(
        """UPDATE procurement SET position=min(position, coalesce(
               (SELECT position FROM procurement WHERE track_id=?), position)) WHERE track_id=?""",
        (drop, keep),
    )
    db.execute("UPDATE OR IGNORE procurement SET track_id=? WHERE track_id=?", (keep, drop))
    db.execute("DELETE FROM procurement WHERE track_id=?", (drop,))
    db.execute("UPDATE tracks SET notes=? WHERE id=?", (notes, keep))
    for a, b in db.execute(
        "DELETE FROM separate_tracks WHERE ? IN (a,b) RETURNING a, b", (drop,)
    ).fetchall():
        other = b if a == drop else a
        db.execute(
            "INSERT OR IGNORE INTO separate_tracks VALUES (?,?)",
            (min(keep, other), max(keep, other)),
        )
    db.execute("DELETE FROM tracks WHERE id=?", (drop,))
    refresh_titles(db, keep)


def separate(db, a, b, undo=False):
    a, b = min(a, b), max(a, b)
    if a == b:
        raise ValueError("Need two different tracks")
    if undo:
        db.execute("DELETE FROM separate_tracks WHERE a=? AND b=?", (a, b))
    else:
        db.execute("INSERT OR IGNORE INTO separate_tracks VALUES (?,?)", (a, b))


ORIGINAL_STATUSES = ("yes", "no", "unknown")


def mark_original(db, track_id, status, source=None, purchased_on=None, *, expected=None):
    """Optionally require the file and previous status seen by the editor."""
    if status not in ORIGINAL_STATUSES:
        raise ValueError("Status must be yes, no or unknown")
    if purchased_on:
        purchased_on = date.fromisoformat(purchased_on).isoformat()
    with db:
        db.execute("BEGIN IMMEDIATE")
        versions = db.execute(
            """SELECT DISTINCT sha256, original FROM files JOIN paths USING(sha256)
               WHERE track_id=? AND present""",
            (track_id,),
        ).fetchall()
        if len(versions) != 1:
            raise ValueError("Expected exactly one local file version for this track")
        if expected is not None and tuple(versions[0]) != expected:
            raise ValueError("File or original status changed")
        db.execute(
            """UPDATE files SET original=?, source=coalesce(?,source),
               purchased_on=coalesce(?,purchased_on) WHERE sha256=?""",
            (status, source, purchased_on, versions[0][0]),
        )
