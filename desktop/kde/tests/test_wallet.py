import unittest
from unittest.mock import Mock, patch

from wallet import Wallet, WalletUnavailable


class WalletTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.read.return_value = None
        self.wallet = Wallet(self.store)
        self.native = Mock()
        self.wallet._open = Mock(return_value=(Mock(), self.native, 1))
        self.native.hasEntry.return_value = False
        self.native.writePassword.return_value = 0
        self.store.db = unittest.mock.MagicMock()

    @patch("wallet.Keyring")
    def test_migrate_once(self, old):
        old.return_value.get_password.return_value = "old"
        self.assertEqual(self.wallet.get_password("Atlas Plasma", "test"), "old")
        self.store.save.assert_called_once_with("wallet", "kwallet6")
        self.native.writePassword.assert_called_once_with(1, "Atlas Plasma", "test", "old", "Atlas")
        self.store.read.return_value = "kwallet6"
        self.assertIsNone(self.wallet.get_password("Atlas Plasma", "test"))
        old.assert_called_once()

    def test_failed_write_does_not_mark_migrated(self):
        self.native.writePassword.return_value = -1
        with self.assertRaises(WalletUnavailable):
            self.wallet.set_password("Atlas Plasma", "test", "new")
        self.store.save.assert_not_called()

    @patch("wallet.Keyring")
    def test_native_session_survives_provider_change(self, old):
        self.native.hasEntry.return_value = True
        self.native.readPassword.return_value = "native"
        self.assertEqual(self.wallet.get_password("Atlas Plasma", "test"), "native")
        old.assert_not_called()
