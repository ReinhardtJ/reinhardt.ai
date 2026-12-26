"""Keep the outcome of the last sync and its open issues in the catalog."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from ..database import many
from ..models import SyncIssue, SyncState
from .playlists import Issue

STALE_AFTER = timedelta(hours=1)


def status(db, now: datetime) -> dict:
    state = db.execute(select(SyncState.attempted_at, SyncState.succeeded_at, SyncState.error))
    row = state.mappings().first() or dict.fromkeys(("attempted_at", "succeeded_at", "error"))
    issues = db.execute(select(SyncIssue.__table__).order_by(SyncIssue.playlist, SyncIssue.id))
    return {
        **row,
        "stale": not row["succeeded_at"]
        or now - datetime.fromisoformat(row["succeeded_at"]) > STALE_AFTER,
        "issues": [dict(issue) for issue in issues.mappings()],
    }


def record_attempt(db, now: datetime, error: str | None = None, *, succeeded=False):
    values = {"attempted_at": _utc(now), "error": error}
    if succeeded:
        values["succeeded_at"] = _utc(now)
    db.execute(
        insert(SyncState)
        .values(id=1, **values)
        .on_conflict_do_update(index_elements=[SyncState.id], set_=values)
    )


def load_issues(db) -> list[Issue]:
    return list(_issue_ids(db))


def save_issues(db, issues: list[Issue], now: datetime):
    """Known issues keep their ID and date."""
    known = _issue_ids(db)
    for issue, key in known.items():
        if issue not in issues:
            db.execute(delete(SyncIssue).where(SyncIssue.id == key))
    many(
        db,
        insert(SyncIssue),
        (
            {**vars(issue), "since": _utc(now)}
            for issue in dict.fromkeys(issues)
            if issue not in known
        ),
    )


def dismiss(db, issue_id: int):
    """Only losses can be dismissed. An unknown file would be reported again by the next sync."""
    removed = db.execute(
        delete(SyncIssue).where(SyncIssue.id == issue_id, SyncIssue.kind == "lost_on_server")
    )
    if not removed.rowcount:
        raise LookupError(f"No dismissible issue {issue_id}")


def _issue_ids(db):
    return {
        Issue(r.kind, r.playlist_id, r.playlist, r.title, r.track_id, r.path): r.id
        for r in db.execute(select(SyncIssue.__table__).order_by(SyncIssue.id))
    }


def _utc(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
