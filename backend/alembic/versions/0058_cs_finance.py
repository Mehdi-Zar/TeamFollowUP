"""Customer Success: finances, the billing schedule and the costs (docs/37, ADR 0023).

``cs_billing_lines``: a project's instalments (build or run), each with its
status (todo, invoiced, paid) and its dates. ``cs_expenses``: its external
expenses. ``cs_projects.days_estimated`` / ``days_spent``: the team's time,
valued at the tribe's internal day rate.

Every project that had a price gets one build instalment: the net price (after
the discount), with the billing status it had, planned on its delivery date.

Revision ID: 0058_cs_finance
Revises: 0057_cs_designation_kind
"""
from decimal import Decimal

from alembic import op
import sqlalchemy as sa

revision = "0058_cs_finance"
down_revision = "0057_cs_designation_kind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cs_projects") as b:
        b.add_column(sa.Column("days_estimated", sa.Numeric(8, 2), nullable=True))
        b.add_column(sa.Column("days_spent", sa.Numeric(8, 2), nullable=True))
    op.create_table(
        "cs_billing_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("cs_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="build"),
        sa.Column("label", sa.String(255), nullable=False, server_default=""),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("planned_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="todo"),
        sa.Column("invoiced_on", sa.Date(), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("invoice_ref", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cs_billing_lines_project_id", "cs_billing_lines", ["project_id"])
    op.create_table(
        "cs_expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("cs_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("spent_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cs_expenses_project_id", "cs_expenses", ["project_id"])

    conn = op.get_bind()
    projects = sa.table("cs_projects", sa.column("id", sa.Integer), sa.column("build_amount", sa.Numeric),
                        sa.column("discount_value", sa.Numeric), sa.column("discount_kind", sa.String),
                        sa.column("billing", sa.String), sa.column("planned_delivery", sa.Date),
                        sa.column("actual_delivery", sa.Date))
    lines = sa.table("cs_billing_lines", sa.column("project_id", sa.Integer), sa.column("kind", sa.String),
                     sa.column("label", sa.String), sa.column("amount", sa.Numeric),
                     sa.column("planned_on", sa.Date), sa.column("status", sa.String),
                     sa.column("created_at", sa.DateTime))
    rows = conn.execute(sa.select(projects).where(projects.c.build_amount.isnot(None))).all()
    for r in rows:
        price = Decimal(str(r.build_amount))
        d = Decimal(str(r.discount_value or 0))
        off = price * d / 100 if (r.discount_kind or "pct") == "pct" else d
        net = max(Decimal("0"), price - off).quantize(Decimal("0.01"))
        conn.execute(lines.insert().values(
            project_id=r.id, kind="build", label="Build", amount=net,
            planned_on=r.actual_delivery or r.planned_delivery,
            status=r.billing if r.billing in ("todo", "invoiced", "paid") else "todo",
            created_at=sa.func.now()))


def downgrade() -> None:
    op.drop_index("ix_cs_expenses_project_id", table_name="cs_expenses")
    op.drop_table("cs_expenses")
    op.drop_index("ix_cs_billing_lines_project_id", table_name="cs_billing_lines")
    op.drop_table("cs_billing_lines")
    with op.batch_alter_table("cs_projects") as b:
        b.drop_column("days_spent")
        b.drop_column("days_estimated")
