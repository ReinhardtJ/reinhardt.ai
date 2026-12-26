"""Remember the last sync and what it could not decide."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "sync_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attempted_at", sa.Text(), nullable=False),
        sa.Column("succeeded_at", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint("id=1"),
    )
    op.create_table(
        "sync_issues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("playlist_id", sa.Text(), nullable=False),
        sa.Column("playlist", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("track_id", sa.Integer(), sa.ForeignKey("tracks.id", ondelete="SET NULL")),
        sa.Column("path", sa.Text()),
        sa.Column("since", sa.Text(), nullable=False),
        sa.CheckConstraint("kind IN ('unknown_file','lost_on_server')"),
    )


def downgrade():
    op.drop_table("sync_issues")
    op.drop_table("sync_state")
