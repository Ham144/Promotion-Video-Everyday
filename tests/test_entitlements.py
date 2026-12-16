import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json
import sqlite3
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core
import entitlements


NOW = 1_800_000_000.0


def connection():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(core.SCHEMA)
    return conn


def active_subscription(conn, status="active", end=NOW + 86400, quotas=None):
    quotas = quotas or {"poster": 2, "carousel": 1, "short": 1}
    conn.execute("INSERT INTO accounts(id,email,created_at,updated_at) VALUES(?,?,?,?)", ("acct-1", "owner@example.com", NOW, NOW))
    conn.execute(
        "INSERT INTO subscriptions(id,account_id,plan_id,status,provider,current_period_start,current_period_end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        ("sub-1", "acct-1", "autopost", status, "midtrans", NOW - 1, end, NOW, NOW),
    )
    conn.execute(
        "INSERT INTO subscription_cycles(id,subscription_id,starts_at,ends_at,quotas,usage,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        ("cycle-1", "sub-1", NOW - 1, end, json.dumps(quotas), "{}", NOW, NOW),
    )


class EntitlementTests(unittest.TestCase):
    def test_active_subscription_has_plan_quota(self):
        conn = connection(); active_subscription(conn)
        result = entitlements.allowance(conn, "acct-1", "poster", NOW)
        self.assertTrue(result["ok"])
        self.assertEqual(result["remaining"], 2)

    def test_consumption_stops_at_quota(self):
        conn = connection(); active_subscription(conn, quotas={"poster": 1, "carousel": 0, "short": 0})
        self.assertTrue(entitlements.consume(conn, "acct-1", "poster", NOW)["ok"])
        spent = entitlements.consume(conn, "acct-1", "poster", NOW)
        self.assertFalse(spent["ok"])
        self.assertEqual(spent["reason"], "quota_exhausted")

    def test_expired_or_suspended_subscription_is_denied(self):
        conn = connection(); active_subscription(conn, status="suspended")
        self.assertEqual(entitlements.allowance(conn, "acct-1", "short", NOW)["reason"], "no_active_entitlement")
        conn = connection(); active_subscription(conn, end=NOW - 1)
        self.assertEqual(entitlements.allowance(conn, "acct-1", "short", NOW)["reason"], "no_active_entitlement")


if __name__ == "__main__":
    unittest.main()
