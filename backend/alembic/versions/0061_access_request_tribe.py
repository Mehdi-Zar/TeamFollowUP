"""The tribe (and squad) a pending account says it belongs to (docs/05).

A new account arrives with no tribe: every tribe leader saw the request and could
let the person into their own tribe. The tribe now comes from the organisation
first (a team line already carrying the person's e-mail), and otherwise from
what the person declares on the waiting screen. Only that tribe's leaders (and
the administrators) see and decide the request.

- ``users.requested_tribe_id`` / ``users.requested_squad_id``: what was declared,
  or what an administrator routed the request to. ``ON DELETE SET NULL``: a
  tribe or squad removed sends the request back to the administrators.

Revision ID: 0061_access_request_tribe
Revises: 0060_jalon_nature_dep
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0061_access_request_tribe"
down_revision = "0060_jalon_nature_dep"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("requested_tribe_id", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("requested_squad_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_users_requested_tribe", "users", "tribes", ["requested_tribe_id"], ["id"],
                          ondelete="SET NULL")
    op.create_foreign_key("fk_users_requested_squad", "users", "squads", ["requested_squad_id"], ["id"],
                          ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_users_requested_squad", "users", type_="foreignkey")
    op.drop_constraint("fk_users_requested_tribe", "users", type_="foreignkey")
    op.drop_column("users", "requested_squad_id")
    op.drop_column("users", "requested_tribe_id")
