"""Require approval for existing and newly registered accounts."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061221a010"
down_revision = "b2061221a009"
branch_labels = None
depends_on = None


def upgrade():
    offline = context.is_offline_mode()
    existing = set() if offline else {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    columns = [
        sa.Column("is_admin", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("approval_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("session_version", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reviewed_by", sa.Integer, nullable=True),
        sa.Column("reviewed_at", sa.DateTime, nullable=True),
        sa.Column("review_note", sa.String(256), nullable=False, server_default=""),
    ]
    for column in columns:
        if column.name not in existing:
            op.add_column("users", column)
    indexes = [] if offline else sa.inspect(op.get_bind()).get_indexes("users")
    if not any(index["name"] == "ix_users_approval_status" for index in indexes):
        op.create_index("ix_users_approval_status", "users", ["approval_status"])


def downgrade():
    op.drop_index("ix_users_approval_status", table_name="users")
    for name in ("review_note", "reviewed_at", "reviewed_by", "session_version", "approval_status", "is_admin"):
        op.drop_column("users", name)
