"""Add a unique journal reversal link to make reversals idempotent."""
from alembic import op
import sqlalchemy as sa

revision = "0003_journal_reversal_link"
down_revision = "0002_payroll_inventory_repairs_attachments"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "journal_reversal_links" not in set(inspector.get_table_names()):
        op.create_table(
            "journal_reversal_links",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("original_journal_id", sa.Integer(),
                      sa.ForeignKey("journal_entries.id"), nullable=False),
            sa.Column("reversal_journal_id", sa.Integer(),
                      sa.ForeignKey("journal_entries.id"), nullable=False),
            sa.Column("created_by", sa.String(length=36),
                      sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("original_journal_id", name="uq_journal_reversal_original"),
            sa.UniqueConstraint("reversal_journal_id", name="uq_journal_reversal_entry"),
        )


def downgrade():
    if "journal_reversal_links" in set(sa.inspect(op.get_bind()).get_table_names()):
        op.drop_table("journal_reversal_links")
