"""Read playlists and listening data from Navidrome's SQLite database. It has no stable schema, so expect surprises."""

import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .rules import Feedback, ServerPlaylist, ServerState, Song, SourceUnavailable

# NaviBeat regenerates its mixes daily and signs them in the comment.
GENERATED_MARK = "\nnb1:"

PLAYLISTS = """
SELECT p.id, p.name, p.created_at
FROM playlist p JOIN user u ON u.id = p.owner_id
WHERE u.user_name = :user AND coalesce(p.rules, '') = '' AND instr(coalesce(p.comment, ''), :mark) = 0
ORDER BY p.name, p.id
"""

SONGS = "SELECT id, path, title, artist, album_id, duration, missing FROM media_file"

ENTRIES = "SELECT playlist_id, media_file_id FROM playlist_tracks ORDER BY playlist_id, id"

PLAYS = "SELECT media_file_id, submission_time FROM scrobbles WHERE user_id = ?"

FEEDBACK = """
SELECT item_id, starred, starred_at, rating FROM annotation
WHERE user_id = ? AND item_type = 'media_file' AND (starred OR rating > 0)
ORDER BY item_id
"""


def read_server(database: Path, user: str, web_url: str) -> ServerState:
    """Read one consistent state of the user's data, without smart or generated playlists."""
    try:
        with closing(_connect(database)) as db:
            db.execute("BEGIN")
            owner = db.execute("SELECT id FROM user WHERE user_name = ?", (user,)).fetchone()
            if not owner:
                raise SourceUnavailable(f"Unknown Navidrome user: {user}")
            rows = db.execute(SONGS).fetchall()
            songs = {row["id"]: _song(row, web_url) for row in rows}
            entries = defaultdict(list)
            for playlist_id, song_id in db.execute(ENTRIES):
                if song_id in songs:
                    entries[playlist_id].append(songs[song_id])
            playlists = tuple(
                ServerPlaylist(
                    id=row["id"],
                    name=row["name"],
                    url=f"{web_url}/app/#/playlist/{row['id']}/show",
                    created_at=_moment(row["created_at"]),
                    songs=tuple(entries[row["id"]]),
                )
                for row in db.execute(PLAYLISTS, {"user": user, "mark": GENERATED_MARK})
            )
            plays = tuple(
                (song_id, _text(datetime.fromtimestamp(seconds, UTC)))
                for song_id, seconds in db.execute(PLAYS, (owner["id"],))
            )
            feedback = tuple(_feedback(row) for row in db.execute(FEEDBACK, (owner["id"],)))
    except (sqlite3.Error, ValueError, TypeError) as exc:
        raise SourceUnavailable(f"Cannot read Navidrome: {exc}") from exc
    available = frozenset(row["id"] for row in rows if not row["missing"])
    return ServerState(playlists, available, songs, plays, feedback)


def _connect(database):
    db = sqlite3.connect(
        f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=15, isolation_level=None
    )
    db.row_factory = sqlite3.Row
    return db


def _song(row, web_url):
    return Song(
        id=row["id"],
        path=row["path"],
        title=row["title"],
        artist=row["artist"] or None,
        duration_seconds=round(row["duration"]) if row["duration"] else None,
        url=f"{web_url}/app/#/album/{row['album_id']}/show",
    )


def _feedback(row):
    favorite = bool(row["starred"])
    return Feedback(
        song_id=row["item_id"],
        favorite=favorite,
        favorited_at=_text(_moment(row["starred_at"])) if favorite and row["starred_at"] else None,
        rating=row["rating"] or None,
    )


def _text(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _moment(value):
    # Navidrome writes nanoseconds, which fromisoformat cuts to microseconds.
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
