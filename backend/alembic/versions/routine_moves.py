"""Date section moves without changing earlier days or future revisions."""
from alembic import op
import sqlalchemy as sa

revision = "routine_moves"
down_revision = "routine_order"


def upgrade():
    op.create_table("routine_moves",
        sa.Column("owner", sa.Uuid, primary_key=True),
        sa.Column("item_id", sa.Uuid, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("effective", sa.Date, primary_key=True),
        sa.Column("section", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(["owner", "item_id", "revision"],
            ["routine_schedules.owner", "routine_schedules.item_id", "routine_schedules.revision"]))
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE routine_moves ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON routine_moves FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = '{role}') THEN
                    REVOKE ALL ON routine_moves FROM {role};
                END IF;
            END $$;""")


def downgrade():
    op.drop_table("routine_moves")
