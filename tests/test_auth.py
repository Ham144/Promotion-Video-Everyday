import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import sqlite3
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import auth
import core

SECRET = b'test-secret'
NOW = 1_800_000_000.0


def connection():
    conn = sqlite3.connect(':memory:', isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(core.SCHEMA)
    return conn


class AuthTests(unittest.TestCase):
    def test_code_creates_account_links_customer_and_session(self):
        conn = connection()
        conn.execute('INSERT INTO customers(id,email,created_at) VALUES(?,?,?)', ('customer-1', 'owner@example.com', NOW))
        issued = auth.issue_otp(conn, SECRET, 'owner@example.com', NOW, code='123456', new_id=lambda: 'otp-1')
        result = auth.verify_otp(conn, SECRET, 'owner@example.com', issued['code'], NOW, new_id=lambda: 'account-1', new_token=lambda: 'session-token')
        self.assertTrue(result['ok'])
        self.assertEqual(conn.execute('SELECT account_id FROM customers WHERE id=?', ('customer-1',)).fetchone()['account_id'], 'account-1')
        self.assertEqual(auth.account_for_token(conn, SECRET, 'session-token', NOW)['email'], 'owner@example.com')

    def test_wrong_code_is_rejected_and_cannot_create_session(self):
        conn = connection(); auth.issue_otp(conn, SECRET, 'owner@example.com', NOW, code='123456')
        self.assertEqual(auth.verify_otp(conn, SECRET, 'owner@example.com', '000000', NOW)['reason'], 'invalid_code')
        self.assertIsNone(auth.account_for_token(conn, SECRET, 'missing', NOW))

    def test_expired_code_is_rejected(self):
        conn = connection(); auth.issue_otp(conn, SECRET, 'owner@example.com', NOW, code='123456')
        self.assertEqual(auth.verify_otp(conn, SECRET, 'owner@example.com', '123456', NOW + auth.OTP_TTL_SECONDS)['reason'], 'expired_or_missing')


if __name__ == '__main__':
    unittest.main()
