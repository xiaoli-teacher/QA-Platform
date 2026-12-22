"""Freeze case definitions when a batch is submitted."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061220a008"
down_revision = "b2061217a007"
branch_labels = None
depends_on = None


def upgrade():
    if not context.is_offline_mode() and sa.inspect(op.get_bind()).has_table("batch_case_snapshots"):
        columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("batch_case_snapshots")}
        if not {"batch_id", "cases"} <= columns:
            raise RuntimeError("batch_case_snapshots is missing required columns")
        return
    op.create_table(
        "batch_case_snapshots",
        sa.Column("batch_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("cases", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("batch_case_snapshots")
