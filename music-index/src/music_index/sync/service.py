"""Run one sync: files first, then the playlists and plays that refer to them."""

import sqlite3
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from .. import scanner
from ..database import open_engine, reason
from . import index, listening, state
from .rules import (
    ServerState,
    SourceUnavailable,
    changes,
    current_feedback,
    new_plays,
    open_issues,
    plan,
)

# Failures of the environment, which a later attempt may not see again.
SYNC_ERRORS = (ValueError, sqlite3.Error, SQLAlchemyError, OSError)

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
    """Commit everything together, or nothing. If the server is unreadable, only files are synced.

    The outcome is kept in the catalog, also that of a failure.
    """
    try:
        return _sync(database, music, read_server, now, accept_removals)
    except SYNC_ERRORS as exc:
        # Waiting for a copy to finish is no failure.
        error = None if isinstance(exc, scanner.Unsettled) else str(reason(exc))
        with suppress(SQLAlchemyError), open_engine(database, "rw").begin() as db:
            state.record_attempt(db, now, error)
        raise


def _sync(database, music, read_server, now, accept_removals):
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
        state.record_attempt(db, now, unavailable, succeeded=server is not None)
        if server is None:
            return {"files": files, "playlists": {"skipped": unavailable}, "issues": []}
        find_track = index.track_finder(db)
        return {
            "files": files,
            **_sync_playlists(db, server, find_track, now, accept_removals),
            "listening": _sync_listening(db, server, find_track),
        }


def _sync_playlists(db, server, find_track, now, accept_removals):
    indexed = index.load_playlists(db)
    result = plan(server, indexed, find_track, now)
    if not accept_removals:
        _check_removals("playlists", len(result.remove), len(indexed), share=0.25, few=3)
    index.save(db, result)
    issues = open_issues(state.load_issues(db), result, index.load_playlists(db))
    state.save_issues(db, issues, now)
    return {
        "playlists": {
            "saved": [changes(indexed.get(p.id), p) for p in result.save],
            "removed": [p.name for p in result.remove],
            "unchanged": result.unchanged,
        },
        "issues": [asdict(issue) for issue in issues],
    }


def _sync_listening(db, server, find_track):
    plays = new_plays(server, listening.load_plays(db), find_track)
    listening.add_plays(db, plays)
    before = listening.load_feedback(db)
    feedback = current_feedback(server, before, find_track)
    if feedback != before:
        listening.replace_feedback(db, feedback)
    return {
        "new_plays": len(plays),
        "favorites": sum(f.favorite for f in feedback.values()),
        "ratings": sum(f.rating is not None for f in feedback.values()),
    }


def _check_removals(what, removed, total, *, share, few):
    if removed > few and removed > total * share:
        raise TooManyRemovals(
            f"{removed} of {total} {what} are gone. Check the source, or use --accept-removals."
        )
