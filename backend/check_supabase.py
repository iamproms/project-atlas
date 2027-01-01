"""Read-only by default. Use --initialize for a fresh database. Run from a terminal with the backend environment."""
import argparse
import asyncio
from pathlib import Path
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from getpass import GetPassWarning, getpass
import sys
import warnings

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import create_async_engine

from app.database import connect_args, database_url


def session_url(uri):
    # Validate user input before database_url adds the required TLS parameters.
    raw = make_url(uri.strip())
    if raw.query or not raw.username or not (raw.host or "").endswith(".pooler.supabase.com"):
        raise ValueError
    return database_url(uri, vercel=True)


async def check(url):
    engine = create_async_engine(url, connect_args={**connect_args(url), "timeout": 15})
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            return await connection.scalar(text(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
            ))
    finally:
        await engine.dispose()


def migrate(connection):
    connection.execute(text("SET LOCAL search_path TO public"))
    if connection.scalar(text(
        "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace"
    )):
        raise ValueError("Public schema is not empty")
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
    revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
    if revision != ScriptDirectory.from_config(config).get_current_head():
        raise RuntimeError("Unexpected migration revision")
    # Atlas clients only access these tables through the backend.
    connection.execute(text("""
        DO $$
        DECLARE t record;
        BEGIN
            FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
                EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
                EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC, anon, authenticated', t.tablename);
            END LOOP;
        END $$;
    """))
    return revision


async def initialize(url):
    engine = create_async_engine(url, connect_args={**connect_args(url), "timeout": 15})
    try:
        async with engine.begin() as connection:
            return await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize", action="store_true", help="Create Atlas tables in an empty public schema")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        sys.exit("Run this check in an interactive terminal.")
    warnings.simplefilter("error", category=GetPassWarning)
    uri = getpass("Paste the unchanged Supabase session pooler URI (hidden): ")
    try:
        url = session_url(uri)
    except (ArgumentError, ValueError):
        sys.exit("Copy the Session pooler URI on port 5432 without extra parameters.")
    password = getpass("Database password (hidden): ")
    if not password:
        sys.exit("No password entered.")
    try:
        url = url.set(password=password)
        count = asyncio.run(check(url))
    except Exception as error:
        sys.exit(f"Connection failed ({type(error).__name__}). No migration was run.")
    print(f"Connected securely. Public tables and views: {count}. No changes made.")

    if args.initialize:
        if count:
            sys.exit("Stopped. Public schema is not empty.")
        print(f"Target {url.username} on {url.host}/{url.database}")
        if input("Type CREATE to initialize Atlas tables: ") != "CREATE":
            sys.exit("Cancelled.")
        try:
            revision = asyncio.run(initialize(url))
        except Exception as error:
            sys.exit(f"Initialization failed ({type(error).__name__}). Check schema before retrying.")
        print(f"Atlas initialized at revision {revision}.")
