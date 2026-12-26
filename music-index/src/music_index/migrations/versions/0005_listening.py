"""Store plays, favorites and ratings."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "plays",
        sa.Column(
            "track_id",
            sa.Integer(),
            sa.ForeignKey("tracks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("played_at", sa.Text(), primary_key=True),
    )
    op.create_table(
        "track_feedback",
        sa.Column(
            "track_id",
            sa.Integer(),
            sa.ForeignKey("tracks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("song_id", sa.Text(), nullable=False),
        sa.Column("favorite", sa.Integer(), nullable=False),
        sa.Column("favorited_at", sa.Text()),
        sa.Column("rating", sa.Integer()),
        sa.CheckConstraint("favorite IN (0,1)"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5"),
    )


def downgrade():
    op.drop_table("track_feedback")
    op.drop_table("plays")
