"""Add regression suites, execution plans and persisted batch steps."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061208a003"
down_revision = "b2061208a002"
branch_labels = None
depends_on = None


def _ensure_table(name, *columns_and_constraints, indexes=()):
    if context.is_offline_mode() or not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns_and_constraints)
    existing = set() if context.is_offline_mode() else {
        index["name"] for index in sa.inspect(op.get_bind()).get_indexes(name)
    }
    for column in indexes:
        index = f"ix_{name}_{column}"
        if index not in existing:
            op.create_index(index, name, [column])


def upgrade():
    _ensure_table(
        "regression_suites",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("case_ids", sa.JSON, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_regression_suite_project_name"),
        indexes=("project_id",),
    )
    _ensure_table(
        "regression_schedule_suites",
        sa.Column("schedule_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("suite_id", sa.Integer, nullable=False),
        indexes=("suite_id",),
    )
    _ensure_table(
        "batch_executions",
        sa.Column("batch_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("case_ids", sa.JSON, nullable=False),
        sa.Column("activity_at", sa.DateTime, nullable=False),
        indexes=("activity_at",),
    )
    _ensure_table(
        "batch_steps",
        sa.Column("batch_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("position", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("result", sa.JSON, nullable=False),
    )


def downgrade():
    for table in ("batch_steps", "batch_executions", "regression_schedule_suites", "regression_suites"):
        op.drop_table(table)
