"""A jalon's nature (technical or functional) and dependencies on other jalons
(docs/42, ADR 0027).

- ``roadmap_items.nature``: 'tech' or 'func'. Left NULL on every existing jalon,
  read "to qualify": the squad picks it at the next edit. Nothing is guessed.
- ``roadmap_dependencies.jalon_id``: the jalon waited on, for the new kind
  'jalon'. ``ON DELETE SET NULL`` is only a safety net: the application turns the
  dependency into text before deleting the jalon it points to.

Revision ID: 0060_jalon_nature_dep
Revises: 0059_initiative_tag_otd_jalon
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0060_jalon_nature_dep"
down_revision = "0059_initiative_tag_otd_jalon"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("roadmap_items", sa.Column("nature", sa.String(4), nullable=True))
    op.add_column("roadmap_dependencies", sa.Column("jalon_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_roadmap_dep_jalon", "roadmap_dependencies", "roadmap_items",
                          ["jalon_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_roadmap_dependencies_jalon_id", "roadmap_dependencies", ["jalon_id"])


def downgrade() -> None:
    # A 'jalon' dependency has no place in the former model: keep it as text.
    op.execute("""
        UPDATE roadmap_dependencies d SET kind = 'text',
               text = COALESCE((SELECT r.title FROM roadmap_items r WHERE r.id = d.jalon_id), 'Jalon')
         WHERE d.kind = 'jalon'
    """)
    op.drop_index("ix_roadmap_dependencies_jalon_id", table_name="roadmap_dependencies")
    op.drop_constraint("fk_roadmap_dep_jalon", "roadmap_dependencies", type_="foreignkey")
    op.drop_column("roadmap_dependencies", "jalon_id")
    op.drop_column("roadmap_items", "nature")
