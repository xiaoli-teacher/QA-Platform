"""Add temporary project previews."""
from alembic import op
import sqlalchemy as sa

revision = "b2061208a002"
down_revision = "b2061208a001"
branch_labels = None
depends_on = None


def upgrade():
    from alembic import context

    if not context.is_offline_mode() and sa.inspect(op.get_bind()).has_table("project_shares"):
        return
    op.create_table(
        "project_shares",
        sa.Column("project_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
    )


def downgrade():
    op.drop_table("project_shares")
