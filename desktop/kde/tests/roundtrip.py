"""Use a disposable API and an in-memory substitute for Secret Service."""
import os
from pathlib import Path
import tempfile
from unittest.mock import Mock

import requests
from store import Store, new_id
from sync import Remote, reconcile

url = "http://127.0.0.1:8017"
email = "plasma@example.com"
password = new_id()
response = requests.post(url + "/auth/register", timeout=5,
                         headers={"setup-key": os.environ["OWNER_SETUP_KEY"]},
                         json=dict(email=email, full_name="Test", password=password))
response.raise_for_status()

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "atlas.db"
    store = Store(path)
    wallet = Mock()
    remote = Remote(store)
    remote.wallet = wallet
    remote.login(url, email, password)
    account = new_id()
    remote.call("POST", "accounts", dict(id=account, operation_id=new_id(), name="Cash"))
    items = [new_id(), new_id()]
    for item, section in zip(items, ["morning", "evening"]):
        remote.call("POST", "routine-items", dict(operation_id=new_id(), item_id=item, name="Brush",
                    expected_revision=0, effective=store.day(), section=section, weekdays=list(range(1, 8))))
    reconcile(store, remote.call)
    assert len(store.view()["items"]) == 2
    for item in items:
        store.change(store.day(), item, "completed", 0)
    store.purchase("1500.05", "", "Lunch", account)
    store.db.close()

    store = Store(path)
    assert store.view()["pending"] == 3
    assert store.view()["completed"] == 2
    wallet.get_password.return_value = wallet.set_password.call_args.args[2]
    remote = Remote(store)
    remote.wallet = wallet
    remote.load()
    remote.tokens["access_token"] = "expired"

    def lose_response(method, target, body=None):
        result = remote.call(method, target, body)
        if method == "POST":
            raise requests.Timeout()
        return result

    try:
        reconcile(store, lose_response)
    except requests.Timeout:
        pass
    assert store.view()["pending"] == 1
    reconcile(store, remote.call)
    assert store.view()["pending"] == 0
    assert store.view()["spending"] == "₦1,500.05"
    assert store.view()["count"] == 1
    assert store.view()["completed"] == 2
    assert wallet.set_password.call_count == 2
    destination = new_id()
    remote.call("POST", "accounts", dict(id=destination, operation_id=new_id(), name="OPay"))
    reconcile(store, remote.call)
    store.purchase("7000", "", "Gift", account, "income")
    store.purchase("3000", "", "", account, "transfer", destination, "10")
    reconcile(store, remote.call)
    assert store.view()["pending"] == 0
    assert store.view()["spending"] == "₦1,510.05"
    store.change(store.day(), items[0], "unrecorded", 1)
    remote.call("PUT", f"routine-occurrences/{items[0]}/{store.day()}",
                dict(operation_id=new_id(), expected_revision=1, state="missed"))
    reconcile(store, remote.call)
    problem, = store.view()["problems"]
    assert problem["conflict"]
    store.resolve(problem["id"], True)
    reconcile(store, remote.call)
    assert store.view()["items"][0]["state"] == "unrecorded"
    assert store.view()["pending"] == 0
    store.db.close()
    print("Restart, refresh, lost response, reconciliation and conflict passed")
