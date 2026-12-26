"""Load and save the server's playlists in the catalog. The caller owns the transaction."""

from collections import defaultdict

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.sqlite import insert

from ..database import many
from ..models import ExternalTrack, File, FilePath, Playlist, PlaylistEntry
from .playlists import Entry, IndexedPlaylist, Plan, Song

PLATFORM = "Navidrome"


def load_playlists(db) -> dict[str, IndexedPlaylist]:
    entries = defaultdict(list)
    rows = (
        select(
            PlaylistEntry.playlist_id,
            PlaylistEntry.added_at,
            ExternalTrack.track_id,
            ExternalTrack.external_id,
            ExternalTrack.title,
            ExternalTrack.artist,
            ExternalTrack.duration_seconds,
            ExternalTrack.url,
        )
        .join(ExternalTrack)
        .join(Playlist)
        .where(Playlist.platform == PLATFORM)
        .order_by(PlaylistEntry.playlist_id, PlaylistEntry.position)
    )
    for r in db.execute(rows):
        entries[r.playlist_id].append(
            Entry(
                track_id=r.track_id,
                song_id=r.external_id,
                title=r.title,
                artist=r.artist,
                duration_seconds=r.duration_seconds,
                url=r.url,
                added_at=r.added_at,
            )
        )
    return {
        r.external_id: IndexedPlaylist(r.external_id, r.name, r.url, tuple(entries[r.id]))
        for r in db.execute(
            select(Playlist.id, Playlist.external_id, Playlist.name, Playlist.url).where(
                Playlist.platform == PLATFORM
            )
        )
    }


def track_finder(db):
    """Find a song's track by its present path, then by its ID, then by a path of the past.

    The server may not have noticed a renamed or deleted file yet.
    """
    present, past = {}, defaultdict(set)
    for r in db.execute(select(FilePath.path, FilePath.present, File.track_id).join(File)):
        if r.present:
            present[r.path] = r.track_id
        past[r.path].add(r.track_id)
    known = dict(
        db.execute(
            select(ExternalTrack.external_id, ExternalTrack.track_id).where(
                ExternalTrack.platform == PLATFORM
            )
        ).all()
    )

    def find_track(song: Song):
        if song.path in present:
            return present[song.path]
        if song.id in known:
            return known[song.id]
        candidates = past.get(song.path, ())
        return next(iter(candidates)) if len(candidates) == 1 else None

    return find_track


def save(db, plan: Plan):
    for playlist in plan.save:
        _save_playlist(db, playlist)
    for playlist in plan.remove:
        db.execute(
            delete(Playlist).where(
                Playlist.platform == PLATFORM, Playlist.external_id == playlist.id
            )
        )
    if plan.save or plan.remove:
        db.execute(
            delete(ExternalTrack).where(
                ExternalTrack.platform == PLATFORM,
                ~exists().where(PlaylistEntry.external_track_id == ExternalTrack.id),
            )
        )


def _save_playlist(db, playlist):
    shown = {"name": playlist.name, "url": playlist.url}
    key = db.scalar(
        insert(Playlist)
        .values(platform=PLATFORM, external_id=playlist.id, **shown)
        .on_conflict_do_update(index_elements=["platform", "external_id"], set_=shown)
        .returning(Playlist.id)
    )
    songs = {entry.song_id: _save_song(db, entry) for entry in playlist.entries}
    db.execute(delete(PlaylistEntry).where(PlaylistEntry.playlist_id == key))
    many(
        db,
        insert(PlaylistEntry),
        (
            {
                "playlist_id": key,
                "position": position,
                "external_track_id": songs[entry.song_id],
                "added_at": entry.added_at,
            }
            for position, entry in enumerate(playlist.entries, 1)
        ),
    )


def _save_song(db, entry):
    shown = {
        "track_id": entry.track_id,
        "url": entry.url,
        "title": entry.title,
        "artist": entry.artist,
        "duration_seconds": entry.duration_seconds,
    }
    return db.scalar(
        insert(ExternalTrack)
        .values(platform=PLATFORM, external_id=entry.song_id, **shown)
        .on_conflict_do_update(index_elements=["platform", "external_id"], set_=shown)
        .returning(ExternalTrack.id)
    )
