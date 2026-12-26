"""Run one sync: files first, then the playlists that refer to them."""

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .. import scanner
from ..database import open_engine
from . import index
from .playlists import ServerState, SourceUnavailable, changes, plan

# Copies and downloads in progress wait for the next run.
SETTLE_SECONDS = 60


class TooManyRemovals(ValueError):
    """A missing mount or a reset server looks like a mass deletion. A person has to confirm it."""


def sync(
    database: Path,
    music: Path,
    read_server: Callable[[], ServerState],
    now: datetime,
    *,
    accept_removals=False,
) -> dict:
    """Commit files and playlists together, or nothing. An unreadable server only skips playlists."""
    with open_engine(database).begin() as db:
        indexed = scanner.read_indexed(db)
    # Reading files can take minutes, so no transaction may be open: it would block all writers.
    inventory = scanner.take_inventory(indexed, music, settle_seconds=SETTLE_SECONDS)
    if not accept_removals:
        _check_removals("files", len(inventory.lost()), len(inventory.old), share=0.1, few=20)
    try:
        server, unavailable = read_server(), None
    except SourceUnavailable as exc:
        server, unavailable = None, str(exc)
    with open_engine(database, "rw").begin() as db:
        files = scanner.record(db, music, inventory)
        if server is None:
            return {"files": files, "playlists": {"skipped": unavailable}, "issues": []}
        return {"files": files, **_sync_playlists(db, server, now, accept_removals)}


def _sync_playlists(db, server, now, accept_removals):
    indexed = index.load_playlists(db)
    result = plan(server, indexed, index.track_finder(db), now)
    if not accept_removals:
        _check_removals("playlists", len(result.remove), len(indexed), share=0.25, few=3)
    index.save(db, result)
    return {
        "playlists": {
            "saved": [changes(indexed.get(p.id), p) for p in result.save],
            "removed": [p.name for p in result.remove],
            "unchanged": result.unchanged,
        },
        "issues": [asdict(issue) for issue in result.issues],
    }


def _check_removals(what, removed, total, *, share, few):
    if removed > few and removed > total * share:
        raise TooManyRemovals(
            f"{removed} of {total} {what} are gone. Check the source, or use --accept-removals."
        )
