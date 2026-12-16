import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""Ad tracking: UTM capture/storage, Ashari metadata.utm, Meta Pixel rendering, Purchase exclusion. Offline (no real payment calls)."""
import asyncio, json, os, sqlite3, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['SHOP_DATA_DIR'] = tempfile.mkdtemp(prefix='tracking-test-')
os.environ['OWNER_EMAILS'] = 'mastermindid144@gmail.com'
os.environ.pop('OWNER_DAILY_CAP', None)
import app, auth, core, payments


class Req:
    def __init__(self, body, token=None, cookies=None):
        self._b = body
        self.cookies = dict(cookies or {})
        if token:
            self.cookies['rachel_session'] = token
        self.headers = {}
        self.match_info = {}
    async def json(self):
        return self._b


class FakeBot:
    class _AFError(Exception):
        pass
    def _af_is_ig_input(self, s): return False
    def _af_check_url(self, s): return True


class FakeProv:
    name = 'ashari'
    calls = []
    def create_qr(self, order_id, amount_idr, expiry_minutes, **k):
        FakeProv.calls.append((order_id, amount_idr, k))
        return {'pay_ref': 'fake-ref', 'qr_string': 'QR', 'qr_url': None}


UTM = {'utm_source': 'facebook', 'utm_medium': 'paid', 'utm_campaign': 'video49', 'utm_content': 'reel1', 'utm_term': 'umkm', 'fbclid': 'IwAR123'}


def body(**extra):
    b = {'selection': {'poster': 0, 'carousel': 0, 'shorts': ['bofu']}, 'url': 'https://example.com', 'email': 'buyer@example.com',
         'captcha_id': 'x', 'captcha_answer': '1',
         'icp_context': {'icp': 'local_ecom', 'output_formats': ['video'], 'business_name': 'Example'}}
    b.update(extra)
    return b


class TrackingTests(unittest.TestCase):
    def setUp(self):
        assert "rachel-test-" in core.DB_PATH or "-test-" in core.DB_PATH, "refusing to wipe a non-test DB: " + core.DB_PATH
        core.init_db()
        for t in ('orders', 'jobs', 'businesses', 'customers'):
            core.db().execute('DELETE FROM %s' % t)
        FakeProv.calls = []
        self._orig = (core.checkout_available, app.autofill._bot, payments.provider, app.captcha_ok)
        core.checkout_available = lambda: True
        app.autofill._bot = lambda: FakeBot()
        payments.provider = lambda *a, **k: FakeProv()
        app.captcha_ok = lambda *a: (True, '')
        self._pixel = os.environ.pop('META_PIXEL_ID', None)

    def tearDown(self):
        core.checkout_available, app.autofill._bot, payments.provider, app.captcha_ok = self._orig
        os.environ.pop('META_PIXEL_ID', None)
        if self._pixel is not None:
            os.environ['META_PIXEL_ID'] = self._pixel

    def create(self, b, **kw):
        r = asyncio.run(app.api_order_create(Req(b, **kw)))
        return r.status, json.loads(r.text)

    # --- UTM ---
    def test_clean_utm_whitelists_and_sanitizes(self):
        u = app.clean_utm({'utm_source': ' fb<script> ', 'utm_campaign': 'x' * 900, 'evil': 'y', 'utm_term': {'a': 1}, 'fbclid': 'abc'})
        self.assertEqual(set(u), {'utm_source', 'utm_campaign', 'fbclid'})
        self.assertEqual(u['utm_source'], 'fbscript')
        self.assertEqual(len(u['utm_campaign']), 200)
        self.assertEqual(app.clean_utm('not json'), {})
        self.assertEqual(app.clean_utm(None), {})

    def test_order_stores_utm_and_passes_to_charge(self):
        st, d = self.create(body(utm=UTM))
        self.assertEqual(st, 200, d)
        self.assertEqual((d['value'], d['currency']), (29000, 'IDR'))
        o = core.db().execute('SELECT * FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual(json.loads(o['utm']), UTM)
        self.assertEqual(o['amount_idr'], 29000)
        self.assertEqual(FakeProv.calls[0][1], 29000)
        self.assertEqual(FakeProv.calls[0][2]['utm'], UTM)

    def test_utm_cookie_fallback(self):
        import urllib.parse
        st, d = self.create(body(), cookies={'rachel_utm': urllib.parse.quote(json.dumps({'utm_source': 'ig', 'utm_campaign': 'c1'}))})
        self.assertEqual(st, 200, d)
        o = core.db().execute('SELECT utm FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual(json.loads(o['utm']), {'utm_source': 'ig', 'utm_campaign': 'c1'})

    def test_no_utm_stores_null(self):
        st, d = self.create(body())
        o = core.db().execute('SELECT utm FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertIsNone(o['utm'])
        self.assertEqual(FakeProv.calls[0][2]['utm'], {})

    def test_ashari_charge_metadata_includes_utm(self):
        os.environ.setdefault('ASHARI_API_KEY', 'test-key')
        prov = payments.Ashari()
        sent = {}
        def fake_req(method, path, body=None, idempotency_key=None):
            sent.update(body)
            return {'id': 'ch_1', 'qris': {'string': 'QR'}}
        prov._req = fake_req
        prov.create_qr('RCH-261031-ABCDEF', 49000, 30, customer_email='a@b.co', utm=UTM)
        self.assertEqual(sent['metadata']['utm'], UTM)
        self.assertEqual(sent['amount'], 49000)
        sent.clear()
        prov.create_qr('RCH-261031-ABCDEG', 49000, 30)
        self.assertNotIn('utm', sent['metadata'])

    def test_migration_adds_utm_column_to_old_db(self):
        path = os.path.join(tempfile.mkdtemp(), 'old.db')
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, amount_idr INTEGER NOT NULL)")
        c.execute("INSERT INTO orders VALUES('RCH-1', 49000)")
        c.commit(); c.close()
        old = core.DB_PATH
        core._local.c = None
        core.DB_PATH = path
        try:
            core.migrate_db(); core.migrate_db()  # idempotent
            cols = [r[1] for r in core.db().execute('PRAGMA table_info(orders)')]
            self.assertIn('utm', cols)
            self.assertEqual(core.db().execute('SELECT amount_idr FROM orders').fetchone()[0], 49000)
        finally:
            core._local.c.close(); core._local.c = None
            core.DB_PATH = old

    # --- Pixel ---
    def test_pages_render_without_pixel_when_unset(self):
        for name in ('home.html', 'mulai.html', 'order.html', 'login.html', 'akun.html'):
            html = app.page(name)
            # page JS only has inert `window.fbq&&` guards; the base code/loader/noscript must be absent
            self.assertNotIn("fbq('init'", html, name)
            self.assertNotIn('connect.facebook.net', html, name)
            self.assertNotIn('facebook.com/tr', html, name)
        self.assertIn('rachelUtm', app.page('home.html'))
        self.assertIn('rachelUtm', app.page('mulai.html'))

    def test_invalid_pixel_id_renders_nothing(self):
        os.environ['META_PIXEL_ID'] = "123');alert(1)//"
        self.assertNotIn('connect.facebook.net', app.page('home.html'))

    def test_pixel_on_all_pages_when_set(self):
        os.environ['META_PIXEL_ID'] = '1234567890'
        for name in ('home.html', 'mulai.html', 'order.html', 'login.html', 'akun.html'):
            html = app.page(name)
            self.assertIn("fbq('init','1234567890')", html, name)
            self.assertIn("fbq('track','PageView')", html, name)
            self.assertLess(html.index("fbq('init'"), html.index('</head>'), name)
        self.assertIn("'ViewContent'", app.page('mulai.html'))
        self.assertNotIn("'ViewContent'", app.page('home.html'))
        self.assertIn("'InitiateCheckout'", app.page('mulai.html'))
        self.assertIn("'Purchase'", app.page('order.html'))

    # --- Purchase eligibility ---
    def order_get(self, oid):
        r = Req({}); r.match_info = {'id': oid}
        return json.loads(asyncio.run(app.api_order_get(r)).text)

    def test_purchase_only_for_paid_customer_orders(self):
        st, d = self.create(body(utm=UTM))
        oid = d['order_id']
        self.assertFalse(self.order_get(oid)['track_purchase'])  # pending
        core.db().execute("UPDATE orders SET status='paid', paid_at=? WHERE id=?", (core.now(), oid))
        g = self.order_get(oid)
        self.assertTrue(g['track_purchase'])
        self.assertEqual((g['value'], g['currency'], g['id']), (29000, 'IDR', oid))

    def test_owner_internal_demo_excluded_from_purchase(self):
        db = core.db()
        otp = auth.issue_otp(db, app.SECRET, 'mastermindid144@gmail.com', now=core.now(), new_id=lambda: core.new_id(16))
        tok = auth.verify_otp(db, app.SECRET, 'mastermindid144@gmail.com', otp['code'], now=core.now(), new_id=lambda: core.new_id(16))['token']
        st, d = self.create(body(utm=UTM), token=tok)
        self.assertTrue(d.get('owner_bypass'))
        self.assertEqual(FakeProv.calls, [])
        g = self.order_get(d['order_id'])
        self.assertEqual(g['status'], 'paid')
        self.assertFalse(g['track_purchase'])
        self.assertNotIn('value', g)


if __name__ == '__main__':
    unittest.main()
