"""Customer Success: a bin and a stable identity per project (ADR 0022, docs/38).

``deleted_at`` / ``deleted_by_user_id``: deleting a project now moves it to the
bin, where it stays 30 days before it is purged. ``uid``: an identity that
survives an export and an import, so a project restored from a backup file
replaces itself instead of coming back as a duplicate.

Revision ID: 0056_cs_backup
Revises: 0055_cs_discount
"""
import uuid

from alembic import op
import sqlalchemy as sa

revision = "0056_cs_backup"
down_revision = "0055_cs_discount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cs_projects") as b:
        b.add_column(sa.Column("uid", sa.String(36), nullable=True))
        b.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
    conn = op.get_bind()
    projects = sa.table("cs_projects", sa.column("id", sa.Integer), sa.column("uid", sa.String))
    for (pid,) in conn.execute(sa.select(projects.c.id)).all():
        conn.execute(projects.update().where(projects.c.id == pid).values(uid=str(uuid.uuid4())))
    with op.batch_alter_table("cs_projects") as b:
        b.alter_column("uid", existing_type=sa.String(36), nullable=False)
        b.create_index("ix_cs_projects_uid", ["uid"], unique=True)
        b.create_index("ix_cs_projects_deleted_at", ["deleted_at"])
        b.create_foreign_key("fk_cs_projects_deleted_by", "users", ["deleted_by_user_id"], ["id"],
                             ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("cs_projects") as b:
        b.drop_constraint("fk_cs_projects_deleted_by", type_="foreignkey")
        b.drop_index("ix_cs_projects_deleted_at")
        b.drop_index("ix_cs_projects_uid")
        b.drop_column("deleted_by_user_id")
        b.drop_column("deleted_at")
        b.drop_column("uid")
