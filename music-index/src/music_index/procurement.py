"""Prioritized shopping list: tracks and albums to buy, in the order the owner wants them."""

import sqlite3

TARGETS = ("track_id", "album_id")


def items(db):
    """Entries in priority order. Skip entries whose track or album was removed without cascade."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='procurement'").fetchone():
        return []
    return [
        dict(r)
        for r in db.execute(
            """SELECT id, track_id, album_id, position, added_at FROM procurement
               WHERE track_id IN (SELECT id FROM tracks) OR album_id IN (SELECT id FROM albums)
               ORDER BY position, id"""
        )
    ]


def add(db, target, value):
    """Append a track or album. Adding an entry that already exists keeps its place."""
    if target not in TARGETS:
        raise ValueError(f"Unknown target {target}")
    try:
        db.execute(
            f"""INSERT INTO procurement({target}, position)
                SELECT ?, coalesce(max(position), 0) + 1 FROM procurement WHERE true
                ON CONFLICT DO NOTHING""",
            (value,),
        )
    except sqlite3.IntegrityError as exc:
        raise LookupError(f"Unknown {target} {value}") from exc


def remove(db, entry):
    if not db.execute("DELETE FROM procurement WHERE id=?", (entry,)).rowcount:
        raise LookupError(f"Unknown entry {entry}")


def reorder(db, ids):
    """Set the complete order. Refuse a list that does not name every entry exactly once."""
    current = {r[0] for r in db.execute("SELECT id FROM procurement")}
    if len(ids) != len(set(ids)) or set(ids) != current:
        raise ValueError("The order must list every entry exactly once")
    db.executemany(
        "UPDATE procurement SET position=? WHERE id=?", [(i, e) for i, e in enumerate(ids, 1)]
    )
