"""Add named project environments and execution target snapshots."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061208a004"
down_revision = "b2061208a003"
branch_labels = None
depends_on = None


def _create(name, *columns, index_column=None, **options):
    offline = context.is_offline_mode()
    if offline or not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **options)
    if index_column:
        index_name = f"ix_{name}_{index_column}"
        existing = set() if offline else {
            index["name"] for index in sa.inspect(op.get_bind()).get_indexes(name)
        }
        if index_name not in existing:
            op.create_index(index_name, name, [index_column])


def upgrade():
    _create(
        "project_environments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("base_url", sa.String(255), nullable=False),
        sa.Column("variables", sa.JSON, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.UniqueConstraint("project_id", "name", name="uq_project_environment_name"),
        index_column="project_id", sqlite_autoincrement=True,
    )
    _create(
        "schedule_environments",
        sa.Column("schedule_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("environment_id", sa.Integer, nullable=False),
        index_column="environment_id",
    )
    _create(
        "batch_targets",
        sa.Column("batch_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("environment_id", sa.Integer, nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("base_url", sa.String(255), nullable=False),
        sa.Column("revision", sa.Integer, nullable=True),
    )


def downgrade():
    for table in ("batch_targets", "schedule_environments", "project_environments"):
        op.drop_table(table)
