"""Import one complete, ordered playlist snapshot in a single transaction."""

import json

from .text import folded


def required(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid {key}")
    return value.strip()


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
        db.execute("DELETE FROM playlist_entries WHERE playlist_id=?", (key,))
        new = 0
        for position, item in enumerate(entries, 1):
            external, created = resolve(db, platform, playlist_id, item)
            new += created
            db.execute("INSERT INTO playlist_entries VALUES (?,?,?)", (key, position, external))
    return {"playlist_id": key, "entries": len(entries), "new_tracks": new}
