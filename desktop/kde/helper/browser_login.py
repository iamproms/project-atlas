"""Browser approval for the hosted Atlas instance, with a loopback-only callback."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import subprocess
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

WEB = "https://myatlaslog.vercel.app"
API = "https://atlas-api-theta-five.vercel.app"


class Cancelled(Exception):
    pass


class LocalServer(HTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address

    def handle_error(self, request, client_address):
        # Never log callback URLs.
        pass


def launch(url):
    subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def connect(remote, opener=launch):
    verifier = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(32)
    outcome = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            args = parse_qs(url.query)
            if (self.headers.get("Host") != f"127.0.0.1:{port}" or url.path != "/atlas/callback"
                    or args.get("state") != [state]):
                self.send_error(400)
                return
            code = args.get("code", [None])[0]
            message = "Sign-in cancelled."
            if code:
                try:
                    remote.server = API
                    tokens = remote.request("POST", "/v2/devices/exchange",
                                            json={"code": str(UUID(code)), "verifier": verifier})
                    owner = tokens.pop("owner")
                    try:
                        remote.store.bind(API, owner)
                        remote.key = API + "/" + owner
                        remote.persist(tokens)
                    except Exception:
                        remote.request("POST", "/auth/logout", headers={
                            "Authorization": "Bearer " + tokens["access_token"]})
                        raise
                    outcome.append(None)
                    message = "KDE Desktop connected. Return to the Atlas widget."
                except Exception as exc:
                    outcome.append(exc)
                    message = "Could not connect. Check your Atlas account and unlock KDE Wallet, then try again."
            else:
                outcome.append(Cancelled())
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(("<!doctype html><title>Atlas</title><body style='background:#202327;color:white;"
                              "font:18px system-ui;margin:15vh auto;padding:2rem;max-width:28rem'>"
                              "<h1 style='color:#61cbf3'>Atlas</h1>" + message + "</body>").encode())

    with LocalServer(("127.0.0.1", 0), Callback) as server:
        port = server.server_port
        server.timeout = 1
        opener(WEB + "/connect/kde#" + urlencode(dict(port=port, state=state, challenge=challenge)))
        deadline = time.monotonic() + 180
        while not outcome and time.monotonic() < deadline:
            server.handle_request()
        if not outcome:
            raise TimeoutError
        if outcome[0]:
            raise outcome[0]
