"""Import one complete, ordered playlist snapshot."""

import json
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.sqlite import insert

from .catalog import same_recording
from .database import many
from .models import ExternalTrack, Playlist, PlaylistEntry, Track


def required(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid {key}")
    return value.strip()


def added_at(item):
    """Normalize the optional platform timestamp to UTC seconds."""
    value = item.get("added_at")
    if value is None:
        return None
    moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    if moment is None or moment.tzinfo is None:
        raise ValueError("added_at must be an ISO 8601 time with time zone")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve(db, platform, playlist_id, item):
    title = required(item, "title")
    external_id = url = fallback = None
    if "external_id" not in item or item["external_id"] is not None or item.get("url"):
        external_id = required(item, "external_id")
        url = required(item, "url")
    artist, album, duration = (item.get(k) for k in ("artist", "album", "duration_seconds"))
    if any(v is not None and not isinstance(v, str) for v in (artist, album)):
        raise ValueError("Invalid artist or album")
    if duration is not None and (type(duration) is not int or duration < 0):
        raise ValueError("Invalid duration")

    if not external_id:
        required(item, "artist")
        fallback = json.dumps([playlist_id, title, artist, album, duration])
    identity = {"external_id": external_id} if external_id else {"fallback_key": fallback}
    track_id = db.scalar(select(ExternalTrack.track_id).filter_by(platform=platform, **identity))
    # Match only a unique recording with exact artist/title and compatible duration.
    if not track_id and artist and duration:
        candidates = db.scalars(same_recording(title, artist, duration)).all()
        if len(candidates) == 1:
            track_id = candidates[0]
    created = track_id is None
    if created:
        track_id = db.scalar(
            insert(Track).values(title=title, artist=artist, album=album).returning(Track.id)
        )
    shown = {
        "url": url,
        "title": title,
        "artist": artist,
        "album": album,
        "duration_seconds": duration,
    }
    key = db.scalar(
        insert(ExternalTrack)
        .values(platform=platform, track_id=track_id, **identity, **shown)
        .on_conflict_do_update(index_elements=["platform", *identity], set_=shown)
        .returning(ExternalTrack.id)
    )
    return key, created


def import_playlist(db, snapshot):
    platform = required(snapshot, "platform")
    playlist_id = required(snapshot, "external_id")
    name = required(snapshot, "name")
    url = required(snapshot, "url")
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or not entries or len(entries) != snapshot.get("count"):
        raise ValueError("Expected a complete non-empty playlist")
    key = db.scalar(
        insert(Playlist)
        .values(platform=platform, external_id=playlist_id, name=name, url=url)
        .on_conflict_do_update(
            index_elements=["platform", "external_id"], set_={"name": name, "url": url}
        )
        .returning(Playlist.id)
    )
    resolved = [resolve(db, platform, playlist_id, item) for item in entries]
    # A snapshot without dates keeps known ones, unless a repeated track makes them ambiguous.
    known = dict(
        db.execute(
            select(PlaylistEntry.external_track_id, func.min(PlaylistEntry.added_at))
            .where(PlaylistEntry.playlist_id == key)
            .group_by(PlaylistEntry.external_track_id)
            .having(func.count() == 1)
        ).all()
    )
    occurrences = Counter(external for external, _ in resolved)
    rows = []
    for position, (item, (external, _)) in enumerate(zip(entries, resolved, strict=True), 1):
        added = added_at(item)
        if added is None and occurrences[external] == 1:
            added = known.get(external)
        rows.append(
            {
                "playlist_id": key,
                "position": position,
                "external_track_id": external,
                "added_at": added,
            }
        )
    db.execute(delete(PlaylistEntry).where(PlaylistEntry.playlist_id == key))
    many(db, insert(PlaylistEntry), rows)
    return {
        "playlist_id": key,
        "entries": len(entries),
        "new_tracks": sum(created for _, created in resolved),
    }
