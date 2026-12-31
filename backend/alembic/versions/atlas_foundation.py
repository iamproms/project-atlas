"""Add capture and session tables without rewriting legacy records."""
from alembic import op
import sqlalchemy as sa
from app.foundation_schema import define

revision = "atlas_foundation"
down_revision = "update_projects_todos"


def upgrade():
    complete_legacy_tables()
    metadata = sa.MetaData()
    sa.Table("users", metadata, sa.Column("id", sa.Uuid, primary_key=True))
    for table in define(metadata):
        table.create(op.get_bind())


def downgrade():
    raise RuntimeError("Restore the pre-upgrade backup to avoid deleting capture history.")


def complete_legacy_tables():
    # Some installations used create_all and already have these tables.
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("resources"):
        op.create_table("resources",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("title", sa.String(255), nullable=False, index=True),
            sa.Column("type", sa.String(50), nullable=False),
            sa.Column("status", sa.String(50), nullable=False),
            sa.Column("current_progress", sa.Integer, nullable=False),
            sa.Column("total_progress", sa.Integer, nullable=False),
            sa.Column("units", sa.String(20), nullable=False),
            sa.Column("link", sa.String(500)),
            sa.Column("cover_image", sa.String(500)),
            sa.Column("notes", sa.Text),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False))
    if not inspector.has_table("vision_items"):
        op.create_table("vision_items",
            sa.Column("id", sa.Uuid, primary_key=True),
            sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("type", sa.String(50), nullable=False),
            sa.Column("content", sa.Text, nullable=False),
            sa.Column("section", sa.String(50), nullable=False),
            sa.Column("target_date", sa.Date),
            sa.Column("is_achieved", sa.Boolean, nullable=False),
            sa.Column("order", sa.Integer, nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False))
    if "resource_id" not in {c["name"] for c in inspector.get_columns("learning_sessions")}:
        with op.batch_alter_table("learning_sessions") as batch:
            batch.add_column(sa.Column("resource_id", sa.Uuid))
            batch.create_foreign_key("fk_learning_resource", "resources", ["resource_id"], ["id"])
