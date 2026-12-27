"""Add atomic idempotency receipts for retriable staff messages."""
from alembic import op
import sqlalchemy as sa

revision = "0005_idempotency_records"
down_revision = "0004_repair_part_returns"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "idempotency_records" not in tables:
        op.create_table(
            "idempotency_records",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(length=36),
                      sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("idempotency_key", sa.String(length=36), nullable=False),
            sa.Column("request_hash", sa.String(length=64), nullable=False),
            sa.Column("route", sa.String(length=120), nullable=False),
            sa.Column("response_json", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "idempotency_key",
                                name="uq_idempotency_user_key"),
        )
        op.create_index("ix_idempotency_records_user_id",
                        "idempotency_records", ["user_id"])


def downgrade():
    if "idempotency_records" in set(sa.inspect(op.get_bind()).get_table_names()):
        op.drop_table("idempotency_records")
