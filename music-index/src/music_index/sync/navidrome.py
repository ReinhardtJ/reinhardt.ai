"""Read playlists from Navidrome's SQLite database. It has no stable schema, so expect surprises."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .playlists import ServerPlaylist, ServerState, Song, SourceUnavailable

# NaviBeat regenerates its mixes daily and signs them in the comment.
GENERATED_MARK = "\nnb1:"

PLAYLISTS = """
SELECT p.id, p.name, p.created_at
FROM playlist p JOIN user u ON u.id = p.owner_id
WHERE u.user_name = :user AND coalesce(p.rules, '') = '' AND instr(coalesce(p.comment, ''), :mark) = 0
ORDER BY p.name, p.id
"""

SONGS = """
SELECT t.playlist_id, m.id, m.path, m.title, m.artist, m.album_id, m.duration
FROM playlist_tracks t LEFT JOIN media_file m ON m.id = t.media_file_id
ORDER BY t.playlist_id, t.id
"""


def read_playlists(database: Path, user: str, web_url: str) -> ServerState:
    """Read the user's own playlists in one consistent state, without smart or generated ones."""
    try:
        with closing(_connect(database)) as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM user WHERE user_name = ?", (user,)).fetchone():
                raise SourceUnavailable(f"Unknown Navidrome user: {user}")
            songs = {}
            for row in db.execute(SONGS):
                if row["id"] is not None:
                    songs.setdefault(row["playlist_id"], []).append(_song(row, web_url))
            playlists = tuple(
                ServerPlaylist(
                    id=row["id"],
                    name=row["name"],
                    url=f"{web_url}/app/#/playlist/{row['id']}/show",
                    created_at=_moment(row["created_at"]),
                    songs=tuple(songs.get(row["id"], ())),
                )
                for row in db.execute(PLAYLISTS, {"user": user, "mark": GENERATED_MARK})
            )
            available = frozenset(
                row["id"] for row in db.execute("SELECT id FROM media_file WHERE NOT missing")
            )
    except (sqlite3.Error, ValueError, TypeError) as exc:
        raise SourceUnavailable(f"Cannot read Navidrome: {exc}") from exc
    return ServerState(playlists, available)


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


def _moment(value):
    # Navidrome writes nanoseconds, which fromisoformat cuts to microseconds.
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
