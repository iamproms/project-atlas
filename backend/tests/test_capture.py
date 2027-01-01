"""Run in a dedicated process with python -m unittest discover -s tests."""
from datetime import datetime, timedelta
import os
import secrets
import unittest
from uuid import uuid4

os.environ.update(DATABASE_URL="sqlite+aiosqlite:///:memory:", SECRET_KEY=secrets.token_hex(32),
                  OWNER_SETUP_KEY=secrets.token_hex(32), ATLAS_TIMEZONE="Africa/Lagos")

from fastapi.testclient import TestClient
from app.main import app
from app.routers.capture import ZONE


def uid():
    return str(uuid4())


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app, backend_options={"use_uvloop": True})
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    def login(self):
        email = uid() + "@example.com"
        os.environ["OWNER_EMAIL"] = email
        data = dict(email=email, password=uid(), full_name="Test")
        result = self.client.post("/auth/register", json=data,
                                  headers={"setup-key": os.environ["OWNER_SETUP_KEY"]})
        self.assertEqual(result.status_code, 201, result.text)
        return self.client.post("/auth/login", data=dict(username=email, password=data["password"])).json()

    def setUp(self):
        self.tokens = self.login()
        self.headers = {"Authorization": "Bearer " + self.tokens["access_token"]}
        self.day = datetime.now(ZONE).date()

    def test_routine_order(self):
        def post(path, body, code=200):
            response = self.client.post("/v2/" + path, headers=self.headers, json=body)
            self.assertEqual(response.status_code, code, response.text)
            return response.json()

        a, b, c = uid(), uid(), uid()
        for key, due, section in [(a, "06:00", "morning"), (b, None, "morning"), (c, None, "anytime")]:
            data = dict(operation_id=uid(), item_id=key, name=key, expected_revision=0,
                        effective=str(self.day), section=section, weekdays=list(range(1, 8)), due=due)
            post("routine-items", data)
        tomorrow = self.day + timedelta(days=1)
        post("routine-items", dict(data, item_id=b, operation_id=uid(), section="morning",
                                   effective=str(tomorrow), expected_revision=1, name="Later edit"))
        change = dict(operation_id=uid(), section="morning", expected=[a,b], positions=[b,a])
        post("routine-order", change)
        post("routine-order", change)
        post("routine-order", dict(change, operation_id=uid()), 409)
        post("routine-order", dict(change, operation_id=uid(), expected=[b,a], positions=[b,c]), 422)
        for day in (self.day, tomorrow):
            result = self.client.get(f"/v2/routines?date={day}", headers=self.headers).json()
            self.assertEqual([r["schedule"]["item_id"] for r in result["items"]], [b,a,c])
        self.assertEqual(result["items"][0]["schedule"]["name"], "Later edit")

        path = f"/v2/routine-occurrences/{b}/{self.day}"
        self.assertEqual(self.client.put(path, headers=self.headers, json=dict(
            operation_id=uid(), state="completed", expected_revision=0)).status_code, 200)
        move = dict(operation_id=uid(), item_id=b, revision=1, source="morning",
                    destination="anytime", expected=[c], index=1)
        post("routine-move", move)
        post("routine-move", move)
        post("routine-move", dict(move, operation_id=uid()), 409)
        def today(day):
            return self.client.get(f"/v2/routines?date={day}", headers=self.headers).json()["items"]
        self.assertEqual([r["schedule"]["item_id"] for r in today(self.day)], [a,c,b])
        self.assertEqual(today(self.day)[2]["state"], "completed")
        post("routine-move", dict(move, operation_id=uid(), source="anytime",
                                  destination="evening", expected=[], index=0))
        self.assertEqual(today(self.day)[1]["schedule"]["section"], "evening")
        self.assertEqual(today(tomorrow)[1]["schedule"]["section"], "morning")

    def test_desktop_connection(self):
        from hashlib import sha256
        from base64 import urlsafe_b64encode
        c = self.client
        path = "/v2/devices"
        verifier = secrets.token_urlsafe(32)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        body = dict(challenge=challenge)
        self.assertEqual(c.post(path + "/approve", json=body).status_code, 401)
        code = c.post(path + "/approve", json=body, headers=self.headers).json()["code"]
        self.assertEqual(len(c.get(path, headers=self.headers).json()), 1)
        exchange = path + "/exchange"
        self.assertEqual(c.post(exchange, json=dict(code=code, verifier="x"*43)).status_code, 400)
        data = dict(code=code, verifier=verifier)
        tokens = c.post(exchange, json=data).json()
        kde = {"Authorization": "Bearer " + tokens["access_token"]}
        self.assertEqual(c.post(exchange, json=data).status_code, 400)
        self.assertEqual(c.get("/v2/accounts", headers=kde).status_code, 200)
        rows = c.get(path, headers=self.headers).json()
        self.assertEqual(len(rows), 2)
        linked = next(r for r in rows if not r["current"])
        self.assertEqual(linked["device"], "KDE Desktop")
        target = path + "/" + linked["id"]
        other = {"Authorization": "Bearer " + self.login()["access_token"]}
        self.assertEqual(len(c.get(path, headers=other).json()), 1)
        c.delete(target, headers=other)
        self.assertEqual(c.get("/v2/accounts", headers=kde).status_code, 200)
        self.assertEqual(c.delete(target, headers=kde).status_code, 400)
        self.assertEqual(c.delete(target, headers=self.headers).status_code, 200)
        self.assertEqual(c.get("/v2/accounts", headers=kde).status_code, 401)
        self.assertEqual(c.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code, 401)
        self.assertEqual(c.get("/v2/accounts", headers=self.headers).status_code, 200)

    def test_sessions(self):
        c = self.client
        refresh = dict(refresh_token=self.tokens["refresh_token"])
        self.assertEqual(c.get("/v2/accounts", headers={
            "Authorization": "Bearer " + refresh["refresh_token"]}).status_code, 401)
        self.assertEqual(c.post("/auth/refresh", json=refresh).status_code, 200)
        self.assertEqual(c.post("/auth/refresh", json=refresh).status_code, 401)
        self.assertEqual(c.post("/auth/logout", headers=self.headers).status_code, 200)
        self.assertEqual(c.get("/v2/accounts", headers=self.headers).status_code, 401)
        self.assertEqual(c.post("/uploads/").status_code, 404)

    def test_routines(self):
        c = self.client
        body = dict(operation_id=uid(), item_id=uid(), name="Morning", expected_revision=0,
                    section="morning", weekdays=[self.day.isoweekday()], effective=str(self.day))
        self.assertEqual(c.post("/v2/routine-items", headers=self.headers, json=body).status_code, 200)
        path = f"/v2/routine-occurrences/{body['item_id']}/{self.day}"
        change = dict(operation_id=uid(), expected_revision=0, state="completed")
        first = c.put(path, headers=self.headers, json=change)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(c.put(path, headers=self.headers, json=change).json(), first.json())
        change.update(operation_id=uid(), state="unrecorded")
        stale = c.put(path, headers=self.headers, json=change)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["detail"]["state"], "completed")
        change.update(expected_revision=1)
        self.assertEqual(c.put(path, headers=self.headers, json=change).json()["revision"], 2)
        tomorrow = self.day + timedelta(days=1)
        body.update(operation_id=uid(), effective=str(tomorrow), expected_revision=1, retired=True)
        self.assertEqual(c.post("/v2/routine-items", headers=self.headers, json=body).status_code, 200)
        self.assertEqual(c.get(f"/v2/routines?date={self.day}", headers=self.headers).json()[
            "items"][0]["state"], "unrecorded")
        self.assertEqual(c.get(f"/v2/routines?date={tomorrow}", headers=self.headers).json()["items"], [])

    def account(self, name, classification="spending", **kwargs):
        data = dict(operation_id=uid(), id=uid(), name=name, classification=classification,
                    expected_revision=0, opening_kobo=0, opening_day="2026-01-01")
        data.update(kwargs)
        res = self.client.post("/v2/finance/accounts", headers=self.headers, json=data)
        self.assertEqual(res.status_code, 200, res.text)
        return data["id"]

    def movement(self, account, kind, amount, code=200, **extra):
        data = dict(operation_id=uid(), id=uid(), type=kind, account_id=account,
                    amount_kobo=amount, occurred_at="2026-02-01T23:30:00Z")
        data.update(extra)
        res = self.client.post("/v2/finance/transactions", headers=self.headers, json=data)
        self.assertEqual(res.status_code, code, res.text)
        return res.json()

    def test_ledger(self):
        kuda = self.account("Kuda")
        opay = self.account("OPay")
        reserve = self.account("Wema", "savings")
        period = "?start_date=2026-02-02&end_date=2026-02-02"
        def get(path):
            return self.client.get("/v2/" + path + period, headers=self.headers).json()
        self.movement(kuda, "income", 700000, category="gifts")
        params = dict(destination_id=opay, fee_kobo=1000, id=uid(), operation_id=uid())
        transfer = self.movement(kuda, "transfer", 300000, **params)
        self.assertEqual(transfer, self.movement(kuda, "transfer", 300000, **params))
        self.movement(kuda, "transfer", 300001, 409, **params)
        self.movement(opay, "expense", 200000, category="food")
        self.movement(kuda, "transfer", 100000, destination_id=reserve)
        snap = get("finance/summary")
        self.assertEqual(snap["income_kobo"], 700000)
        self.assertEqual(snap["spending_kobo"], 201000)
        self.assertEqual(snap["savings_kobo"], 100000)
        self.assertEqual(snap["available_kobo"], 399000)
        self.assertEqual(snap["total_kobo"], 499000)
        self.assertEqual({r["name"]: r["balance_kobo"] for r in snap["accounts"]},
                         {"Kuda": 299000, "OPay": 100000, "Wema": 100000})
        self.assertEqual(get("reports/finance")["by_category_kobo"], {"Bank charges":1000,"Food":200000})
        self.assertEqual(len(get("transactions")), 2)
        history = get("finance/transactions")
        self.assertEqual(len(history), 4)
        self.assertEqual(next(r for r in history if r["id"] == params["id"])["fee_kobo"], 1000)
        period = "?start_date=2026-02-03&end_date=2026-02-03"
        self.assertEqual(get("finance/summary")["prior_kobo"], 499000)
        self.assertEqual(get("finance/summary")["net_kobo"], 0)

    def test_ledger_boundaries(self):
        from uuid import UUID, uuid5
        source = self.account("Cash", opening_kobo=500)
        dest = self.account("Rent", "savings", group_name="PiggyVest")
        for value in [True, -1, 0, 1.1, "2", 2**53]:
            self.movement(source, "income", value, 422, category="Salary")
        self.movement(source, "transfer", 50, 422, destination_id=source)
        self.movement(source, "expense", 50, 422, category="Food", fee_kobo=2)
        self.movement(source, "transfer", 50, 404, destination_id=uid())
        self.movement(source, "income", 10, 409, category="Salary", occurred_at="2025-01-01T00:00:00Z")
        tid = uid()
        # Force the fee insert to fail after the principal has been inserted.
        self.movement(source, "income", 1, category="Tips", id=str(uuid5(UUID(tid), "atlas-transfer-fee")))
        self.movement(source, "transfer", 100, 409, id=tid, fee_kobo=50, destination_id=dest)
        url = "/v2/finance/summary?start_date=2026-01-01&end_date=2026-03-01"
        snap = self.client.get(url, headers=self.headers).json()
        self.assertEqual(snap["total_kobo"], 501)
        self.assertEqual(snap["openings_kobo"], 500)
        self.assertEqual(snap["income_kobo"], 1)
        self.assertIn("Tips", snap["income_categories"])
        old = self.headers
        self.headers = {"Authorization": "Bearer " + self.login()["access_token"]}
        self.assertEqual(self.client.get(url, headers=self.headers).json()["accounts"], [])
        foreign = self.account("Kuda")
        self.headers = old
        self.movement(source, "transfer", 1, 404, destination_id=foreign)

    def test_reconcile_and_correct(self):
        key = self.account("Kuda")
        other = self.account("Wema")
        posting = self.movement(key, "transfer", 100, fee_kobo=2, destination_id=other)
        def write(path, data):
            return self.client.post("/v2/finance/" + path, headers=self.headers, json=data)
        def read():
            return self.client.get(f"/v2/finance/summary?start_date={self.day}&end_date={self.day}",
                                   headers=self.headers).json()
        adjustment = dict(operation_id=uid(), id=uid(), account_id=key, expected_kobo=0,
                          actual_kobo=100, reason="Checked bank statement")
        self.assertEqual(write("reconcile", adjustment).status_code, 409)
        adjustment["expected_kobo"] = -102
        for _ in range(2):
            self.assertEqual(write("reconcile", adjustment).json()["adjustment_kobo"], 202)
        self.assertEqual(read()["adjustments_kobo"], 202)
        self.assertEqual(read()["total_kobo"], 200)
        self.assertEqual(read()["net_kobo"], 0)
        reversal = dict(operation_id=uid(), id=posting["fee_id"], expected_revision=1, reason="Wrong account")
        self.assertEqual(write("correct", reversal).status_code, 409)
        reversal["id"] = posting["id"]
        reversal["replacement"] = dict(id=uid(), operation_id=uid(), type="expense", category="Food",
            account_id=uid(), amount_kobo=10, occurred_at="2026-02-01T23:30:00Z")
        self.assertEqual(write("correct", reversal).status_code, 404)
        self.assertEqual(read()["total_kobo"], 200)
        reversal["replacement"]["account_id"] = key
        for _ in range(2):
            self.assertEqual(write("correct", reversal).status_code, 200)
        self.assertEqual(read()["total_kobo"], 192)
        self.assertEqual(write("correct", dict(reversal, operation_id=uid())).status_code, 409)
        report = self.client.get("/v2/reports/finance?start_date=2026-02-02&end_date=2026-02-02",
                                 headers=self.headers).json()
        self.assertEqual(report["total_kobo"], 10)
        export = self.client.get("/v2/export", headers=self.headers).json()
        self.assertEqual(len(export["ledger_changes"]), 1)
        self.assertEqual(sum(bool(r["reversed_by"]) for r in export["ledger_entries"]), 2)

    def test_unconfirmed_and_archive(self):
        key = self.account("Cash", opening_day=None, opening_kobo=None)
        url = "/v2/finance/summary?start_date=2026-01-01&end_date=2026-03-01"
        self.assertIsNone(self.client.get(url, headers=self.headers).json()["total_kobo"])
        def update(rev, **changes):
            data = dict(name="Notes", classification="spending", id=key,
                        operation_id=uid(), expected_revision=rev, **changes)
            return self.client.post("/v2/finance/accounts", headers=self.headers, json=data).status_code
        self.assertEqual(update(1, archived=True), 409)
        opening = dict(opening_day="2026-01-01", opening_kobo=0)
        self.assertEqual(update(1, **opening), 200)
        self.assertEqual(update(1, **opening), 409)
        self.assertEqual(update(2, archived=True, **opening), 200)
        self.assertEqual(self.client.get("/v2/accounts", headers=self.headers).json(), [])
        self.movement(key, "income", 1, 409, category="Gifts")
        self.assertEqual(update(3, **opening), 200)
        self.movement(key, "income", 1, category="Gifts")
        self.assertEqual(update(4, archived=True, **opening), 409)

    def test_expense(self):
        c = self.client
        account = dict(id=uid(), name="OPay", operation_id=uid())
        self.assertEqual(c.post("/v2/accounts", headers=self.headers, json=account).status_code, 200)
        expense = dict(id=uid(), account_id=account["id"], amount_kobo=150000, category="Lunch",
                       occurred_at="2026-03-01T23:30:00Z", operation_id=uid())
        path = "/v2/transactions"
        first = c.post(path, headers=self.headers, json=expense)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["day"], "2026-03-02")
        for operation in [expense["operation_id"], uid()]:
            expense.update(operation_id=operation)
            self.assertEqual(c.post(path, headers=self.headers, json=expense).json(), first.json())
        other = {"Authorization": "Bearer " + self.login()["access_token"]}
        self.assertEqual(c.post(path, headers=other, json=expense).status_code, 404)
        query = path + "?start_date=2026-03-02&end_date=2026-03-02"
        self.assertEqual(c.get(query, headers=self.headers).json(), [first.json()])
        self.assertEqual(c.get(query, headers=other).json(), [])
        report = c.get(query.replace("transactions", "reports/finance"), headers=self.headers).json()
        self.assertEqual(report["total_kobo"], 150000)
        def categories(headers):
            return c.get("/v2/calendar", headers=headers).json()["categories"]
        self.assertIn("Transport", categories(self.headers))
        self.assertIn("Lunch", categories(self.headers))
        self.assertNotIn("Lunch", categories(other))
        again = c.post(path, headers=self.headers, json=dict(expense, operation_id=uid(), id=uid(), category=" lunch "))
        self.assertEqual(again.json()["category"], "Lunch")
        self.assertEqual(categories(self.headers).count("Lunch"), 1)
        for amount in [0, -1, 1.1, True, "100"]:
            self.assertEqual(c.post(path, headers=self.headers,
                                   json=dict(expense, amount_kobo=amount)).status_code, 422)

    def test_reports_and_export(self):
        c = self.client
        tomorrow = self.day + timedelta(days=1)
        interval = f"?start_date={self.day}&end_date={tomorrow}"
        for name in ["Morning", "Evening"]:
            body = dict(operation_id=uid(), item_id=uid(), name=name, expected_revision=0,
                        section=name.lower(), weekdays=list(range(1, 8)), effective=str(self.day))
            self.assertEqual(c.post("/v2/routine-items", headers=self.headers, json=body).status_code, 200)
        path = f"/v2/routine-occurrences/{body['item_id']}/{self.day}"
        c.put(path, headers=self.headers, json=dict(operation_id=uid(), expected_revision=0, state="missed"))
        report = c.get("/v2/reports/habits" + interval, headers=self.headers).json()
        self.assertEqual(report["totals"], dict(scheduled=2, completed=0, missed=1, unrecorded=1))
        self.assertEqual(len(report["days"]), 1)
        export = c.get("/v2/export", headers=self.headers).json()
        self.assertEqual(len(export["routine_schedules"]), 2)
        self.assertNotIn("device_sessions", export)
        self.assertEqual(c.get("/v2/export").status_code, 401)

    def test_auth_boundaries(self):
        from app import auth
        from unittest.mock import patch
        import re
        c = self.client
        user = c.get("/users/me", headers=self.headers).json()
        expired = auth.create_access_token({"sub": user["id"], "sid": uid()}, timedelta(minutes=-1))
        for token in ["bad", expired]:
            self.assertEqual(c.get("/v2/accounts", headers={"Authorization": "Bearer " + token}).status_code, 401)
        with patch("app.main.resend.Emails.send") as send:
            c.post("/auth/forgot-password", json={"email": user["email"]})
            html = send.call_args.args[0]["html"]
        token = re.search(r"eyJ[\w.-]+", html).group()
        self.assertEqual(c.get("/v2/accounts", headers={"Authorization": "Bearer " + token}).status_code, 401)
        reset = dict(token=token, new_password=uid())
        self.assertEqual(c.post("/auth/reset-password", json=reset).status_code, 200)
        self.assertEqual(c.post("/auth/reset-password", json=reset).status_code, 400)
        self.assertEqual(c.get("/v2/accounts", headers=self.headers).status_code, 401)
