import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import asyncio, base64, hashlib, hmac, json, os, sys, threading, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
os.environ.setdefault('DODO_WEBHOOK_SECRET', 'whsec_' + base64.b64encode(b'k' * 24).decode())
import core, credits, payments, app, worker, alerts
assert 'test' in core.DB_PATH and os.path.realpath(core.DB_PATH) != os.path.realpath(os.path.join(core.HERE, 'data', 'shop.db')), core.DB_PATH

CONF = {'enabled': True, 'costs': {'poster': 10, 'carousel': 20, 'short': 50},
        'packs': [{'id': 'starter', 'name': 'Starter', 'usd_cents': 900, 'credits': 120},
                  {'id': 'growth', 'name': 'Growth', 'usd_cents': 1900, 'credits': 300, 'popular': True},
                  {'id': 'agency', 'name': 'Agency', 'usd_cents': 4900, 'credits': 1000}]}
SECRET = os.environ['DODO_WEBHOOK_SECRET']


def signed(body, wid='msg_1'):
    raw = json.dumps(body).encode(); ts = str(int(time.time()))
    key = base64.b64decode(SECRET.split('_', 1)[1])
    sig = base64.b64encode(hmac.new(key, ('%s.%s.' % (wid, ts)).encode() + raw, hashlib.sha256).digest()).decode()
    return raw, {'webhook-id': wid, 'webhook-timestamp': ts, 'webhook-signature': 'v1,' + sig}


class FakeDodo(payments.Dodo):
    """Real Dodo notification parsing + signature check; the API calls are faked (no network)."""
    remote = {}
    created = []
    def __init__(self):
        self.api_key = 'x'; self.base = 'https://test.dodopayments.com'; self.product_id = 'pdt_pwyw'; self.webhook_secret = SECRET
    def create_pack_checkout(self, purchase_id, pack, customer_email='', lang='en'):
        FakeDodo.created.append((purchase_id, pack['id'], pack['usd_cents'], customer_email))
        return {'pay_ref': 'cks_' + purchase_id, 'checkout_url': 'https://test.checkout.dodopayments.com/' + purchase_id}
    def fetch_pack_payment(self, notification):
        pid = notification['data']['payment_id']
        return dict(FakeDodo.remote[pid], payment_id=pid)


class Req:
    def __init__(self, body=None, cookies=None, match=None, query=None, headers=None):
        self._b = body or {}; self.cookies = cookies or {}; self.match_info = match or {}; self.query = query or {}
        self.headers = headers or {}; self.remote = '1.2.3.4'; self.path = '/credits'
    async def json(self):
        return self._b
    async def read(self):
        return json.dumps(self._b).encode()


class Base(unittest.TestCase):
    def setUp(self):
        core.init_db(); credits.ensure_schema()
        db = core.db()
        for t in ('credit_ledger', 'credit_purchases', 'orders', 'jobs', 'downloads', 'order_items', 'payment_events', 'businesses', 'customers', 'previews'):
            db.execute('DELETE FROM %s' % t)
        self._orig = (credits.conf, payments.provider, payments.dodo_enabled, core.checkout_available, alerts.send)
        credits.conf = lambda: CONF
        payments.provider = lambda name=None: FakeDodo()
        payments.dodo_enabled = lambda: True
        core.checkout_available = lambda: True
        self.alerts = []
        alerts.send = lambda text, ref=None: self.alerts.append(text) or True
        FakeDodo.remote = {}; FakeDodo.created = []

    def tearDown(self):
        credits.conf, payments.provider, payments.dodo_enabled, core.checkout_available, alerts.send = self._orig

    def buy(self, email='buyer@example.com', pack='starter'):
        p = credits.create_purchase(email, pack, 'en', 1)
        return p

    def webhook(self, pid, pay_id='pay_AAA111', status='succeeded', amount=900, currency='USD', meta_pid=None, wid='msg_1', typ='payment.succeeded'):
        FakeDodo.remote[pay_id] = {'status': status, 'currency': currency, 'total_amount': amount, 'metadata': {'purchase_id': meta_pid or pid}}
        body = {'type': typ, 'data': {'payment_id': pay_id, 'total_amount': amount, 'currency': currency, 'metadata': {'purchase_id': pid}}}
        raw, h = signed(body, wid)
        return asyncio.run(app.handle_notification('dodo', body, h, raw))


class LedgerAndWebhook(Base):
    def test_pack_purchase_creates_dodo_checkout_at_pack_price(self):
        p = self.buy(pack='starter')
        self.assertEqual((p['status'], p['usd_cents'], p['credits']), ('pending', 900, 120))
        self.assertTrue(p['checkout_url'].startswith('https://'))
        self.assertEqual(FakeDodo.created[-1][1:3], ('starter', 900))
        self.assertTrue(credits.PURCHASE_RE.match(p['id']))
        self.assertEqual(credits.balance('buyer@example.com'), 0)

    def test_webhook_grants_once_even_when_replayed(self):
        p = self.buy()
        code, _ = self.webhook(p['id'])
        self.assertEqual(code, 200)
        self.assertEqual(credits.balance('buyer@example.com'), 120)
        for wid in ('msg_1', 'msg_2', 'msg_3'):  # same event replayed + new delivery ids for the same payment
            self.assertEqual(self.webhook(p['id'], wid=wid)[0], 200)
        self.assertEqual(credits.balance('BUYER@example.com '), 120)
        self.assertEqual(core.db().execute("SELECT COUNT(*) FROM credit_ledger WHERE kind='purchase'").fetchone()[0], 1)
        self.assertEqual(credits.get_purchase(p['id'])['status'], 'paid')

    def test_concurrent_webhooks_grant_once(self):
        p = self.buy()
        FakeDodo.remote['pay_C'] = {'status': 'succeeded', 'currency': 'USD', 'total_amount': 900, 'metadata': {'purchase_id': p['id']}}
        res = []
        def go():
            res.append(credits.grant_purchase(p['id'], 'pay_C'))
        ts = [threading.Thread(target=go) for _ in range(6)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sorted(res), [False] * 5 + [True])
        self.assertEqual(credits.balance('buyer@example.com'), 120)

    def test_bad_signature_amount_currency_or_metadata_never_grant(self):
        p = self.buy()
        body = {'type': 'payment.succeeded', 'data': {'payment_id': 'pay_X', 'metadata': {'purchase_id': p['id']}}}
        raw, h = signed(body); h['webhook-signature'] = 'v1,AAAA'
        self.assertEqual(asyncio.run(app.handle_notification('dodo', body, h, raw))[0], 403)
        self.webhook(p['id'], pay_id='pay_low', amount=899)
        self.webhook(p['id'], pay_id='pay_eur', currency='EUR')
        self.webhook(p['id'], pay_id='pay_meta', meta_pid='CRD-000000-OTHER1')
        self.webhook(p['id'], pay_id='pay_pend', status='processing')
        self.assertEqual(credits.balance('buyer@example.com'), 0)
        self.assertEqual(credits.get_purchase(p['id'])['status'], 'pending')

    def test_failed_payment_expires_purchase(self):
        p = self.buy()
        self.webhook(p['id'], pay_id='pay_f', status='failed', typ='payment.failed')
        self.assertEqual(credits.get_purchase(p['id'])['status'], 'expired')
        self.webhook(p['id'], pay_id='pay_ok')  # a later successful payment for the same checkout still grants
        self.assertEqual(credits.balance('buyer@example.com'), 120)

    def test_unknown_purchase_404(self):
        self.assertEqual(self.webhook('CRD-261127-NOPE1234')[0], 404)

    def test_return_page_recheck_grants_and_shows_wallet(self):
        p = self.buy()
        FakeDodo.remote['pay_RET123'] = {'status': 'succeeded', 'currency': 'USD', 'total_amount': 900, 'metadata': {'purchase_id': p['id']}}
        r = asyncio.run(app.api_credits_purchase(Req(match={'id': p['id']}, query={'payment_id': 'pay_RET123'})))
        d = json.loads(r.text)
        self.assertEqual((d['status'], d['balance']), ('paid', 120))
        tok = d['wallet_url'].split('/w/')[1]
        self.assertEqual(credits.email_for_wallet_token(app.SECRET, tok), 'buyer@example.com')
        self.assertIsNone(credits.email_for_wallet_token(app.SECRET, tok[:-1] + ('0' if tok[-1] != '0' else '1')))
        self.assertIn(app.WALLET_COOKIE, r.cookies)
        self.webhook(p['id'], pay_id='pay_RET123')  # webhook arriving later is a no-op
        self.assertEqual(credits.balance('buyer@example.com'), 120)

    def test_pending_purchase_has_no_wallet(self):
        p = self.buy()
        d = json.loads(asyncio.run(app.api_credits_purchase(Req(match={'id': p['id']}))).text)
        self.assertEqual(d['status'], 'pending'); self.assertNotIn('wallet_url', d)
        self.assertIsNone(credits.email_for_wallet_token(app.SECRET, credits.wallet_token(app.SECRET, p)))


class Spending(Base):
    def setUp(self):
        super().setUp()
        p = self.buy('w@example.com', 'starter'); self.webhook(p['id'])
        self.tok = credits.wallet_token(app.SECRET, credits.get_purchase(p['id']))
        db = core.db(); t = core.now()
        db.execute("INSERT INTO customers(id,email,created_at) VALUES('cp','prev@example.com',0)")
        db.execute("INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES('bp','cp','https://x.example','web:x.example',?, '[]',0,0)",
                   (json.dumps({'profile': {'business_name': 'X'}, 'images': []}),))
        db.execute("INSERT INTO previews(id,business_id,email,ip_hash,day,source_url,status,created_at,updated_at) VALUES('prev01','bp','prev@example.com','h','d','https://x.example','done',?,?)", (t, t))

    def order(self, sel, cookies=None, lang='en'):
        body = {'selection': sel, 'preview_id': 'prev01', 'pay_method': 'credits', 'page_lang': lang, 'output_language': 'en'}
        r = asyncio.run(app.api_order_create(Req(body, cookies if cookies is not None else {app.WALLET_COOKIE: self.tok})))
        return r.status, json.loads(r.text)

    def test_costs(self):
        self.assertEqual(credits.selection_cost({'poster': 1, 'carousel': 2, 'shorts': ['tofu', 'bofu']}), 10 + 40 + 100)

    def test_spend_deducts_and_queues_paid_order(self):
        st, d = self.order({'poster': 0, 'carousel': 1, 'shorts': ['tofu']})
        self.assertEqual(st, 200, d)
        self.assertEqual((d['credits_spent'], d['credits_left']), (70, 50))
        o = core.db().execute('SELECT * FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual((o['status'], o['pay_provider'], o['amount_idr']), ('paid', 'credits', 0))
        self.assertEqual(json.loads(o['package_snapshot'])['credits'], 70)
        self.assertEqual(core.db().execute('SELECT status FROM jobs WHERE order_id=?', (o['id'],)).fetchone()[0], 'queued')
        cust = core.db().execute('SELECT email FROM customers WHERE id=?', (o['customer_id'],)).fetchone()[0]
        self.assertEqual(cust, 'w@example.com')  # the order belongs to the wallet email
        g = json.loads(asyncio.run(app.api_order_get(Req(match={'id': o['id']}))).text)
        self.assertEqual((g['amount_label'], g['paid_with_credits'], g['lang']), ('70 credits', True, 'en'))

    def test_poster_no_longer_sold_balance_untouched(self):  # 11 Dec 2026 (owner): 2 formats only
        st, d = self.order({'poster': 1, 'carousel': 0, 'shorts': []})
        self.assertEqual(st, 400, d); self.assertIn('Posters are no longer offered', d['error']); self.assertEqual(credits.balance('w@example.com'), 120)

    def test_insufficient_balance_writes_nothing(self):
        st, d = self.order({'poster': 0, 'carousel': 0, 'shorts': ['tofu', 'tofu', 'tofu']})
        self.assertEqual(st, 402); self.assertEqual((d['credits_needed'], d['credits_balance']), (150, 120))
        self.assertEqual(core.db().execute('SELECT COUNT(*) FROM orders').fetchone()[0], 0)
        self.assertEqual(credits.balance('w@example.com'), 120)

    def test_no_wallet_401_and_forged_token_rejected(self):
        self.assertEqual(self.order({'poster': 1, 'carousel': 0, 'shorts': []}, cookies={})[0], 401)
        self.assertEqual(self.order({'poster': 1, 'carousel': 0, 'shorts': []}, cookies={app.WALLET_COOKIE: self.tok.split('.')[0] + '.deadbeef'})[0], 401)

    def test_order_insert_failure_rolls_back_spend(self):
        def boom(db):
            raise RuntimeError('db write failed')
        with self.assertRaises(RuntimeError):
            credits.spend_for_order('w@example.com', 'RCH-261127-ROLLBK', 50, insert_order=boom)
        self.assertEqual(credits.balance('w@example.com'), 120)

    def test_concurrent_spends_never_overdraw(self):
        res = []
        def go(i):
            try:
                credits.spend_for_order('w@example.com', 'RCH-261127-CONC%02d' % i, 50); res.append('ok')
            except credits.CreditError:
                res.append('no')
        ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(res.count('ok'), 2)  # 120 credits -> exactly two 50-credit videos
        self.assertEqual(credits.balance('w@example.com'), 20)

    def test_failed_generation_refunds_unfinished_items_once_and_alerts(self):
        st, d = self.order({'poster': 0, 'carousel': 2, 'shorts': ['tofu']})  # 90 credits
        oid = d['order_id']
        db = core.db()
        db.execute("INSERT INTO order_items(order_id,idx,kind,status,data) VALUES(?,0,'carousel','done',?)", (oid, json.dumps({'files': ['carousel/c0.pdf', 'carousel/c0_slides_png.zip']})))
        db.execute("INSERT INTO order_items(order_id,idx,kind,status,data) VALUES(?,1,'carousel','done',?)", (oid, json.dumps({'files': ['carousel/c1.pdf', 'carousel/c1_slides_png.zip']})))
        db.execute("INSERT INTO order_items(order_id,idx,kind,status,data) VALUES(?,2,'short','running','{}')", (oid,))
        db.execute("UPDATE orders SET status='failed', error='video_render_failed: x' WHERE id=?", (oid,))
        o = db.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        worker.alert_failed(o, 'video_render_failed: renderer down')
        self.assertEqual(credits.balance('w@example.com'), 120 - 90 + 50)
        self.assertEqual(credits.refund_order(o), 0)  # idempotent: nothing left to refund
        worker.alert_failed(o, 'video_render_failed: again')
        self.assertEqual(credits.balance('w@example.com'), 80)
        self.assertIn('50 kredit sudah dikembalikan otomatis', self.alerts[0])
        self.assertNotIn('perlu refund', self.alerts[0])
        g = json.loads(asyncio.run(app.api_order_get(Req(match={'id': oid}))).text)
        self.assertIn('50 credits were returned', g['error']); self.assertEqual(g['credits_refunded'], 50)
        self.assertNotIn('refund_pending', g)
        self.assertEqual(app.credits_health()['failed_credit_orders_unrefunded'], 0)
        db.execute("DELETE FROM credit_ledger WHERE kind='refund'")  # simulate a refund that never happened
        self.assertEqual(credits.unrefunded_failed_orders(), [oid])

    def test_failure_before_any_item_refunds_everything(self):
        st, d = self.order({'poster': 0, 'carousel': 1, 'shorts': ['tofu']})  # 70
        o = core.db().execute('SELECT * FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual(credits.refund_order(o, 'autofill failed'), 70)
        self.assertEqual(credits.balance('w@example.com'), 120)

    def test_card_order_alert_unchanged(self):
        o = {'id': 'RCH-1', 'package_snapshot': '{"name":"x"}', 'package': 'p', 'amount_idr': 29000, 'pay_provider': 'dodo'}
        t = alerts.order_failed_text(o, 'video_render_failed: t', {}, '')
        self.assertIn('perlu refund', t); self.assertNotIn('kredit', t.lower())

    def test_health_counters(self):
        h = app.credits_health()
        self.assertEqual((h['outstanding'], h['negative_balances'], h['failed_credit_orders_unrefunded']), (120, 0, 0))

    def test_me_endpoint(self):
        d = json.loads(asyncio.run(app.api_credits_me(Req(cookies={app.WALLET_COOKIE: self.tok}))).text)
        self.assertEqual((d['email'], d['balance'], d['via']), ('w@example.com', 120, 'wallet'))
        self.assertEqual(asyncio.run(app.api_credits_me(Req())).status, 401)


class Pages(Base):
    def test_pages_inject_widget_and_show_packs_copy(self):
        en, idp = app.page('mulai_en.html'), app.page('mulai.html')
        for h in (en, idp):
            self.assertIn('creditsRender', h); self.assertIn('id="cr_packs"', h); self.assertIn('id="cr_pay"', h)
            self.assertNotIn('<!--CREDITS_JS', h)
        self.assertIn("RC_LANG='en'", en); self.assertIn("RC_LANG='id'", idp)
        self.assertIn('Credits never expire', en); self.assertIn('tidak pernah hangus', idp)
        self.assertIn('content="Paste your website or Instagram link and get 3 free watermarked samples. Credit packs from $9', en)
        self.assertIn('Credits never expire', app.page('credits.html')); self.assertIn('tidak pernah hangus', app.page('credits.html'))

    def test_routes_live_under_mulai_prefix(self):
        paths = {r.resource.canonical for r in app.make_app().router.routes()}
        for pth in ('/mulai/credits', '/mulai/id/kredit', '/mulai/w/{token}', '/api/shop/credits/checkout', '/api/shop/credits/me'):
            self.assertIn(pth, paths)

    def test_config_exposes_packs(self):
        d = app.credits_public()
        self.assertEqual([(p['id'], p['usd_cents'], p['credits']) for p in d['packs']], [('starter', 900, 120), ('growth', 1900, 300), ('agency', 4900, 1000)])
        self.assertEqual(d['costs'], {'poster': 10, 'carousel': 20, 'short': 50})


if __name__ == '__main__':
    unittest.main()
