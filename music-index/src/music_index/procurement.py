"""Prioritized shopping list: tracks and albums to buy, in the order the owner wants them."""

from sqlalchemy import bindparam, delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError

from .database import many
from .models import Album, Procurement, Track

TARGETS = ("track_id", "album_id")


def items(db):
    """Entries in priority order. Skip entries whose track or album was removed without cascade."""
    rows = db.execute(
        select(Procurement)
        .where(
            or_(
                Procurement.track_id.in_(select(Track.id)),
                Procurement.album_id.in_(select(Album.id)),
            )
        )
        .order_by(Procurement.position, Procurement.id)
    )
    return [dict(r) for r in rows.mappings()]


def add(db, target, value):
    """Append a track or album. Adding an entry that already exists keeps its place."""
    if target not in TARGETS:
        raise ValueError(f"Unknown target {target}")
    last = db.scalar(select(func.max(Procurement.position))) or 0
    try:
        db.execute(
            insert(Procurement)
            .values({target: value, "position": last + 1})
            .on_conflict_do_nothing()
        )
    except IntegrityError as exc:
        raise LookupError(f"Unknown {target} {value}") from exc


def remove(db, entry):
    if not db.execute(delete(Procurement).where(Procurement.id == entry)).rowcount:
        raise LookupError(f"Unknown entry {entry}")


def reorder(db, ids):
    """Set the complete order. Refuse a list that does not name every entry exactly once."""
    current = set(db.scalars(select(Procurement.id)))
    if len(ids) != len(set(ids)) or set(ids) != current:
        raise ValueError("The order must list every entry exactly once")
    many(
        db,
        update(Procurement)
        .where(Procurement.id == bindparam("entry"))
        .values(position=bindparam("place")),
        ({"entry": entry, "place": place} for place, entry in enumerate(ids, 1)),
    )
