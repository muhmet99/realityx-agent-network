"""Create the initial MAHDYAR schema.

This baseline creates all SQLAlchemy tables registered by the application.
Future schema changes must be delivered as new, explicit Alembic revisions.
"""
from alembic import op
from auth import Base
import main  # noqa: F401 - ensure all domain models are registered

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
