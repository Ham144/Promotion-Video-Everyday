import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import sqlite3
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import accounts, core


class AccountSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(core.SCHEMA)
        self.conn.execute('INSERT INTO accounts(id,email,created_at,updated_at) VALUES(?,?,?,?)', ('a1','owner@example.com',1,1))
        self.conn.execute('INSERT INTO customers(id,email,account_id,created_at) VALUES(?,?,?,?)', ('c1','owner@example.com','a1',1))
        self.conn.execute("INSERT INTO orders(id,customer_id,business_id,package,package_snapshot,amount_idr,status,pay_provider,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)", ('RCH-261024-AAAAAA','c1','b1','starter','{}',49000,'done','mock',2,2))

    def test_only_own_orders_and_live_download_are_shown(self):
        self.conn.execute('INSERT INTO downloads(token,order_id,path,expires_at,created_at) VALUES(?,?,?,?,?)', ('live-token','RCH-261024-AAAAAA','/tmp/a.zip',100,2))
        result = accounts.snapshot(self.conn, 'a1', 10)
        self.assertEqual(result['account']['email'], 'owner@example.com')
        self.assertEqual(len(result['orders']), 1)
        self.assertEqual(result['orders'][0]['download_url'], '/dl/live-token')
        self.assertNotIn('token', result['orders'][0])

    def test_expired_download_is_not_exposed(self):
        self.conn.execute('INSERT INTO downloads(token,order_id,path,expires_at,created_at) VALUES(?,?,?,?,?)', ('old-token','RCH-261024-AAAAAA','/tmp/a.zip',9,2))
        self.assertIsNone(accounts.snapshot(self.conn, 'a1', 10)['orders'][0]['download_url'])


if __name__ == '__main__':
    unittest.main()
