"""Add project QA assistant tables."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061208a001"
down_revision = "471fbee1359d"
branch_labels = None
depends_on = None


def ensure_table(name, *columns):
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        if inspector.has_table(name):
            existing = {column["name"] for column in inspector.get_columns(name)}
            missing = {column.name for column in columns} - existing
            if missing:
                raise RuntimeError(f"{name} is missing columns: {', '.join(sorted(missing))}")
            return
    op.create_table(name, *columns)


def ensure_index(name, table, column):
    if not context.is_offline_mode():
        indexes = sa.inspect(op.get_bind()).get_indexes(table)
        if any(index["name"] == name and index["column_names"] == [column] for index in indexes):
            return
    op.create_index(name, table, [column])


def upgrade():
    ensure_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    ensure_table(
        "test_skills",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("task", sa.String(32), nullable=False),
        sa.Column("instructions", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
    )
    ensure_table(
        "ai_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, nullable=False),
        sa.Column("owner_id", sa.Integer, nullable=False),
        sa.Column("parent_id", sa.Integer, nullable=True),
        sa.Column("task", sa.String(32), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("context", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    ensure_table(
        "doc_generation_contexts",
        sa.Column("import_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("context", sa.JSON, nullable=False),
    )
    for table in ("knowledge_documents", "test_skills", "ai_runs"):
        ensure_index(f"ix_{table}_project_id", table, "project_id")
    ensure_index("ix_ai_runs_owner_id", "ai_runs", "owner_id")


def downgrade():
    for table in ("doc_generation_contexts", "ai_runs", "test_skills", "knowledge_documents"):
        op.drop_table(table)
