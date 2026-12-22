"""Archive deleted cases and index active case pages."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061221a009"
down_revision = "b2061220a008"
branch_labels = None
depends_on = None


def upgrade():
    offline = context.is_offline_mode()
    columns = [] if offline else sa.inspect(op.get_bind()).get_columns("api_cases")
    if not any(column["name"] == "archived" for column in columns):
        op.add_column("api_cases", sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()))
    indexes = [] if offline else sa.inspect(op.get_bind()).get_indexes("api_cases")
    if not any(index["name"] == "ix_api_cases_project_archived_sort" for index in indexes):
        op.create_index("ix_api_cases_project_archived_sort", "api_cases", ["project_id", "archived", "sort", sa.text("id DESC")])


def downgrade():
    op.drop_index("ix_api_cases_project_archived_sort", table_name="api_cases")
    op.drop_column("api_cases", "archived")
