#!/usr/bin/python3
"""Atlas Plasma companion. Session D-Bus exposes local capture only."""
import getpass
import json
import os
from pathlib import Path
import sys
from threading import Thread

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
import requests

from store import Store
from sync import Remote, SessionExpired, reconcile

NAME = "org.atlas.Capture"
ROOT = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "atlas-capture"
PATH = ROOT / "capture.db"


class Companion(dbus.service.Object):
    def __init__(self, bus, store):
        super().__init__(bus, "/Capture")
        self.store = store
        self.state = "Starting"
        self.busy = self.again = False
        self.delay = 15
        self.timer = None
        self.start()

    def start(self):
        if self.busy:
            self.again = True
        else:
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = None
            self.busy = True
            self.state = "Syncing"
            Thread(target=self.worker, daemon=True).start()
        return False

    def worker(self):
        store = Store(PATH)
        try:
            reconcile(store, Remote(store).call)
            state = "Up to date"
        except SessionExpired:
            state = "Sign in with the Atlas helper"
        except requests.RequestException:
            state = "Offline · retrying"
        except Exception:
            state = "Check wallet or API settings"
        finally:
            store.db.close()
        GLib.idle_add(self.finished, state)

    def finished(self, state):
        self.busy = False
        self.state = state
        if self.again:
            self.again = False
            return self.start()
        interval = 900
        if state == "Offline · retrying":
            interval = self.delay
            self.delay = min(900, self.delay * 2)
        else:
            self.delay = 15
        def wake():
            self.timer = None
            return self.start()
        self.timer = GLib.timeout_add_seconds(interval, wake)
        return False

    @dbus.service.method(NAME, in_signature="s", out_signature="s")
    def Capture(self, message):
        error = ""
        try:
            data = json.loads(message)
            command = data["command"]
            if command == "change":
                self.store.change(data["day"], data["id"], data["state"], data["revision"])
            elif command == "expense":
                self.store.purchase(data["amount"], data["description"], data["category"], data["account"])
            elif command in ("server", "device"):
                self.store.resolve(data["operation"], command == "device")
            elif command == "retry":
                with self.store.db:
                    self.store.db.execute("UPDATE outbox SET error=NULL WHERE operation=? AND conflict IS NULL",
                                          (data["operation"],))
            elif command not in ("sync", "view"):
                raise ValueError("Unknown action.")
            if command != "view":
                self.start()
        except ValueError as exc:
            error = str(exc) if type(exc) is ValueError else "Invalid request."
        except Exception:
            error = "Could not save. Check local storage."
        return json.dumps(dict(self.store.view(), status=self.state, busy=self.busy, error=error))


def main():
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = Store(PATH)
    args = sys.argv[1:]
    if not args:
        DBusGMainLoop(set_as_default=True)
        name = dbus.service.BusName(NAME, bus=dbus.SessionBus(), do_not_queue=True)
        companion = Companion(name, store)
        GLib.MainLoop().run()
    elif len(args) == 2 and args[0] == "login":
        remote = Remote(store)
        remote.login(args[1], input("Email or username: "), getpass.getpass())
        print("Signed in. Restart the companion or select Sync.")
    elif args == ["logout"]:
        if store.pending():
            raise ValueError("Pending changes remain. Resolve them before signing out.")
        remote = Remote(store)
        remote.load()
        try:
            remote.request("POST", "/auth/logout", headers={
                "Authorization": "Bearer " + remote.tokens["access_token"]})
        except (SessionExpired, requests.RequestException):
            print("Remote revocation unconfirmed.")
        remote.wallet.delete_password("Atlas Plasma", remote.key)
        print("Credentials removed. Local history remains on this device.")
    else:
        raise ValueError("Usage: atlas.py [login API_URL | logout]")


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    except Exception:
        sys.exit("Atlas could not start or authenticate. Check the API and Secret Service wallet.")
