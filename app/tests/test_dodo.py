import os as _os, tempfile as _tf
_os.environ["SHOP_DATA_DIR"] = _tf.mkdtemp(prefix="rachel-test-dodo-")
import asyncio, base64, hashlib, hmac, json, os, sys, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
os.environ.update({'DODO_WEBHOOK_SECRET': 'whsec_' + base64.b64encode(b'k' * 24).decode(), 'DODO_USD_BASE_CENTS': '299', 'DODO_USD_BASE_IDR': '19000',
                   'DODO_PRODUCT_ID': 'pdt_test', 'DODO_PAYMENTS_API_KEY': 'x'})
os.environ.pop('DODO_LIVE', None)
import core, payments, app
assert 'rachel-test-' in core.DB_PATH
os.environ['DODO_LIVE'] = '0'; os.environ['DODO_ENABLED'] = '0'
core.init_db()
SECRET = os.environ['DODO_WEBHOOK_SECRET']


def signed(body, ts=None, secret=SECRET):
    raw = json.dumps(body).encode(); ts = str(int(ts or time.time())); wid = 'msg_1'
    key = base64.b64decode(secret.split('_', 1)[1])
    sig = base64.b64encode(hmac.new(key, ('%s.%s.' % (wid, ts)).encode() + raw, hashlib.sha256).digest()).decode()
    return raw, {'webhook-id': wid, 'webhook-timestamp': ts, 'webhook-signature': 'v1,' + sig}


def order(oid, amount=29000):
    db = core.db(); t = core.now()
    db.execute("INSERT OR IGNORE INTO customers(id,email,created_at) VALUES('c1','g@example.com',0)")
    db.execute("INSERT OR IGNORE INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES('b1','c1','https://x','x','{}','[]',0,0)")
    db.execute('''INSERT INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,pay_provider,pay_ref,is_test,created_at,updated_at)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''', (oid, 'c1', 'b1', 'one_time', 'p', '{}', amount, 'pending_payment', 'dodo', 'cks_1', 0, t, t))
    db.execute('UPDATE orders SET package_snapshot=? WHERE id=?', (json.dumps({'lines': [{'kind': 'carousel', 'qty': 1, 'unit': 29000, 'subtotal': 29000}], 'total_idr': 29000}), oid))


def event(oid, typ='payment.succeeded'):
    return {'type': typ, 'data': {'payment_id': 'pay_1', 'total_amount': 499, 'currency': 'USD', 'metadata': {'order_id': oid}}}


class T(unittest.TestCase):
    def setUp(self):
        os.environ['DODO_ENABLED'] = '0'
        self.sent = []
        import capi; capi.send_purchase = lambda o: self.sent.append(o['id'])

    def test_conversion_rounds_up_with_floor(self):
        self.assertEqual([payments.idr_to_usd_cents(x) for x in (4900, 19000, 29000)], [99, 299, 499])
        self.assertEqual(payments.snapshot_usd_cents({'lines': [{'qty': 1, 'unit': 19000}, {'qty': 2, 'unit': 29000}]}), 1297)
        self.assertGreater(payments.idr_to_usd_cents(0), 0)

    def test_disabled_by_default_no_checkout(self):
        self.assertFalse(payments.dodo_enabled())
        with self.assertRaises(payments.PaymentError):
            payments.Dodo().create_qr('RCH-X', 29000, 30)
        self.assertIn('test.dodopayments.com', payments.Dodo().base)

    def test_signature(self):
        raw, h = signed({'a': 1})
        self.assertTrue(payments.standard_webhook_ok(SECRET, h, raw)[0])
        self.assertFalse(payments.standard_webhook_ok(SECRET, h, raw + b' ')[0])
        raw, h = signed({'a': 1}, ts=time.time() - 3600)
        self.assertFalse(payments.standard_webhook_ok(SECRET, h, raw)[0])
        raw, h = signed({'a': 1}, secret='whsec_' + base64.b64encode(b'z' * 24).decode())
        self.assertFalse(payments.standard_webhook_ok(SECRET, h, raw)[0])

    def _run(self, oid, pay):
        payments.Dodo._req = lambda self_, m, p, b=None: pay
        body = event(oid); raw, h = signed(body)
        return asyncio.run(app.handle_notification('dodo', body, h, raw))

    def test_paid_webhook_marks_paid_queues_and_capi(self):
        order('RCH-261101-DODO01')
        code, _ = self._run('RCH-261101-DODO01', {'status': 'succeeded', 'total_amount': 499, 'currency': 'USD', 'metadata': {'order_id': 'RCH-261101-DODO01'}})
        self.assertEqual(code, 200)
        self.assertEqual(core.db().execute("SELECT status FROM orders WHERE id='RCH-261101-DODO01'").fetchone()[0], 'paid')
        self.assertTrue(core.db().execute("SELECT 1 FROM jobs WHERE order_id='RCH-261101-DODO01'").fetchone())
        self.assertEqual(self.sent, ['RCH-261101-DODO01'])

    def test_underpaid_or_wrong_currency_not_paid(self):
        order('RCH-261101-DODO02'); order('RCH-261101-DODO03')
        self._run('RCH-261101-DODO02', {'status': 'succeeded', 'total_amount': 498, 'currency': 'USD', 'metadata': {'order_id': 'RCH-261101-DODO02'}})
        self._run('RCH-261101-DODO03', {'status': 'succeeded', 'total_amount': 499, 'currency': 'EUR', 'metadata': {'order_id': 'RCH-261101-DODO03'}})
        for oid in ('RCH-261101-DODO02', 'RCH-261101-DODO03'):
            self.assertEqual(core.db().execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()[0], 'pending_payment')
        self.assertEqual(self.sent, [])

    def test_config_hides_global_pricing_when_disabled(self):
        self.assertIsNone(app._global_pricing(core.cfg()['pricing']))
        os.environ['DODO_ENABLED'] = '1'
        self.assertEqual(app._global_pricing(core.cfg()['pricing'])['carousel_usd_cents'], 299)

    def test_mulai_has_inert_global_ui(self):
        html = open(ROOT / 'web' / 'mulai.html', encoding='utf-8').read()
        self.assertIn("if(!G)return", html); self.assertIn("pay_method:(window.RACHEL_PAY==='credits'?'credits':(USD?'card':'qris'))", html)  # 27 Nov 2026: credits option
        self.assertIn('Lanjut ke pembayaran QRIS', html)

    def test_bad_signature_rejected(self):
        order('RCH-261101-DODO04'); body = event('RCH-261101-DODO04'); raw, h = signed(body); h['webhook-signature'] = 'v1,AAAA'
        code, _ = asyncio.run(app.handle_notification('dodo', body, h, raw))
        self.assertEqual(code, 403)


if __name__ == '__main__':
    unittest.main()
