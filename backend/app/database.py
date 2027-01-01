import os
import ssl
from pathlib import Path
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from dotenv import load_dotenv

load_dotenv()

# Detect Railway environment and ensure data directory exists for persistence
DATA_DIR = "/app/data"
if not os.path.exists(DATA_DIR) and os.access("/app", os.W_OK):
    try:
        os.makedirs(DATA_DIR)
    except:
        DATA_DIR = "."
else:
    DATA_DIR = "."

DEFAULT_DB = f"sqlite+aiosqlite:///{DATA_DIR}/atlas.db"


def database_url(value, *, vercel):
    url = make_url((value or "").strip() or DEFAULT_DB)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+asyncpg")
    if vercel and url.drivername != "postgresql+asyncpg":
        raise RuntimeError("Set a PostgreSQL DATABASE_URL on Vercel.")
    if url.drivername == "postgresql+asyncpg":
        # asyncpg accepts ssl as a keyword argument, not libpq's sslmode.
        if "sslmode" in url.query:
            url = url.difference_update_query(["sslmode"]).update_query_dict(
                {"ssl": url.query["sslmode"]}
            )
        if (url.host or "").endswith(".pooler.supabase.com"):
            if url.port != 5432:
                raise ValueError("Use the Supabase session pooler on port 5432 for asyncpg.")
            url = url.update_query_dict({"ssl": "verify-full"})
    return url


def connect_args(url):
    if url.get_backend_name() == "sqlite":
        return {"check_same_thread": False}
    if (url.host or "").endswith(".pooler.supabase.com"):
        # https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt
        return {"ssl": ssl.create_default_context(cafile=Path(__file__).with_name("supabase-ca.crt"))}
    return {}


ON_VERCEL = os.getenv("VERCEL") == "1"
DATABASE_URL = database_url(os.getenv("DATABASE_URL"), vercel=ON_VERCEL)
engine = create_async_engine(
    DATABASE_URL,
    echo=False, hide_parameters=True,
    connect_args=connect_args(DATABASE_URL),
    **({"poolclass": NullPool} if ON_VERCEL else {}),
)

SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

class Base(DeclarativeBase):
    pass

async def get_db():
    async with SessionLocal() as session:
        yield session
