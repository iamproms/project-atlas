"""Additive schema shared with the frozen ledger_21 migration."""
import sqlalchemy as sa


def account_columns():
    return (
        sa.Column("classification", sa.String(8), nullable=False, server_default="spending"),
        sa.Column("group_name", sa.String(100)),
        sa.Column("archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("opening_day", sa.Date),
        sa.Column("opening_kobo", sa.BigInteger),
        sa.Column("revision", sa.Integer, nullable=False, server_default="1"),
    )


def transfers_table(metadata):
    return sa.Table("ledger_transfers", metadata,
        sa.Column("owner", sa.Uuid, primary_key=True),
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("destination_id", sa.Uuid, nullable=False),
        sa.Column("fee_id", sa.Uuid),
        sa.UniqueConstraint("owner", "fee_id"),
        sa.ForeignKeyConstraint(["owner", "id"], ["ledger_entries.owner", "ledger_entries.id"]),
        sa.ForeignKeyConstraint(["owner", "destination_id"], ["payment_accounts.owner", "payment_accounts.id"]),
        sa.ForeignKeyConstraint(["owner", "fee_id"], ["ledger_entries.owner", "ledger_entries.id"]))


def changes_table(metadata):
    return sa.Table("ledger_changes", metadata,
        sa.Column("owner", sa.Uuid, primary_key=True),
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("entry_id", sa.Uuid, nullable=False),
        sa.Column("replacement_id", sa.Uuid),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("changed_at", sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(["owner", "entry_id"], ["ledger_entries.owner", "ledger_entries.id"]),
        sa.ForeignKeyConstraint(["owner", "replacement_id"], ["ledger_entries.owner", "ledger_entries.id"]))
