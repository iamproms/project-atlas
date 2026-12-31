"""Frozen table definitions for the atlas_foundation migration."""
import sqlalchemy as sa


def define(metadata):
    def table(name, *columns):
        return sa.Table(name, metadata,
                        sa.Column("owner", sa.Uuid, sa.ForeignKey("users.id"), primary_key=True),
                        *columns)

    def key(name="id"):
        return sa.Column(name, sa.Uuid, primary_key=True)

    def field(name, kind):
        return sa.Column(name, kind, nullable=False)

    sessions = table("device_sessions", key(), field("nonce", sa.Uuid))
    receipts = table("mutation_receipts", key(), field("request", sa.JSON), field("result", sa.JSON))
    schedules = table("routine_schedules", key("item_id"),
                      sa.Column("revision", sa.Integer, primary_key=True),
                      field("effective", sa.Date), field("rule", sa.JSON),
                      sa.UniqueConstraint("owner", "item_id", "effective"))
    occurrences = table("routine_occurrences", key("item_id"),
                        sa.Column("day", sa.Date, primary_key=True),
                        field("state", sa.String(12)), field("revision", sa.Integer),
                        field("recorded_at", sa.String(40)), sa.Column("completed_at", sa.String(40)),
                        sa.CheckConstraint("state IN ('completed','missed','unrecorded')"))
    accounts = table("payment_accounts", key(), field("name", sa.String(100)),
                     sa.UniqueConstraint("owner", "name"))
    ledger = table("ledger_entries", key(), field("account_id", sa.Uuid),
                   field("amount_kobo", sa.BigInteger), field("currency", sa.String(3)),
                   field("type", sa.String(12)), field("category", sa.String(50)),
                   field("description", sa.String(255)), field("occurred_at", sa.String(40)),
                   field("day", sa.Date), field("revision", sa.Integer),
                   sa.CheckConstraint("amount_kobo > 0"),
                   sa.ForeignKeyConstraint(["owner", "account_id"],
                                           ["payment_accounts.owner", "payment_accounts.id"]))
    return sessions, receipts, schedules, occurrences, accounts, ledger
