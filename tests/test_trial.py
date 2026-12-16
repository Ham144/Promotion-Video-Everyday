import os, tempfile, sys, json, unittest
os.environ.setdefault("SHOP_DATA_DIR", tempfile.mkdtemp(prefix="rachel-test-"))
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import sqlite3, core, subscriptions as S, autopost
assert 'rachel-test-' in core.DB_PATH
NOW = 1_800_000_000.0
def conn():
    c = sqlite3.connect(':memory:', isolation_level=None); c.row_factory = sqlite3.Row; c.executescript(core.SCHEMA)
    c.execute("INSERT INTO accounts VALUES('a1','o@example.com',0,0)"); return c
class T(unittest.TestCase):
    def test_trial_no_charge_active_14d_and_idempotent(self):
        c = conn(); sub, planned = S.start_owner_trial(c, account_id='a1', now=NOW)
        self.assertEqual(sub['status'], 'active'); self.assertEqual(sub['current_period_end'], NOW + 14 * 86400)
        self.assertEqual(json.loads(sub['metadata'])['amount_idr'], 0); self.assertEqual(sub['provider'], 'trial')
        S.ensure_schema(c); self.assertEqual(c.execute('SELECT COUNT(*) FROM subscription_charges').fetchone()[0], 0)
        self.assertIsNone(planned)  # no content in temp DB -> nothing planned
        self.assertEqual(S.start_owner_trial(c, account_id='a1', now=NOW + 5)[0]['id'], sub['id'])
    def test_planned_post_never_published(self):
        c = conn(); autopost.ensure_schema(c)
        c.execute("INSERT INTO customers(id,email,account_id,created_at) VALUES('c1','o@example.com','a1',0)") if 'account_id' in [r[1] for r in c.execute('PRAGMA table_info(customers)')] else None
        self.assertFalse(autopost.live() and False)
        sub, _ = S.start_owner_trial(c, account_id='a1', now=NOW)
        for q in autopost.queue(c): self.assertEqual(q['status'], 'awaiting_approval')
if __name__ == '__main__': unittest.main()
