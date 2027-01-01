"""HTTPS transport and bounded reconciliation. Run only in the worker thread."""
from datetime import date, timedelta
import json
from urllib.parse import urlsplit

import requests
from wallet import Wallet, WalletUnavailable


class SessionExpired(Exception):
    pass


def validate_server(server):
    url = urlsplit(server)
    local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
    if not url.hostname or url.username or url.password or url.query or url.fragment or (
        not local and url.scheme != "https"
    ):
        raise ValueError("Use an HTTPS API URL or loopback HTTP for development.")
    return server.rstrip("/")


class Remote:
    def __init__(self, store):
        self.store = store
        self.wallet = Wallet(store)
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.headers["User-Agent"] = "Atlas-Plasma/0.1.3"
        self.tokens = None

    def request(self, method, path, **kwargs):
        response = self.http.request(method, self.server + path, timeout=(4, 12),
                                     allow_redirects=False, **kwargs)
        if response.is_redirect or response.status_code == 401:
            raise SessionExpired()
        response.raise_for_status()
        return response.json()

    def persist(self, tokens):
        self.wallet.set_password("Atlas Plasma", self.key, json.dumps(tokens))
        self.tokens = tokens

    def login(self, server, username, password):
        self.server = validate_server(server)
        tokens = self.request("POST", "/auth/login", data=dict(username=username, password=password))
        user = self.request("GET", "/users/me", headers={"Authorization": "Bearer " + tokens["access_token"]})
        self.store.bind(self.server, user["id"])
        self.key = self.server + "/" + user["id"]
        self.persist(tokens)

    def load(self):
        identity = self.store.read("identity")
        if not identity:
            raise SessionExpired()
        self.server = validate_server(identity[0])
        self.key = self.server + "/" + identity[1]
        try:
            secret = self.wallet.get_password("Atlas Plasma", self.key)
        except Exception as exc:
            raise WalletUnavailable() from exc
        if not secret:
            if self.store.read("wallet"):
                raise SessionExpired()
            raise WalletUnavailable()
        self.tokens = json.loads(secret)

    def call(self, method, path, body=None):
        if not self.tokens:
            self.load()
        def send():
            return self.request(method, "/v2/" + path, json=body,
                                headers={"Authorization": "Bearer " + self.tokens["access_token"]})
        try:
            return send()
        except SessionExpired:
            self.persist(self.request("POST", "/auth/refresh",
                                      json={"refresh_token": self.tokens["refresh_token"]}))
            return send()


def reconcile(store, call):
    blocked = set()
    for row in store.pending():
        target = row["target"]
        if row["error"] or target in blocked:
            if target.startswith("routine-occurrences/"):
                blocked.add(target)
            continue
        try:
            call("POST" if target.endswith("transactions") else "PUT", target, json.loads(row["body"]))
        except requests.HTTPError as exc:
            code = exc.response.status_code
            if code >= 500 or code in (408, 429):
                raise
            conflict = None
            if code == 409 and target.startswith("routine-occurrences/"):
                detail = exc.response.json().get("detail")
                if isinstance(detail, dict) and "revision" in detail and "state" in detail:
                    conflict = json.dumps(detail)
            if target.startswith("routine-occurrences/"):
                blocked.add(target)
            with store.db:
                store.db.execute("UPDATE outbox SET error=?, conflict=? WHERE operation=?",
                                 ("Conflict" if conflict else f"Save rejected ({code})", conflict, row["operation"]))
        else:
            with store.db:
                store.db.execute("DELETE FROM outbox WHERE operation=?", (row["operation"],))

    calendar = call("GET", "calendar")
    accounts = call("GET", "accounts")
    with store.db:
        store.save("zone", calendar["timezone"])
        store.save("accounts", accounts)
        for key, path in (("categories", "transactions"), ("income_categories", "finance/transactions")):
            if key in calendar:
                names = {name.casefold(): name for name in calendar[key]}
                for row in store.pending():
                    if row["target"] == path:
                        name = json.loads(row["body"]).get("category")
                        if name:
                            names.setdefault(name.casefold(), name)
                store.save(key, list(names.values()))
    day = calendar["today"]
    amounts = {}
    offset = 0
    while True:
        batch = call("GET", f"transactions?start_date={day}&end_date={day}&limit=100&offset={offset}")
        amounts.update({r["id"]: r["amount_kobo"] for r in batch if r["type"] == "expense"})
        if len(batch) < 100:
            break
        offset += len(batch)
    store.merge(day, call("GET", "routines?date=" + day)["items"], amounts)
    tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    store.merge(tomorrow, call("GET", "routines?date=" + tomorrow)["items"])
