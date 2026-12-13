import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core

class Isolation(unittest.TestCase):
    def test_tests_never_use_live_db(self):
        live = os.path.realpath(os.path.join(core.HERE, "data", "shop.db"))
        self.assertNotEqual(os.path.realpath(core.DB_PATH), live)
        self.assertIn("rachel-test-", core.DB_PATH + " " + os.environ.get("SHOP_DATA_DIR", ""))
