"""Index project ownership checks."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061222a011"
down_revision = "b2061221a010"
branch_labels = None
depends_on = None


def upgrade():
    indexes = [] if context.is_offline_mode() else sa.inspect(op.get_bind()).get_indexes("projects")
    if not any(index["name"] == "ix_projects_owner_id" for index in indexes):
        op.create_index("ix_projects_owner_id", "projects", ["owner_id"])


def downgrade():
    op.drop_index("ix_projects_owner_id", table_name="projects")
