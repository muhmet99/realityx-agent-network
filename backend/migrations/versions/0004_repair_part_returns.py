"""Add audit records for unused repair part returns."""
from alembic import op
import sqlalchemy as sa

revision = "0004_repair_part_returns"
down_revision = "0003_journal_reversal_link"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "repair_parts" in set(inspector.get_table_names()):
        columns = {column["name"] for column in inspector.get_columns("repair_parts")}
        if "returned_quantity" not in columns:
            op.add_column("repair_parts", sa.Column("returned_quantity", sa.Integer(), nullable=False, server_default="0"))
    if "repair_part_returns" not in set(inspector.get_table_names()):
        op.create_table(
            "repair_part_returns",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("repair_part_id", sa.Integer(),
                      sa.ForeignKey("repair_parts.id"), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_cost_toman", sa.Integer(), nullable=False),
            sa.Column("total_cost_toman", sa.Integer(), nullable=False),
            sa.Column("returned_by", sa.String(length=36),
                      sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_repair_part_returns_repair_part_id",
                        "repair_part_returns", ["repair_part_id"])


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "repair_part_returns" in tables:
        op.drop_table("repair_part_returns")
    if "repair_parts" in tables:
        columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("repair_parts")}
        if "returned_quantity" in columns:
            op.drop_column("repair_parts", "returned_quantity")
