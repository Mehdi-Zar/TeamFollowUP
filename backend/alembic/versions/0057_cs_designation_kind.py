"""Customer Success: a designation is a CS leader or a CS contributor (docs/37).

``cs_leaders.kind``: ``leader`` (runs Customer Success in the tribe, as before)
or ``editor`` (a CS contributor: creates, updates and deletes every project of
the tribe, without the settings or the designations). Existing rows are leaders.

Revision ID: 0057_cs_designation_kind
Revises: 0056_cs_backup
"""
from alembic import op
import sqlalchemy as sa

revision = "0057_cs_designation_kind"
down_revision = "0056_cs_backup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cs_leaders") as b:
        b.add_column(sa.Column("kind", sa.String(16), nullable=False, server_default="leader"))


def downgrade() -> None:
    with op.batch_alter_table("cs_leaders") as b:
        b.drop_column("kind")
