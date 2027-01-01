import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import requests

from store import Store, kobo
from sync import reconcile, validate_server, SessionExpired


def routine(revision=0, state="unrecorded"):
    return dict(schedule=dict(item_id="walk", name="Walk"), state=state, revision=revision)


class Capture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "cache"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.db.close())
        self.day = self.store.day()
        with self.store.db:
            self.store.save("accounts", [{"id": "cash", "name": "Cash"}])
        self.store.merge(self.day, [routine()], {})

    def test_ledger_queue(self):
        with self.store.db:
            self.store.save("accounts", [{"id": "kuda"}, {"id": "opay"}])
            self.store.save("income_categories", ["Gift"])
        self.store.purchase("7000", "", "gift", "kuda", "income")
        self.store.purchase("3000", "", "", "kuda", "transfer", "opay", "10")
        with self.assertRaises(ValueError):
            self.store.purchase("3000", "", "", "kuda", "transfer", "kuda")
        self.store.merge(self.day, [], {})
        self.assertEqual(self.store.view()["spending"], "₦10.00")
        income, transfer = self.store.pending()
        self.assertEqual(json.loads(income["body"])["category"], "Gift")
        self.assertNotIn("category", json.loads(transfer["body"]))

    def test_offline_category(self):
        self.store.purchase("50", "", " Books ", "cash")
        self.store.purchase("50", "", "books", "cash")
        self.assertEqual(self.store.view()["categories"], ["Food", "Books"])
        self.assertEqual(self.store.view()["defaults"][0], "Books")

    def test_restart_and_retry(self):
        self.store.change(self.day, "walk", "completed", 0)
        self.store.change(self.day, "walk", "unrecorded", 1)
        self.store.purchase("1500.05", "Lunch", "Food", "cash")
        before = [r["operation"] for r in self.store.pending()]
        self.store.db.close()
        self.store = Store(self.path)
        self.assertEqual(self.store.view()["pending"], 3)
        self.assertEqual(self.store.view()["spending"], "₦1,500.05")
        for err in [requests.Timeout(), SessionExpired()]:
            with self.assertRaises(type(err)):
                reconcile(self.store, Mock(side_effect=err))
            self.assertEqual([r["operation"] for r in self.store.pending()], before)
        self.assertEqual(self.store.view()["items"][0]["revision"], 2)

    def test_merge_during_upload(self):
        self.store.purchase("0.29", "", "Food", "cash")
        self.store.change(self.day, "walk", "completed", 0)
        identifier = json.loads(self.store.pending()[0]["body"])["id"]
        self.store.merge(self.day, [routine()], {identifier: 29, "other": 100})
        view = self.store.view()
        self.assertEqual(view["completed"], 1)
        self.assertEqual(view["spending"], "₦1.29")
        self.assertEqual(view["count"], 2)

    def conflict(self):
        self.store.change(self.day, "walk", "completed", 0)
        self.store.purchase("2", "", "Food", "cash")
        sent = []
        def server(method, path, data=None):
            if method == "PUT":
                response = Mock(status_code=409)
                response.json.return_value = {"detail": {"revision": 4, "state": "missed"}}
                raise requests.HTTPError(response=response)
            if method == "POST":
                sent.append(data)
            elif path == "calendar":
                return {"today": self.day, "timezone": "Africa/Lagos"}
            elif path == "accounts":
                return []
            elif path.startswith("transactions?"):
                return [dict(sent[0], type="expense")]
            else:
                return {"items": [routine(4, "missed")]}
        reconcile(self.store, server)
        view = self.store.view()
        self.assertEqual(view["pending"], 1)
        self.assertEqual(view["spending"], "₦2.00")
        self.assertIn("server missed", view["problems"][0]["label"])
        return view["problems"][0]["id"]

    def test_conflict_overwrite(self):
        operation = self.conflict()
        self.store.resolve(operation, True)
        row = self.store.pending()[0]
        self.assertNotEqual(row["operation"], operation)
        self.assertEqual(json.loads(row["body"])["expected_revision"], 4)

    def test_conflict_accept(self):
        self.store.resolve(self.conflict(), False)
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.view()["items"][0]["state"], "missed")

    def test_validation_and_binding(self):
        self.store.bind("https://example.com", "owner")
        with self.assertRaises(ValueError):
            self.store.bind("https://example.com", "other")
        for value in ["-1", "0.0001", "0", "1e5", "92233720368547758.08"]:
            with self.assertRaises(ValueError):
                kobo(value)
        for address in ["http://remote.test", "https://a:b@localhost", "file:///tmp"]:
            with self.assertRaises(ValueError):
                validate_server(address)
        with self.assertRaises(ValueError):
            self.store.change("2000-01-01", "walk", "completed", 0)
        with self.assertRaises(ValueError):
            self.store.purchase("100", "", "Food", "other")
        self.assertEqual(self.store.pending(), [])
