"""Alembic environment. `database.upgrade` passes a connection, the alembic command does not.

Revisions are written by hand: SQLite reflection misses expression indexes and foreign key
actions, so autogenerate would report differences that do not exist.
"""

from alembic import context

from music_index.database import database_path, open_engine


def run(connection):
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


if (given := context.config.attributes.get("connection")) is not None:
    run(given)
else:
    with open_engine(database_path(), "rw", foreign_keys=False).begin() as own:
        run(own)
