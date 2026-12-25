"""Run each call in its own transaction, like the CLI and the web app do."""

from collections.abc import Iterator

from music_index.database import open_engine, upgrade


def open_catalog(path, *, create=False):
    upgrade(path, create=create)
    return open_engine(path, "rw")


def run(engine, function, *args, **kwargs):
    with engine.begin() as db:
        result = function(db, *args, **kwargs)
        return list(result) if isinstance(result, Iterator) else result


def sql(engine, statement):
    with engine.begin() as db:
        result = db.exec_driver_sql(statement)
        return result.all() if result.returns_rows else None
