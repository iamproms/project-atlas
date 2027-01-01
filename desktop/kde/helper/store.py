"""Local projections. All user actions commit before the network worker runs."""
import json
import re
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo


def new_id():
    return str(uuid4())


def kobo(text):
    match = re.fullmatch(r"([0-9]{1,17})(?:\.([0-9]{1,2}))?", text.strip())
    if not match:
        raise ValueError("Enter naira with up to two decimal places.")
    value = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
    if not 0 < value < 2**63:
        raise ValueError("Enter a positive amount within range.")
    return value


def naira(value):
    return f"₦{value // 100:,}.{value % 100:02d}"


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=3)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox (
                seq INTEGER PRIMARY KEY, operation TEXT NOT NULL UNIQUE,
                target TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL,
                error TEXT, conflict TEXT);
        """)

    def read(self, key, default=None):
        row = self.db.execute("SELECT value FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def save(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value)))

    def bind(self, server, owner):
        identity = [server, owner]
        with self.db:
            if self.read("identity", identity) != identity:
                raise ValueError("This cache belongs to another server or account.")
            self.save("identity", identity)

    def day(self):
        return datetime.now(ZoneInfo(self.read("zone", "Africa/Lagos"))).date().isoformat()

    def queue(self, day, target, data):
        data["operation_id"] = new_id()
        self.db.execute("INSERT INTO outbox(operation,target,day,body) VALUES(?,?,?,?)",
                        (data["operation_id"], target, day, json.dumps(data)))

    def pending(self):
        return self.db.execute("SELECT * FROM outbox ORDER BY seq").fetchall()

    def change(self, day, item_id, state, revision):
        if day != self.day() or state not in ("completed", "unrecorded"):
            raise ValueError("Refresh today's routine.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            items = self.read("routine:" + day, [])
            item = next((i for i in items if i["schedule"]["item_id"] == item_id), None)
            if not item or revision != item["revision"]:
                raise ValueError("Routine changed. Refresh and try again.")
            body = {"expected_revision": revision, "state": state,
                    "completed_at": datetime.now(timezone.utc).isoformat() if state == "completed" else None}
            self.queue(day, f"routine-occurrences/{item_id}/{day}", body)
            item.update(state=state, revision=revision + 1)
            self.save("routine:" + day, items)

    def categories(self):
        names = self.read("categories", ["Food"])
        return {name.casefold(): name for name in names}

    def purchase(self, amount, description, category, account, kind="expense", destination=None, fee=""):
        if kind not in ("expense", "income", "transfer") or (kind != "expense" and not self.read("income_categories")):
            raise ValueError("Sync to enable income and transfers.")
        category, description = category.strip(), description.strip()
        if len(description) > 255:
            raise ValueError("Check the description.")
        now = datetime.now(timezone.utc)
        day = now.astimezone(ZoneInfo(self.read("zone", "Africa/Lagos"))).date().isoformat()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            ids = {a["id"] for a in self.read("accounts", [])}
            if account not in ids:
                raise ValueError("Choose a synced account.")
            data = dict(id=new_id(), account_id=account, amount_kobo=kobo(amount),
                        occurred_at=now.isoformat(), description=description)
            prefix = "" if kind == "expense" else kind + "_"
            if prefix:
                data["type"] = kind
            if kind == "transfer":
                if destination not in ids or destination == account:
                    raise ValueError("Choose a different destination.")
                charge = 0 if not fee.strip() or re.fullmatch(r"0+([.]0{1,2})?", fee.strip()) else kobo(fee)
                data.update(destination_id=destination, fee_kobo=charge)
                self.save("transfer_defaults", [destination, account])
            else:
                if not category or len(category) > 50:
                    raise ValueError("Check the category.")
                names = {n.casefold(): n for n in self.read(prefix + "categories", ["Food"])}
                data["category"] = names.setdefault(category.casefold(), category)
                self.save(prefix + "defaults", [data["category"], account])
                self.save(prefix + "categories", list(names.values()))
            if data["amount_kobo"] + data.get("fee_kobo", 0) >= 2**53:
                raise ValueError("Amount exceeds the supported range.")
            self.queue(day, "finance/transactions" if prefix else "transactions", data)
            amounts = self.read("expenses:" + day, {})
            self.project(amounts, data)
            self.save("expenses:" + day, amounts)

    @staticmethod
    def project(amounts, data):
        spent = data.get("fee_kobo", 0) if "type" in data else data["amount_kobo"]
        if spent:
            amounts[data["id"]] = spent

    def merge(self, day, items, amounts=None):
        # Preserve edits made while the snapshot was in flight.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            pending = [r for r in self.pending() if r["day"] == day]
            local = {i["schedule"]["item_id"]: i for i in self.read("routine:" + day, [])}
            for i, item in enumerate(items):
                key = item["schedule"]["item_id"]
                if key in local and any(r["target"] == f"routine-occurrences/{key}/{day}" for r in pending):
                    items[i] = local[key]
            self.save("routine:" + day, items)
            if amounts is not None:
                for row in pending:
                    if row["target"].endswith("transactions"):
                        data = json.loads(row["body"])
                        self.project(amounts, data)
                self.save("expenses:" + day, amounts)

    def resolve(self, operation, overwrite):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = self.pending()
            first = next((r for r in rows if r["operation"] == operation and r["conflict"]), None)
            if not first:
                raise ValueError("Refresh before resolving this change.")
            target, day = first["target"], first["day"]
            last = next(r for r in reversed(rows) if r["target"] == target)
            server = json.loads(first["conflict"])
            items = self.read("routine:" + day, [])
            item = next(i for i in items if i["schedule"]["item_id"] == target.split("/")[1])
            self.db.execute("DELETE FROM outbox WHERE target=?", (target,))
            if overwrite:
                data = json.loads(last["body"])
                data["expected_revision"] = server["revision"]
                self.queue(day, target, data)
                item.update(state=data["state"], revision=server["revision"] + 1)
            else:
                item.update(server)
            self.save("routine:" + day, items)

    def view(self):
        day = self.day()
        items = self.read("routine:" + day)
        amounts = self.read("expenses:" + day)
        pending = self.pending()
        problems = []
        for row in pending:
            if not row["error"]:
                continue
            label = row["day"] + " · " + row["error"]
            if row["conflict"]:
                key = row["target"].split("/")[1]
                item = next((i for i in self.read("routine:" + row["day"], [])
                             if i["schedule"]["item_id"] == key), None)
                if item:
                    label += " · " + item["schedule"]["name"] + " · device " + item["state"]
                    label += " · server " + json.loads(row["conflict"])["state"]
            else:
                data = json.loads(row["body"])
                if "amount_kobo" in data:
                    label += " · " + naira(data["amount_kobo"])
            problems.append(dict(id=row["operation"], label=label, conflict=bool(row["conflict"])))
        return dict(day=day, items=items or [], cached=items is not None,
                    completed=sum(i["state"] == "completed" for i in items or []),
                    categories=list(self.categories().values()),
                    incomeCategories=self.read("income_categories", []),
                    incomeDefaults=self.read("income_defaults", ["", ""]),
                    transferDefaults=self.read("transfer_defaults", ["", ""]),
                    accounts=self.read("accounts", []), defaults=self.read("defaults", ["Food", ""]),
                    spending=naira(sum(amounts.values())) if amounts is not None else "—",
                    count=len(amounts or {}), pending=len(pending), problems=problems)
