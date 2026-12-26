"""Decide how the indexed playlists follow the server. Pure functions on plain data."""

from collections import Counter, defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

# Older playlists were filled at unknown times, so their entries get no date.
NEW_PLAYLIST = timedelta(days=1)


class SourceUnavailable(Exception):
    """The server's playlists cannot be read. Nothing is known about their state."""


@dataclass(frozen=True)
class Song:
    """A file as the server knows it."""

    id: str
    path: str
    title: str
    artist: str | None
    duration_seconds: int | None
    url: str


@dataclass(frozen=True)
class ServerPlaylist:
    id: str
    name: str
    url: str
    created_at: datetime
    songs: tuple[Song, ...]


@dataclass(frozen=True)
class Feedback:
    """A favorite, a rating or both."""

    song_id: str
    favorite: bool
    favorited_at: str | None
    rating: int | None


@dataclass(frozen=True)
class ServerState:
    playlists: tuple[ServerPlaylist, ...]
    available: frozenset[str]  # IDs of all songs whose file the server can find
    songs: dict[str, Song] = field(default_factory=dict)  # all songs by ID
    plays: tuple[tuple[str, str], ...] = ()  # song ID and time
    feedback: tuple[Feedback, ...] = ()


@dataclass(frozen=True)
class Entry:
    """A playlist position in the index. The path of a song is not part of it."""

    track_id: int
    song_id: str
    title: str
    artist: str | None
    duration_seconds: int | None
    url: str | None
    added_at: str | None


@dataclass(frozen=True)
class IndexedPlaylist:
    id: str
    name: str
    url: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class Issue:
    kind: str  # "unknown_file" or "lost_on_server"
    playlist_id: str
    playlist: str
    title: str
    track_id: int | None = None
    path: str | None = None


@dataclass
class Plan:
    save: list[IndexedPlaylist] = field(default_factory=list)
    remove: list[IndexedPlaylist] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    unchanged: int = 0


def plan(
    server: ServerState,
    indexed: dict[str, IndexedPlaylist],
    find_track: Callable[[Song], int | None],
    now: datetime,
) -> Plan:
    """Mirror the server. A playlist with a song the index does not know yet stays as it is."""
    result = Plan()
    for playlist in server.playlists:
        tracks = [find_track(song) for song in playlist.songs]
        if None in tracks:
            result.issues += [
                Issue("unknown_file", playlist.id, playlist.name, song.title, path=song.path)
                for song, track_id in zip(playlist.songs, tracks, strict=True)
                if track_id is None
            ]
            continue
        before = indexed.get(playlist.id)
        after = IndexedPlaylist(
            playlist.id, playlist.name, playlist.url, _entries(playlist, tracks, before, now)
        )
        if after == before:
            result.unchanged += 1
            continue
        result.save.append(after)
        if before:
            result.issues += _lost(before, after, server.available)
    present = {playlist.id for playlist in server.playlists}
    result.remove = [p for key, p in indexed.items() if key not in present]
    return result


def open_issues(
    earlier: list[Issue], result: Plan, current: dict[str, IndexedPlaylist]
) -> list[Issue]:
    """Add earlier losses, until the track is back in its playlist or the playlist is gone."""
    return [
        issue
        for issue in earlier
        if issue.kind == "lost_on_server"
        and issue.playlist_id in current
        and issue.track_id not in {e.track_id for e in current[issue.playlist_id].entries}
    ] + result.issues


def new_plays(
    server: ServerState,
    known: set[tuple[int, str]],
    find_track: Callable[[Song], int | None],
) -> set[tuple[int, str]]:
    """Plays only accumulate. Those of a file the index does not know yet follow later."""
    tracks = _tracks_of({song_id for song_id, _ in server.plays}, server, find_track)
    return {(tracks[s], played_at) for s, played_at in server.plays if s in tracks} - known


def current_feedback(
    server: ServerState,
    known: dict[int, Feedback],
    find_track: Callable[[Song], int | None],
) -> dict[int, Feedback]:
    """Mirror the server, but keep what it lost together with a song."""
    tracks = _tracks_of({f.song_id for f in server.feedback}, server, find_track)
    result = {t: f for t, f in known.items() if f.song_id not in server.available}
    mirrored = {}
    for item in server.feedback:
        if (track_id := tracks.get(item.song_id)) is None:
            continue
        # With several songs of one track, the best rating and any favorite count.
        other = mirrored.get(track_id, item)
        favorite = item if item.favorite else other
        mirrored[track_id] = Feedback(
            other.song_id,
            favorite.favorite,
            favorite.favorited_at,
            max(item.rating or 0, other.rating or 0) or None,
        )
    return result | mirrored


def changes(before: IndexedPlaylist | None, after: IndexedPlaylist) -> dict:
    """Describe a saved playlist for people."""
    if before is None:
        return {"name": after.name, "new": True, "entries": len(after.entries)}
    old, new = (Counter(e.track_id for e in p.entries) for p in (before, after))
    kept_before = _common_order(before, new)
    kept_after = _common_order(after, old)
    return {
        "name": after.name,
        **({"renamed_from": before.name} if before.name != after.name else {}),
        "added": _titles(after, new - old),
        "removed": _titles(before, old - new),
        "reordered": kept_before != kept_after,
    }


def _tracks_of(song_ids, server, find_track):
    found = {s: find_track(server.songs[s]) for s in song_ids if s in server.songs}
    return {song_id: track_id for song_id, track_id in found.items() if track_id is not None}


def _entries(playlist, tracks, before, now):
    """Keep known dates, also unknown ones. Only songs that are new to the playlist get a date."""
    dates = defaultdict(deque)
    for entry in before.entries if before else ():
        dates[entry.track_id].append(entry.added_at)
    is_observed = before is not None or now - playlist.created_at <= NEW_PLAYLIST
    first_seen = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if is_observed else None
    return tuple(
        Entry(
            track_id=track_id,
            song_id=song.id,
            title=song.title,
            artist=song.artist,
            duration_seconds=song.duration_seconds,
            url=song.url,
            added_at=dates[track_id].popleft() if dates[track_id] else first_seen,
        )
        for song, track_id in zip(playlist.songs, tracks, strict=True)
    )


def _lost(before, after, available):
    """Entries that vanished along with the server's song. Removals by hand leave the song."""
    kept = {entry.track_id for entry in after.entries}
    return [
        Issue("lost_on_server", after.id, after.name, entry.title, entry.track_id)
        for entry in before.entries
        if entry.track_id not in kept and entry.song_id not in available
    ]


def _common_order(playlist, other):
    remaining = Counter(other)
    order = []
    for entry in playlist.entries:
        if remaining[entry.track_id] > 0:
            remaining[entry.track_id] -= 1
            order.append(entry.track_id)
    return order


def _titles(playlist, counts):
    titles = {entry.track_id: entry.title for entry in playlist.entries}
    return [titles[track_id] for track_id in counts.elements()]
