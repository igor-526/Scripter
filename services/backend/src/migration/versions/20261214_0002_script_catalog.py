"""Create the script catalog and initialize its snapshot state."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "20261214_0002"
down_revision = "20260710_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scripts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("is_deleted", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("script_file_name", sa.Text, nullable=False, unique=True),
        sa.Column("script_name", sa.Text),
        sa.Column("script_description", sa.Text),
        sa.Column("version", sa.Text, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.CheckConstraint("version ~ '^[1-9][0-9]*$'", name="ck_scripts_version"),
    )
    state = op.create_table(
        "script_catalog_state",
        sa.Column("id", sa.SmallInteger, primary_key=True),
        sa.Column("snapshot_hash", sa.String(64)),
        sa.CheckConstraint("id = 1", name="ck_script_catalog_singleton"),
    )
    op.bulk_insert(state, [{"id": 1, "snapshot_hash": None}])


def downgrade() -> None:
    op.drop_table("script_catalog_state")
    op.drop_table("scripts")
