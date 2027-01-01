import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4


class Migration(unittest.TestCase):
    def test_upgrade_preserves_legacy_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.db"
            env = dict(os.environ, DATABASE_URL=f"sqlite+aiosqlite:///{path}")

            def upgrade(target):
                subprocess.run([sys.executable, "-c", """
import asyncio
import uvloop
from alembic.config import main
asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
main()
""", "upgrade", target], env=env, check=True, timeout=30)

            upgrade("4a31fef328bf")
            owner, habit = uuid4().hex, uuid4().hex
            with sqlite3.connect(path) as db:
                db.execute("INSERT INTO users VALUES (?, 'a@example.com','test','A',CURRENT_TIMESTAMP,NULL)", (owner,))
                db.execute("INSERT INTO habits VALUES (?,?,'Gym',NULL,1,CURRENT_TIMESTAMP,'medium')", (habit, owner))
                db.execute("INSERT INTO habit_logs VALUES (?,?,?,'2026-05-13',1)", (uuid4().hex, habit, owner))
                db.execute("INSERT INTO expenses VALUES (?,?,'2026-05-13',12.34,'Food','Lunch',CURRENT_TIMESTAMP,'NGN')",
                           (uuid4().hex, owner))
                db.execute("INSERT INTO budgets VALUES (?,?,'Food',100,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)",
                           (uuid4().hex, owner))
                db.commit()
                def snapshot():
                    return [db.execute(f"SELECT * FROM {name}").fetchall()
                            for name in ("users", "habits", "habit_logs", "expenses")]
                before = snapshot()
                upgrade("update_projects_todos")
                upgrade("device_link")
                account, entry, receipt = [uuid4().hex for _ in range(3)]
                db.execute("INSERT INTO payment_accounts VALUES (?, ?, 'Cash')", (owner, account))
                db.execute("INSERT INTO ledger_entries VALUES (?, ?, ?, 200001, 'NGN', 'expense', 'Food', 'Lunch', "
                           "'2026-03-01T12:00:00Z','2026-03-01',1)", (owner, entry, account))
                db.execute("INSERT INTO mutation_receipts VALUES (?, ?, '{}', '{}')", (owner, receipt))
                db.execute("INSERT INTO device_sessions(owner,id,nonce) VALUES (?, ?, ?)", (owner, uuid4().hex, uuid4().hex))
                db.commit()
                preserved = {name: db.execute(f"SELECT * FROM {name}").fetchall() for name in
                             ("ledger_entries", "payment_accounts", "device_sessions", "mutation_receipts")}
                upgrade("head")
                for name, original in preserved.items():
                    rows = db.execute(f"SELECT * FROM {name}").fetchall()
                    self.assertEqual([row[:len(original[0])] for row in rows], original)
                self.assertEqual(db.execute("SELECT opening_kobo, classification FROM payment_accounts").fetchone(),
                                 (None, "spending"))
                self.assertEqual(snapshot(), before)
                from app.models import Base
                for table in Base.metadata.sorted_tables:
                    columns = {row[1] for row in db.execute(f"PRAGMA table_info({table.name})")}
                    self.assertEqual(columns, set(table.columns.keys()), table.name)
                self.assertEqual(db.execute("SELECT amount, period FROM budgets").fetchone(), (100, "MONTHLY"))
                self.assertEqual(db.execute("SELECT count(*) FROM ledger_entries").fetchone(), (1,))
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            db.close()

    def test_preflight_refuses_unknown_schema(self):
        from sqlalchemy import create_engine
        from fix_migration import check_history
        with create_engine("sqlite://").begin() as conn:
            check_history(conn)
            conn.exec_driver_sql("CREATE TABLE users (id TEXT)")
            with self.assertRaises(RuntimeError):
                check_history(conn)
            conn.exec_driver_sql("CREATE TABLE alembic_version (version_num TEXT)")
            with self.assertRaises(RuntimeError):
                check_history(conn)
            conn.exec_driver_sql("INSERT INTO alembic_version VALUES ('update_projects_todos')")
            check_history(conn)
