"""Use KWallet directly so desktop startup order cannot switch credential stores."""
import dbus
from dbus.mainloop import NULL_MAIN_LOOP
from keyring.backends.SecretService import Keyring


class WalletUnavailable(Exception):
    pass


class Wallet:
    app = "Atlas"
    folder = "Atlas Plasma"

    def __init__(self, store):
        self.store = store

    def _open(self):
        # Wallet calls are synchronous on a worker. Do not attach this transient
        # connection to the widget service’s GLib dispatch thread.
        bus = dbus.SessionBus(private=True, mainloop=NULL_MAIN_LOOP)
        # Closing this short-lived connection must not terminate the GLib companion.
        bus.set_exit_on_disconnect(False)
        try:
            proxy = bus.get_object("org.kde.kwalletd6", "/modules/kwalletd6", introspect=False)
            wallet = dbus.Interface(proxy, "org.kde.KWallet")
            handle = wallet.open(wallet.networkWallet(), dbus.Int64(0), self.app)
            if handle < 0:
                raise WalletUnavailable()
            return bus, wallet, handle
        except Exception as exc:
            bus.close()
            raise WalletUnavailable() from exc

    def set_password(self, service, key, secret):
        bus, wallet, handle = self._open()
        try:
            if not wallet.hasFolder(handle, self.folder, self.app):
                if not wallet.createFolder(handle, self.folder, self.app):
                    raise WalletUnavailable()
            if wallet.writePassword(handle, self.folder, key, secret, self.app) != 0:
                raise WalletUnavailable()
            with self.store.db:
                self.store.save("wallet", "kwallet6")
        finally:
            bus.close()

    def get_password(self, service, key):
        bus, wallet, handle = self._open()
        try:
            if wallet.hasEntry(handle, self.folder, key, self.app):
                return str(wallet.readPassword(handle, self.folder, key, self.app))
        finally:
            bus.close()
        if not self.store.read("wallet"):
            # Never fall back to a stale legacy token after a successful move.
            legacy = Keyring()
            secret = legacy.get_password(service, key)
            if secret:
                self.set_password(service, key, secret)
                return secret
        return None

    def delete_password(self, service, key):
        bus, wallet, handle = self._open()
        try:
            if wallet.removeEntry(handle, self.folder, key, self.app) != 0:
                raise WalletUnavailable()
        finally:
            bus.close()
