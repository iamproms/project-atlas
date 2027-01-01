"""Extend existing accounts and link transfer legs without rewriting expenses."""
from alembic import op
import sqlalchemy as sa
from app.finance_schema import account_columns, transfers_table, changes_table

revision = "ledger_21"
down_revision = "device_link"


def upgrade():
    for column in account_columns():
        op.add_column("payment_accounts", column)
    op.add_column("ledger_entries", sa.Column("reversed_by", sa.Uuid))
    metadata = sa.MetaData()
    for name in ("payment_accounts", "ledger_entries"):
        sa.Table(name, metadata, sa.Column("owner", sa.Uuid), sa.Column("id", sa.Uuid))
    transfers_table(metadata).create(op.get_bind())
    changes_table(metadata).create(op.get_bind())
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE ledger_transfers ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE ledger_changes ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON ledger_transfers, ledger_changes FROM PUBLIC")
        op.execute("""
            DO $$ BEGIN
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
                    REVOKE ALL ON ledger_transfers, ledger_changes FROM anon;
                END IF;
                IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
                    REVOKE ALL ON ledger_transfers, ledger_changes FROM authenticated;
                END IF;
            END $$;
        """)


def downgrade():
    raise RuntimeError("Preserve financial history. Restore a verified backup or repair forward.")
