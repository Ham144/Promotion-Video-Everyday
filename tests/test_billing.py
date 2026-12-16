import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import sqlite3
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import billing
import core
import entitlements


NOW = 1_800_000_000.0


def connection():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(core.SCHEMA)
    conn.execute("INSERT INTO accounts(id,email,created_at,updated_at) VALUES(?,?,?,?)", ("acct-1", "owner@example.com", NOW, NOW))
    return conn


class BillingTests(unittest.TestCase):
    def test_paid_cycle_activates_once_and_creates_quota(self):
        conn = connection()
        billing.create_subscription(conn, account_id="acct-1", plan_id="autopost", provider="midtrans", provider_subscription_id="mt-1", starts_at=NOW, ends_at=NOW + 30, at=NOW)
        first = billing.apply_paid_cycle(conn, provider="midtrans", event_id="charge-1", provider_subscription_id="mt-1", starts_at=NOW, ends_at=NOW + 30, quotas={"poster": 2, "carousel": 1, "short": 1}, at=NOW)
        self.assertTrue(first["applied"])
        self.assertTrue(entitlements.allowance(conn, "acct-1", "poster", NOW + 1)["ok"])
        second = billing.apply_paid_cycle(conn, provider="midtrans", event_id="charge-1", provider_subscription_id="mt-1", starts_at=NOW, ends_at=NOW + 30, quotas={"poster": 2}, at=NOW)
        self.assertEqual(second["reason"], "duplicate_event")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM subscription_cycles").fetchone()[0], 1)

    def test_suspension_revokes_entitlement(self):
        conn = connection()
        billing.create_subscription(conn, account_id="acct-1", plan_id="autopost", provider="midtrans", provider_subscription_id="mt-1", starts_at=NOW, ends_at=NOW + 30, at=NOW)
        billing.apply_paid_cycle(conn, provider="midtrans", event_id="charge-1", provider_subscription_id="mt-1", starts_at=NOW, ends_at=NOW + 30, quotas={"poster": 1}, at=NOW)
        changed = billing.set_status(conn, provider="midtrans", event_id="suspend-1", provider_subscription_id="mt-1", status="suspended", at=NOW + 1)
        self.assertTrue(changed["applied"])
        self.assertEqual(entitlements.allowance(conn, "acct-1", "poster", NOW + 2)["reason"], "no_active_entitlement")


if __name__ == "__main__":
    unittest.main()
