"""Load and save plays, favorites and ratings in the catalog. The caller owns the transaction."""

from sqlalchemy import delete, insert, select

from ..database import many
from ..models import Play, TrackFeedback
from .rules import Feedback


def load_plays(db) -> set[tuple[int, str]]:
    return {(r.track_id, r.played_at) for r in db.execute(select(Play.track_id, Play.played_at))}


def add_plays(db, plays: set[tuple[int, str]]):
    many(db, insert(Play), ({"track_id": t, "played_at": at} for t, at in sorted(plays)))


def load_feedback(db) -> dict[int, Feedback]:
    return {
        r.track_id: Feedback(r.song_id, bool(r.favorite), r.favorited_at, r.rating)
        for r in db.execute(select(TrackFeedback.__table__))
    }


def replace_feedback(db, feedback: dict[int, Feedback]):
    db.execute(delete(TrackFeedback))
    many(
        db,
        insert(TrackFeedback),
        ({"track_id": track_id, **vars(item)} for track_id, item in feedback.items()),
    )
