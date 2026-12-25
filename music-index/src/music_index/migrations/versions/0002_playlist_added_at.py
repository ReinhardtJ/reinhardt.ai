"""Store when a track was added to a playlist."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("playlist_entries", sa.Column("added_at", sa.Text()))


def downgrade():
    op.drop_column("playlist_entries", "added_at")
