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
