import os as _os, tempfile as _tf  # never touch live data/shop.db
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import sqlite3, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import core, subscriptions as S

NOW = 1_800_000_000.0
DAY = 86400

class FakeProv:
    name = 'ashari'
    def __init__(self): self.calls = []; self.status = {}
    def create_qr(self, ref, amount, exp, **kw):
        self.calls.append((ref, amount, exp, kw)); return {'pay_ref': 'ch_' + ref, 'qr_string': 'QR' + ref, 'qr_url': None}
    def notification_order_id(self, b): return (b.get('data') or {}).get('reference')
    def fetch_status(self, ref, b): return self.status[ref]

def conn():
    c = sqlite3.connect(':memory:', isolation_level=None); c.row_factory = sqlite3.Row
    c.executescript(core.SCHEMA); return c

def paid(p, ref, amount=999000):
    p.status[ref] = {'transaction_status': 'succeeded', 'gross_amount': amount, 'fraud_status': 'accept', 'transaction_id': 'ch_' + ref}
    return {'id': 'evt', 'data': {'reference': ref, 'id': 'ch_' + ref}}

class T(unittest.TestCase):
    def test_flag_default_off(self):
        _os.environ.pop('SUBSCRIPTIONS_ENABLED', None); self.assertFalse(S.enabled())
    def test_prefix_distinct_from_one_time(self):
        self.assertTrue(S.is_subscription_ref('SUB-abc-1')); self.assertFalse(S.is_subscription_ref('RCH-261031-ABCDEF'))
    def test_start_payload_and_activate_then_extend(self):
        c, p = conn(), FakeProv()
        sub, ch = S.start_subscription(c, account_id='a1', prov=p, email='x@example.com', now=NOW)
        ref, amount, exp, kw = p.calls[0]
        self.assertTrue(ref.startswith('SUB-')); self.assertEqual(amount, 999000); self.assertEqual(kw['customer_email'], 'x@example.com')
        self.assertEqual(c.execute('SELECT status FROM subscriptions').fetchone()[0], 'suspended')
        code, d = S.handle_notification(c, p, paid(p, ref), now=NOW + 60)
        self.assertEqual((code, d['applied']), (200, True))
        s = c.execute('SELECT * FROM subscriptions').fetchone()
        self.assertEqual(s['status'], 'active'); self.assertEqual(s['current_period_end'], NOW + 30 * DAY)
        # duplicate webhook is idempotent
        self.assertFalse(S.handle_notification(c, p, paid(p, ref), now=NOW + 70)[1]['applied'])
        # renewal: not due yet, then due 3 days before expiry
        self.assertEqual(S.renew_due(c, p, now=NOW + 20 * DAY), [])
        dry = S.renew_due(c, p, now=NOW + 28 * DAY); self.assertEqual(len(dry), 1); self.assertEqual(len(p.calls), 1)
        ch2 = S.renew_due(c, p, now=NOW + 28 * DAY, dry_run=False)[0]
        self.assertEqual(ch2['cycle_start'], NOW + 30 * DAY); self.assertEqual(len(p.calls), 2)
        self.assertEqual(S.renew_due(c, p, now=NOW + 28 * DAY, dry_run=False), [])  # no double charge
        S.handle_notification(c, p, paid(p, ch2['reference']), now=NOW + 29 * DAY)
        self.assertEqual(c.execute('SELECT current_period_end FROM subscriptions').fetchone()[0], NOW + 60 * DAY)
        self.assertEqual(c.execute('SELECT COUNT(*) FROM subscription_cycles').fetchone()[0], 2)
    def test_amount_mismatch_and_unknown_ref(self):
        c, p = conn(), FakeProv()
        _, ch = S.start_subscription(c, account_id='a1', prov=p, now=NOW)
        S.handle_notification(c, p, paid(p, ch['reference'], amount=1000), now=NOW)
        self.assertEqual(c.execute('SELECT status FROM subscriptions').fetchone()[0], 'suspended')
        self.assertEqual(S.handle_notification(c, p, {'data': {'reference': 'SUB-nope-1'}})[0], 404)
    def test_no_orders_touched(self):
        c, p = conn(), FakeProv()
        _, ch = S.start_subscription(c, account_id='a1', prov=p, now=NOW); S.handle_notification(c, p, paid(p, ch['reference']), now=NOW)
        self.assertEqual(c.execute('SELECT COUNT(*) FROM orders').fetchone()[0], 0)
        self.assertEqual(c.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], 0)

if __name__ == '__main__': unittest.main()
