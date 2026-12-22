"""Link replay batches to their source runs."""
from alembic import context, op
import sqlalchemy as sa

revision = "b2061208a005"
down_revision = "b2061208a004"
branch_labels = None
depends_on = None


def upgrade():
    offline = context.is_offline_mode()
    if offline or not sa.inspect(op.get_bind()).has_table("batch_replays"):
        op.create_table(
            "batch_replays",
            sa.Column("batch_id", sa.Integer, primary_key=True, autoincrement=False),
            sa.Column("source_batch_id", sa.Integer, nullable=False),
        )
    existing = set() if offline else {
        index["name"] for index in sa.inspect(op.get_bind()).get_indexes("batch_replays")
    }
    if "ix_batch_replays_source_batch_id" not in existing:
        op.create_index("ix_batch_replays_source_batch_id", "batch_replays", ["source_batch_id"])


def downgrade():
    op.drop_table("batch_replays")
