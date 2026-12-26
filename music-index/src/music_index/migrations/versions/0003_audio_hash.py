"""Recognize the same audio after a tag edit."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column("files", sa.Column("audio_hash", sa.Text()))
    op.create_index("files_audio", "files", ["audio_hash"])


def downgrade():
    op.drop_index("files_audio", "files")
    op.drop_column("files", "audio_hash")
