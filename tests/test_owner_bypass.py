import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import asyncio, json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['SHOP_DATA_DIR'] = tempfile.mkdtemp(prefix='owner-bypass-test-')
os.environ['OWNER_EMAILS'] = ' Mastermindid144@Gmail.com '
os.environ.pop('OWNER_DAILY_CAP', None)
import app, auth, core, payments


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
            'captcha_id': 'x', 'captcha_answer': '1'}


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


if __name__ == '__main__':
    unittest.main()
