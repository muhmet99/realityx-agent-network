"""Add payroll, inventory valuation, repair parts and message attachments.

The initial revision uses metadata.create_all, so this revision checks for existing
objects to support both fresh databases and databases upgraded from 0001.
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_payroll_inventory_repairs_attachments"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade():
    inspector = _inspector()
    tables = set(inspector.get_table_names())

    if "inventory_items" in tables:
        columns = {column["name"] for column in inspector.get_columns("inventory_items")}
        if "average_unit_cost_toman" not in columns:
            op.add_column(
                "inventory_items",
                sa.Column("average_unit_cost_toman", sa.Integer(), nullable=False, server_default="0"),
            )

    if "employee_compensation" not in tables:
        op.create_table(
            "employee_compensation",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("monthly_base_toman", sa.Integer(), nullable=False),
            sa.Column("fixed_allowance_toman", sa.Integer(), nullable=False),
            sa.Column("overtime_hourly_toman", sa.Integer(), nullable=False),
            sa.Column("late_hourly_deduction_toman", sa.Integer(), nullable=False),
            sa.Column("updated_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "branch_id", name="uq_compensation_user_branch"),
        )
    inspector = _inspector()
    indexes = {index["name"] for index in inspector.get_indexes("employee_compensation")}
    for name, column in (
        ("ix_employee_compensation_user_id", "user_id"),
        ("ix_employee_compensation_branch_id", "branch_id"),
    ):
        if name not in indexes:
            op.create_index(name, "employee_compensation", [column])

    if "payroll_records" not in set(_inspector().get_table_names()):
        op.create_table(
            "payroll_records",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id"), nullable=False),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("monthly_base_toman", sa.Integer(), nullable=False),
            sa.Column("fixed_allowance_toman", sa.Integer(), nullable=False),
            sa.Column("overtime_minutes", sa.Integer(), nullable=False),
            sa.Column("overtime_pay_toman", sa.Integer(), nullable=False),
            sa.Column("late_minutes", sa.Integer(), nullable=False),
            sa.Column("late_deduction_toman", sa.Integer(), nullable=False),
            sa.Column("manual_deduction_toman", sa.Integer(), nullable=False),
            sa.Column("worked_minutes", sa.Integer(), nullable=False),
            sa.Column("scheduled_minutes", sa.Integer(), nullable=False),
            sa.Column("net_payable_toman", sa.Integer(), nullable=False),
            sa.Column("note", sa.String(length=500), nullable=False),
            sa.Column("status", sa.String(length=12), nullable=False),
            sa.Column("payment_method", sa.String(length=12), nullable=True),
            sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("paid_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("user_id", "branch_id", "period", name="uq_payroll_user_branch_period"),
        )
    inspector = _inspector()
    indexes = {index["name"] for index in inspector.get_indexes("payroll_records")}
    for name, column in (
        ("ix_payroll_records_user_id", "user_id"),
        ("ix_payroll_records_branch_id", "branch_id"),
        ("ix_payroll_records_period", "period"),
        ("ix_payroll_records_status", "status"),
    ):
        if name not in indexes:
            op.create_index(name, "payroll_records", [column])

    if "repair_parts" not in set(_inspector().get_table_names()):
        op.create_table(
            "repair_parts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("repair_id", sa.Integer(), sa.ForeignKey("device_repairs.id"), nullable=False),
            sa.Column("inventory_item_id", sa.Integer(), sa.ForeignKey("inventory_items.id"), nullable=False),
            sa.Column("item_name", sa.String(length=120), nullable=False),
            sa.Column("unit", sa.String(length=24), nullable=False),
            sa.Column("quantity", sa.Integer(), nullable=False),
            sa.Column("unit_cost_toman", sa.Integer(), nullable=False),
            sa.Column("total_cost_toman", sa.Integer(), nullable=False),
            sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = _inspector()
    indexes = {index["name"] for index in inspector.get_indexes("repair_parts")}
    for name, column in (
        ("ix_repair_parts_repair_id", "repair_id"),
        ("ix_repair_parts_inventory_item_id", "inventory_item_id"),
    ):
        if name not in indexes:
            op.create_index(name, "repair_parts", [column])

    if "staff_message_attachments" not in set(_inspector().get_table_names()):
        op.create_table(
            "staff_message_attachments",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("message_id", sa.Integer(),
                      sa.ForeignKey("staff_messages.id", ondelete="CASCADE"), nullable=False),
            sa.Column("filename", sa.String(length=180), nullable=False),
            sa.Column("mime_type", sa.String(length=80), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("content", sa.LargeBinary(), nullable=False),
            sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {index["name"] for index in _inspector().get_indexes("staff_message_attachments")}
    if "ix_staff_message_attachments_message_id" not in indexes:
        op.create_index("ix_staff_message_attachments_message_id",
                        "staff_message_attachments", ["message_id"])


def downgrade():
    tables = set(_inspector().get_table_names())
    for table in ("staff_message_attachments", "repair_parts", "payroll_records", "employee_compensation"):
        if table in tables:
            op.drop_table(table)
    if "inventory_items" in tables:
        columns = {column["name"] for column in _inspector().get_columns("inventory_items")}
        if "average_unit_cost_toman" in columns:
            op.drop_column("inventory_items", "average_unit_cost_toman")
