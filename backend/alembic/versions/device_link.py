"""Add nullable device metadata without invalidating existing sessions."""
import sqlalchemy as sa
from alembic import op

revision = "device_link"
down_revision = "atlas_foundation"


def upgrade():
    for name, kind in [("device", sa.String(32)), ("connected", sa.DateTime(timezone=True)),
                       ("expires", sa.DateTime(timezone=True)), ("challenge", sa.String(43))]:
        op.add_column("device_sessions", sa.Column(name, kind, nullable=True))


def downgrade():
    for name in ("challenge", "expires", "connected", "device"):
        op.drop_column("device_sessions", name)
