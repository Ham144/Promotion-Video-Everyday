import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import asyncio, json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['SHOP_DATA_DIR'] = tempfile.mkdtemp(prefix='owner-bypass-test-')
os.environ['OWNER_EMAILS'] = ' Mastermindid144@Gmail.com '
os.environ.pop('OWNER_DAILY_CAP', None)
import app, auth, core, credits, payments


class Req:
    def __init__(self, body, token=None):
        self._b = body
        self.cookies = {'rachel_session': token} if token else {}
        self.headers = {}
    async def json(self):
        return self._b


class FakeBot:
    class _AFError(Exception):
        pass
    def _af_is_ig_input(self, s): return False
    def _af_check_url(self, s): return True


class FakeProv:
    name = 'ashari'
    calls = 0
    def create_qr(self, *a, **k):
        FakeProv.calls += 1
        return {'pay_ref': 'fake-ref', 'qr_string': 'QR', 'qr_url': None}


def login(email):
    db = core.db()
    otp = auth.issue_otp(db, app.SECRET, email, now=core.now(), new_id=lambda: core.new_id(16))
    res = auth.verify_otp(db, app.SECRET, email, otp['code'], now=core.now(), new_id=lambda: core.new_id(16))
    assert res['ok']
    return res['token']


def order_body(email='x@example.com', poster=1):  # 11 Dec 2026: posters removed; the count is used as carousels
    return {'selection': {'poster': 0, 'carousel': poster, 'shorts': []}, 'url': 'https://example.com', 'email': email,
            'captcha_id': 'x', 'captcha_answer': '1',
            'icp_context': {'icp': 'local_ecom', 'output_formats': ['carousel'], 'business_name': 'Example'}}


class OwnerBypassTests(unittest.TestCase):
    def setUp(self):
        assert "rachel-test-" in core.DB_PATH or "-test-" in core.DB_PATH, "refusing to wipe a non-test DB: " + core.DB_PATH
        core.init_db()
        db = core.db()
        for t in ('orders', 'jobs', 'businesses', 'customers'):
            db.execute('DELETE FROM %s' % t)
        FakeProv.calls = 0
        self._orig = (core.checkout_available, app.autofill._bot, payments.provider, app.captcha_ok)
        core.checkout_available = lambda: True
        app.autofill._bot = lambda: FakeBot()
        payments.provider = lambda *a, **k: FakeProv()
        app.captcha_ok = lambda *a: (True, '')
        os.environ.pop('OWNER_DAILY_CAP', None)

    def tearDown(self):
        core.checkout_available, app.autofill._bot, payments.provider, app.captcha_ok = self._orig

    def call(self, body, token=None):
        r = asyncio.run(app.api_order_create(Req(body, token)))
        return r.status, json.loads(r.text)

    def test_owner_session_bypasses_payment_zero_revenue(self):
        tok = login('mastermindid144@gmail.com')
        st, d = self.call(order_body('someone-else@example.com'), tok)
        self.assertEqual(st, 200, d)
        self.assertTrue(d.get('owner_bypass'))
        self.assertEqual(FakeProv.calls, 0)
        o = core.db().execute('SELECT * FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual((o['kind'], o['status'], o['amount_idr'], o['pay_provider'], o['is_test']), ('internal_demo', 'paid', 0, 'internal', 0))
        self.assertTrue(o['pay_ref'].startswith('owner-bypass:'))
        self.assertEqual(core.db().execute('SELECT status FROM jobs WHERE order_id=?', (o['id'],)).fetchone()['status'], 'queued')
        cust = core.db().execute('SELECT email FROM customers WHERE id=?', (o['customer_id'],)).fetchone()
        self.assertEqual(cust['email'], 'mastermindid144@gmail.com')  # taken from the verified session, not the typed field

    def test_typed_owner_email_without_session_does_not_bypass(self):
        st, d = self.call(order_body('mastermindid144@gmail.com', poster=4))
        self.assertEqual(st, 200, d)
        self.assertNotIn('owner_bypass', d)
        self.assertEqual(FakeProv.calls, 1)
        o = core.db().execute('SELECT * FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual((o['kind'], o['status'], o['pay_provider']), ('one_time', 'pending_payment', 'ashari'))
        self.assertGreater(o['amount_idr'], 0)

    def test_other_logged_in_account_does_not_bypass(self):
        tok = login('random.user@example.com')
        st, d = self.call(order_body('mastermindid144@gmail.com', poster=4), tok)
        self.assertEqual(st, 200, d)
        self.assertNotIn('owner_bypass', d)
        self.assertEqual(FakeProv.calls, 1)

    def test_non_owner_still_has_minimum_checkout(self):
        # 11 Dec 2026: posters (the only sub-minimum item) are removed; a poster selection is still rejected before checkout
        b = order_body('a@example.com', poster=1); b['selection'] = {'poster': 1, 'carousel': 0, 'shorts': []}
        st, d = self.call(b)
        self.assertEqual(st, 400)
        self.assertEqual(FakeProv.calls, 0)

    def test_owner_daily_cap(self):
        os.environ['OWNER_DAILY_CAP'] = '2'
        tok = login('mastermindid144@gmail.com')
        self.assertEqual(self.call(order_body(), tok)[0], 200)
        self.assertEqual(self.call(order_body(), tok)[0], 200)
        st, d = self.call(order_body(), tok)
        self.assertEqual(st, 429)
        self.assertEqual(core.db().execute("SELECT COUNT(*) FROM orders WHERE kind='internal_demo'").fetchone()[0], 2)

    def test_owner_email_skips_free_sample_network_limit(self):
        day = core.today()
        now = core.now()
        db = core.db()
        db.execute('DELETE FROM previews')
        for i in range(3):
            db.execute("INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                       ('own%d' % i, 'mastermindid144@gmail.com', 'same-ip', day, 'https://example.com', 'done', now, now))
        self.assertIsNone(app._limits_ok('same-ip', 'Mastermindid144@Gmail.com'))
        msg = app._limits_ok('same-ip', 'visitor@example.com')
        self.assertIn('Free sample limit reached for your network today', msg)

    def test_sample_network_limit_returns_when_owner_list_empty(self):
        old = os.environ['OWNER_EMAILS']
        os.environ['OWNER_EMAILS'] = ''
        try:
            day, now = core.today(), core.now()
            core.db().execute('DELETE FROM previews')
            for i in range(2):
                core.db().execute("INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                                  ('off%d' % i, 'a@example.com', 'net', day, 'https://example.com', 'done', now, now))
            self.assertIn('Free sample limit reached for your network today', app._limits_ok('net', 'mastermindid144@gmail.com'))
        finally:
            os.environ['OWNER_EMAILS'] = old

    def test_owner_list_not_configured_means_nobody(self):
        old = os.environ['OWNER_EMAILS']
        os.environ['OWNER_EMAILS'] = ''
        try:
            tok = login('mastermindid144@gmail.com')
            st, d = self.call(order_body('mastermindid144@gmail.com', poster=4), tok)
            self.assertNotIn('owner_bypass', d)
            self.assertEqual(FakeProv.calls, 1)
        finally:
            os.environ['OWNER_EMAILS'] = old


    def test_checkout_password_skips_payment(self):
        os.environ['OWNER_CHECKOUT_PASSWORD'] = 'test-owner-pw'
        try:
            body = order_body('mastermindid144@gmail.com')
            body['owner_password'] = 'test-owner-pw'
            st, d = self.call(body)
            self.assertEqual(st, 200, d)
            self.assertTrue(d.get('owner_bypass'))
            self.assertEqual(FakeProv.calls, 0)
            o = core.db().execute('SELECT kind,status,amount_idr,pay_provider FROM orders WHERE id=?', (d['order_id'],)).fetchone()
            self.assertEqual((o['kind'], o['status'], o['amount_idr'], o['pay_provider']), ('internal_demo', 'paid', 0, 'internal'))
        finally:
            os.environ.pop('OWNER_CHECKOUT_PASSWORD', None)

    def test_checkout_password_missing_or_wrong_creates_nothing(self):
        os.environ['OWNER_CHECKOUT_PASSWORD'] = 'test-owner-pw'
        try:
            st, d = self.call(order_body('mastermindid144@gmail.com'))
            self.assertEqual(st, 401, d)
            self.assertTrue(d.get('owner_password_required'))
            st, d = self.call(dict(order_body('mastermindid144@gmail.com'), owner_password='nope'))
            self.assertEqual(st, 401, d)
            self.assertEqual(d.get('error'), 'Owner password is not correct.')
            self.assertEqual(FakeProv.calls, 0)
            self.assertEqual(core.db().execute('SELECT COUNT(*) FROM orders').fetchone()[0], 0)
            st, d = self.call(dict(order_body('visitor@example.com'), owner_password='test-owner-pw'))
            self.assertFalse(d.get('owner_password_required'))
            self.assertNotIn('owner_bypass', d)
        finally:
            os.environ.pop('OWNER_CHECKOUT_PASSWORD', None)

    def test_checkout_password_grants_credit_pack(self):
        os.environ['OWNER_CHECKOUT_PASSWORD'] = 'test-owner-pw'
        credits.ensure_schema()
        core.db().execute('DELETE FROM credit_purchases')
        core.db().execute('DELETE FROM credit_ledger')
        try:
            r = asyncio.run(app.api_credits_checkout(Req({'pack_id': 'starter', 'email': 'mastermindid144@gmail.com', 'owner_password': 'test-owner-pw'})))
            d = json.loads(r.text)
            self.assertEqual(r.status, 200, d)
            self.assertTrue(d.get('granted'))
            self.assertEqual(credits.balance('mastermindid144@gmail.com'), credits.pack('starter')['credits'])
            row = core.db().execute('SELECT usd_cents,pay_provider,is_test,status FROM credit_purchases').fetchone()
            self.assertEqual((row['usd_cents'], row['pay_provider'], row['is_test'], row['status']), (0, 'internal', 1, 'paid'))
            r = asyncio.run(app.api_credits_checkout(Req({'pack_id': 'starter', 'email': 'mastermindid144@gmail.com'})))
            self.assertEqual(r.status, 401)
            self.assertTrue(json.loads(r.text).get('owner_password_required'))
        finally:
            os.environ.pop('OWNER_CHECKOUT_PASSWORD', None)


if __name__ == '__main__':
    unittest.main()
