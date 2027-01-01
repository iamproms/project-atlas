"""Keep routine ordering independent of scheduled revisions."""
from alembic import op
import sqlalchemy as sa

revision = "routine_order"
down_revision = "ledger_21"


def upgrade():
    op.create_table("routine_orders",
        sa.Column("owner", sa.Uuid, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("section", sa.String(16), primary_key=True),
        sa.Column("effective", sa.Date, primary_key=True),
        sa.Column("positions", sa.JSON, nullable=False))
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE routine_orders ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON routine_orders FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                    REVOKE ALL ON routine_orders FROM {role};
                END IF;
            END $$;""")


def downgrade():
    op.drop_table("routine_orders")
