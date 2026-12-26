"""Queries and manual provenance. No file-system or CLI dependencies."""

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import PurePosixPath

from sqlalchemy import delete, func, null, or_, select, union_all, update
from sqlalchemy.dialects.sqlite import insert

from . import models
from .enrichment import move_research
from .metadata import CHECKED, CORE
from .models import (
    ExternalTrack,
    File,
    FilePath,
    Play,
    Playlist,
    PlaylistEntry,
    Procurement,
    SeparateTrack,
    SyncIssue,
    Tag,
    Track,
    TrackFeedback,
)
from .text import core_title, folded

PLACEHOLDERS = {"unknown", "unknown artist", "unknown album", "unknown title", "unbekannt"}


def library(db):
    memberships = defaultdict(list)
    entries = (
        select(
            ExternalTrack.track_id,
            Playlist.id,
            Playlist.name,
            Playlist.platform,
            Playlist.url.label("playlist_url"),
            PlaylistEntry.position,
            PlaylistEntry.added_at,
            ExternalTrack.external_id,
            ExternalTrack.url,
            ExternalTrack.duration_seconds,
        )
        .select_from(PlaylistEntry)
        .join(Playlist)
        .join(ExternalTrack)
        .order_by(Playlist.id, PlaylistEntry.position)
    )
    for item in db.execute(entries).mappings():
        memberships[item["track_id"]].append(dict(item))
    plays = {
        r.track_id: r
        for r in db.execute(
            select(
                Play.track_id,
                func.count().label("play_count"),
                func.max(Play.played_at).label("last_played_at"),
            ).group_by(Play.track_id)
        )
    }
    feedback = {r.track_id: r for r in db.execute(select(TrackFeedback.__table__))}
    view = models.library
    tracks = select(view).order_by(
        view.c.artist.collate("NOCASE"), view.c.title.collate("NOCASE"), view.c.id
    )
    for row in db.execute(tracks).mappings():
        track = dict(row)
        track["playlists"] = memberships[row["id"]]
        played, liked = plays.get(row["id"]), feedback.get(row["id"])
        track["play_count"] = played.play_count if played else 0
        track["last_played_at"] = played.last_played_at if played else None
        track["favorite"] = bool(liked and liked.favorite)
        track["favorited_at"] = liked.favorited_at if liked else None
        track["rating"] = liked.rating if liked else None
        if not track["sha256"] and track["playlists"]:
            track["duration_seconds"] = track["playlists"][0]["duration_seconds"]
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
    paths = db.scalars(
        select(FilePath.path)
        .where(FilePath.sha256 == digest, FilePath.present == 1)
        .order_by(FilePath.path)
    ).all()
    tags = db.execute(
        select(Tag.name, Tag.value_json).where(Tag.sha256 == digest).order_by(Tag.name)
    )
    return dict(track, paths=paths, tags={name: json.loads(value) for name, value in tags})


def stats(db):
    tracks = list(library(db))
    local = [t for t in tracks if t["present"]]
    missing = Counter(key for t in local for key in t["missing_tags"])
    return {
        "tracks": len(tracks),
        "local": len(local),
        "missing": len(tracks) - len(local),
        "paths": db.scalar(select(func.count()).select_from(FilePath).where(FilePath.present == 1)),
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
    return {tuple(r) for r in db.execute(select(SeparateTrack.a, SeparateTrack.b))}


def same_recording(title, artist, seconds, *others):
    """Select tracks with exactly this artist and title, at most 2 seconds apart.

    Searches the index and platform entries, plus other selects of (id, title, artist, duration).
    """
    view = models.library.c
    names = union_all(
        select(view.id, view.title, view.artist, view.duration_seconds),
        select(
            ExternalTrack.track_id,
            ExternalTrack.title,
            ExternalTrack.artist,
            ExternalTrack.duration_seconds,
        ),
        *others,
    ).subquery()
    return (
        select(names.c.id)
        .distinct()
        .where(
            func.fold(names.c.title) == folded(title),
            func.fold(names.c.artist) == folded(artist),
            func.abs(names.c.duration_seconds - seconds) <= 2,
        )
    )


def similar(db, tolerance=3):
    """Pairs of tracks with the same core title (any of their names) and similar length."""
    names, lengths = defaultdict(set), defaultdict(set)
    for track_id, title, artist, duration in db.execute(
        union_all(
            select(Track.id, Track.title, Track.artist, null()),
            *(
                select(t.track_id, t.title, t.artist, t.duration_seconds)
                for t in (File, ExternalTrack)
            ),
        )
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
    for digest, path in db.execute(
        select(FilePath.sha256, FilePath.path).where(FilePath.present == 1).order_by(FilePath.path)
    ):
        groups["sha256", digest].append(path)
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
    view = models.library.c
    statement = (
        update(Track)
        .where(
            Track.id == view.id,
            view.present == 1,
            File.sha256 == view.sha256,
            File.error.is_(None),
            or_(
                Track.title.is_distinct_from(File.title),
                Track.artist.is_distinct_from(File.artist),
                Track.album.is_distinct_from(File.album),
            ),
        )
        .values(title=File.title, artist=File.artist, album=File.album)
    )
    if track_id is not None:
        statement = statement.where(Track.id == track_id)
    db.execute(statement)


def merge(db, keep, drop):
    """Move files, platform entries and notes of one track into another, then remove it."""
    if keep == drop:
        raise ValueError("Cannot merge a track into itself")
    notes = {
        r.id: r.notes
        for r in db.execute(select(Track.id, Track.notes).where(Track.id.in_((keep, drop))))
    }
    if len(notes) != 2:
        raise ValueError(f"Unknown track {drop if keep in notes else keep}")
    if (min(keep, drop), max(keep, drop)) in separated(db):
        raise ValueError(f"Tracks {keep} and {drop} are marked as separate")
    move_research(db, keep, drop)
    for table in (File, ExternalTrack, SyncIssue):
        db.execute(update(table).where(table.track_id == drop).values(track_id=keep))
    # Both may hold the same play, and only one can hold the feedback. The leftovers go with DROP.
    for table in (Play, TrackFeedback):
        db.execute(
            update(table)
            .where(table.track_id == drop)
            .values(track_id=keep)
            .prefix_with("OR IGNORE")
        )
    # A shopping-list entry follows the merged track; if both were listed, the better place stays.
    places = db.scalars(
        select(Procurement.position)
        .where(Procurement.track_id.in_((keep, drop)))
        .order_by(Procurement.position)
    ).all()
    if len(places) == 2:
        db.execute(delete(Procurement).where(Procurement.track_id == drop))
    if places:
        db.execute(
            update(Procurement)
            .where(Procurement.track_id.in_((keep, drop)))
            .values(track_id=keep, position=places[0])
        )
    joined = "\n".join(n for n in (notes[keep], notes[drop]) if n) or None
    db.execute(update(Track).where(Track.id == keep).values(notes=joined))
    removed = db.execute(
        delete(SeparateTrack)
        .where(or_(SeparateTrack.a == drop, SeparateTrack.b == drop))
        .returning(SeparateTrack.a, SeparateTrack.b)
    ).all()
    for a, b in removed:
        separate(db, keep, b if a == drop else a)
    db.execute(delete(Track).where(Track.id == drop))
    refresh_titles(db, keep)


def separate(db, a, b, undo=False):
    a, b = min(a, b), max(a, b)
    if a == b:
        raise ValueError("Need two different tracks")
    if undo:
        db.execute(delete(SeparateTrack).where(SeparateTrack.a == a, SeparateTrack.b == b))
    else:
        db.execute(insert(SeparateTrack).values(a=a, b=b).on_conflict_do_nothing())


ORIGINAL_STATUSES = ("yes", "no", "unknown")


def mark_original(db, track_id, status, source=None, purchased_on=None, *, expected=None):
    """Optionally require the file and previous status seen by the editor."""
    if status not in ORIGINAL_STATUSES:
        raise ValueError("Status must be yes, no or unknown")
    if purchased_on:
        purchased_on = date.fromisoformat(purchased_on).isoformat()
    versions = db.execute(
        select(File.sha256, File.original)
        .distinct()
        .join(FilePath)
        .where(File.track_id == track_id, FilePath.present == 1)
    ).all()
    if len(versions) != 1:
        raise ValueError("Expected exactly one local file version for this track")
    if expected is not None and tuple(versions[0]) != expected:
        raise ValueError("File or original status changed")
    db.execute(
        update(File)
        .where(File.sha256 == versions[0].sha256)
        .values(
            original=status,
            source=func.coalesce(source, File.source),
            purchased_on=func.coalesce(purchased_on, File.purchased_on),
        )
    )
