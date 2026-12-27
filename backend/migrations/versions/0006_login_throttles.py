"""Persist failed login counters and temporary lockouts."""
from alembic import op
import sqlalchemy as sa

revision = "0006_login_throttles"
down_revision = "0005_idempotency_records"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "login_throttles" not in tables:
        op.create_table(
            "login_throttles",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade():
    if "login_throttles" in set(sa.inspect(op.get_bind()).get_table_names()):
        op.drop_table("login_throttles")
