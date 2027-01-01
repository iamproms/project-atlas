import unittest

from app.database import connect_args, database_url
from check_supabase import session_url


class DatabaseConfig(unittest.TestCase):
    def test_check_accepts_dashboard_uri_before_adding_tls(self):
        uri = "postgresql://postgres.example:[YOUR-PASSWORD]@aws-1-eu-west-1.pooler.supabase.com:5432/postgres"
        self.assertEqual(session_url(uri).query["ssl"], "verify-full")
        with self.assertRaises(ValueError):
            session_url(uri + "?host=example.org")

    def test_session_pooler(self):
        url = database_url(
            "postgresql://postgres.example:p%40ss%25@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require",
            vercel=True,
        )
        self.assertEqual(url.drivername, "postgresql+asyncpg")
        self.assertEqual(url.password, "p@ss%")
        self.assertEqual(dict(url.query), {"ssl": "verify-full"})
        self.assertTrue(connect_args(url)["ssl"].check_hostname)

    def test_vercel_requires_postgres(self):
        for value in (None, " ", "sqlite+aiosqlite:///atlas.db"):
            with self.assertRaises(RuntimeError):
                database_url(value, vercel=True)

    def test_reject_transaction_pooler(self):
        with self.assertRaisesRegex(ValueError, "session pooler"):
            database_url("postgres://example.pooler.supabase.com:6543/postgres", vercel=True)
