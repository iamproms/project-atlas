"""Upgrade only empty databases or databases with explicit Alembic history."""
import asyncio
import subprocess
import sys

from sqlalchemy import inspect, text
from app.database import engine


def check_history(connection):
    tables = set(inspect(connection).get_table_names())
    if not tables - {"alembic_version"}:
        return
    if "alembic_version" not in tables or not connection.scalar(
        text("SELECT version_num FROM alembic_version LIMIT 1")
    ):
        raise RuntimeError(
            "Database has tables but no migration history. Inspect a backup and "
            "reconcile the schema before upgrading. No revision was assumed."
        )


async def preflight():
    try:
        async with engine.connect() as connection:
            await connection.run_sync(check_history)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(preflight())
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
