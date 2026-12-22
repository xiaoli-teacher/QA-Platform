"""Add reusable case templates and parameter data."""
from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMTEXT

revision = "b2061217a007"
down_revision = "b2061217a006"
branch_labels = None
depends_on = None


def upgrade():
    offline = context.is_offline_mode()
    if offline or not sa.inspect(op.get_bind()).has_table("case_datasets"):
        op.create_table(
            "case_datasets",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("project_id", sa.Integer, nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("template", sa.JSON, nullable=False),
            sa.Column("rows_json", sa.Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False),
            sa.Column("row_count", sa.Integer, nullable=False),
            sa.Column("revision", sa.Integer, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
            sa.UniqueConstraint("project_id", "name", name="uq_case_dataset_project_name"),
        )
    indexes = [] if offline else sa.inspect(op.get_bind()).get_indexes("case_datasets")
    if not any(index["name"] == "ix_case_datasets_project_id" for index in indexes):
        op.create_index("ix_case_datasets_project_id", "case_datasets", ["project_id"])


def downgrade():
    op.drop_table("case_datasets")
