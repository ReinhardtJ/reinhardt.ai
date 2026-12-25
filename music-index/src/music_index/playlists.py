"""Import one complete, ordered playlist snapshot in a single transaction."""

import json
from collections import Counter
from datetime import UTC, datetime

from .text import folded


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
    existing = db.execute(
        "SELECT track_id FROM external_tracks WHERE platform=? AND (external_id=? OR fallback_key=?)",
        (platform, external_id, fallback),
    ).fetchone()
    track_id = existing[0] if existing else None
    # Match only a unique recording with exact artist/title and compatible duration.
    if not track_id and artist and duration:
        candidates = db.execute(
            """SELECT DISTINCT id FROM (
                SELECT id, title, artist, duration_seconds FROM library
                UNION ALL SELECT track_id, title, artist, duration_seconds FROM external_tracks
            ) WHERE fold(title)=? AND fold(artist)=? AND abs(duration_seconds-?) <= 2""",
            (folded(title), folded(artist), duration),
        ).fetchall()
        if len(candidates) == 1:
            track_id = candidates[0][0]
    created = track_id is None
    if created:
        track_id = db.execute(
            "INSERT INTO tracks(title,artist,album) VALUES (?,?,?)", (title, artist, album)
        ).lastrowid
    key = db.execute(
        """INSERT INTO external_tracks
            (platform,external_id,url,title,artist,album,duration_seconds,track_id,fallback_key)
            VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT DO UPDATE SET
            url=excluded.url,title=excluded.title,artist=excluded.artist,album=excluded.album,
            duration_seconds=excluded.duration_seconds RETURNING id""",
        (platform, external_id, url, title, artist, album, duration, track_id, fallback),
    ).fetchone()[0]
    return key, created


def import_playlist(db, snapshot):
    platform = required(snapshot, "platform")
    playlist_id = required(snapshot, "external_id")
    name = required(snapshot, "name")
    url = required(snapshot, "url")
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or not entries or len(entries) != snapshot.get("count"):
        raise ValueError("Expected a complete non-empty playlist")
    db.create_function("fold", 1, lambda s: folded(s or ""), deterministic=True)
    with db:
        key = db.execute(
            """INSERT INTO playlists(platform,external_id,name,url) VALUES (?,?,?,?)
               ON CONFLICT(platform,external_id) DO UPDATE SET
               name=excluded.name,url=excluded.url RETURNING id""",
            (platform, playlist_id, name, url),
        ).fetchone()[0]
        resolved = [resolve(db, platform, playlist_id, item) for item in entries]
        new = sum(created for _, created in resolved)
        # A snapshot without dates keeps known ones, unless a repeated track makes them ambiguous.
        known = dict(
            db.execute(
                """SELECT external_track_id, min(added_at) FROM playlist_entries
                   WHERE playlist_id=? GROUP BY external_track_id HAVING count(*)=1""",
                (key,),
            ).fetchall()
        )
        occurrences = Counter(external for external, _ in resolved)
        db.execute("DELETE FROM playlist_entries WHERE playlist_id=?", (key,))
        for position, (item, (external, _)) in enumerate(zip(entries, resolved, strict=True), 1):
            added = added_at(item)
            if added is None and occurrences[external] == 1:
                added = known.get(external)
            db.execute(
                """INSERT INTO playlist_entries(playlist_id,position,external_track_id,added_at)
                   VALUES (?,?,?,?)""",
                (key, position, external, added),
            )
    return {"playlist_id": key, "entries": len(entries), "new_tracks": new}
