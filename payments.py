"""Rachel payment providers: Dodo (cards; global USD + Indonesian IDR-equivalent, PAYMENT_MODE=dodo since 23 Nov 2026),
Ashari (QRIS; merchant inactive since 20 Nov 2026, kept but unreachable unless PAYMENT_MODE=ashari), Midtrans (fallback), and mock."""
import base64
import datetime
import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request

import core


class PaymentError(Exception):
    pass


class Provider:
    name = 'base'
    def create_qr(self, order_id, amount_idr, expiry_minutes, **_kwargs):
        raise NotImplementedError
    def verify_notification(self, body, headers=None, raw_body=None):
        raise NotImplementedError
    def fetch_status(self, order_id, notification=None):
        raise NotImplementedError
    def notification_order_id(self, body):
        return body.get('order_id')
    def notification_event_id(self, body):
        return '%s:%s' % (body.get('transaction_id') or '', body.get('transaction_status') or '')
    def notification_status(self, body):
        return body.get('transaction_status')
    def notification_amount(self, body):
        return body.get('gross_amount')


def sig(order_id, status_code, gross_amount, server_key):
    return hashlib.sha512((str(order_id) + str(status_code) + str(gross_amount) + server_key).encode()).hexdigest()


def classify(status, fraud=None):
    status = str(status or '').lower()
    if status in ('settlement', 'succeeded') or (status == 'capture' and str(fraud or 'accept').lower() == 'accept'):
        return 'paid'
    if status in ('expire', 'expired', 'cancel', 'canceled', 'deny', 'failure', 'failed'):
        return 'failed'
    return 'pending'


class Midtrans(Provider):
    name = 'midtrans'
    def __init__(self):
        self.server_key = core.secret('MIDTRANS_SERVER_KEY')
        self.prod = core.secret('MIDTRANS_IS_PRODUCTION', 'false').lower() in ('1', 'true', 'yes')
        if not self.server_key:
            raise PaymentError('MIDTRANS_SERVER_KEY belum diisi di shop.env')
        self.api = 'https://api.midtrans.com' if self.prod else 'https://api.sandbox.midtrans.com'

    def _req(self, method, path, body=None):
        auth = base64.b64encode((self.server_key + ':').encode()).decode()
        headers = {'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json', 'Accept': 'application/json'}
        if method == 'POST' and core.secret('MIDTRANS_NOTIFICATION_URL'):
            headers['X-Override-Notification'] = core.secret('MIDTRANS_NOTIFICATION_URL')
        request = urllib.request.Request(self.api + path, method=method,
            data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            raise PaymentError('Midtrans %s: %s' % (exc.code, exc.read().decode()[:300]))

    def create_qr(self, order_id, amount_idr, expiry_minutes, **_kwargs):
        body = {'payment_type': 'qris',
            'transaction_details': {'order_id': order_id, 'gross_amount': int(amount_idr)},
            'qris': {'acquirer': core.secret('MIDTRANS_QRIS_ACQUIRER', 'gopay')},
            'custom_expiry': {'expiry_duration': int(expiry_minutes), 'unit': 'minute'},
            'item_details': [{'id': 'rachel-pack', 'price': int(amount_idr), 'quantity': 1, 'name': 'Sahira content pack'}]}
        data = self._req('POST', '/v2/charge', body)
        if str(data.get('status_code')) not in ('201', '200'):
            raise PaymentError('Midtrans charge gagal: %s' % str(data.get('status_message'))[:200])
        qr_url = next((a.get('url') for a in data.get('actions') or [] if a.get('name') == 'generate-qr-code'), None)
        return {'pay_ref': data.get('transaction_id'), 'qr_string': data.get('qr_string') or '', 'qr_url': qr_url}

    def verify_notification(self, body, headers=None, raw_body=None):
        required = ('order_id', 'status_code', 'gross_amount', 'signature_key')
        if not all(body.get(key) for key in required):
            return False, 'field kurang'
        expected = sig(body['order_id'], body['status_code'], body['gross_amount'], self.server_key)
        return hmac.compare_digest(expected, str(body['signature_key'])), 'signature'

    def fetch_status(self, order_id, notification=None):
        data = self._req('GET', '/v2/%s/status' % urllib.parse.quote(order_id))
        return {'transaction_status': data.get('transaction_status'), 'gross_amount': data.get('gross_amount'),
            'fraud_status': data.get('fraud_status'), 'status_code': data.get('status_code'),
            'transaction_id': data.get('transaction_id')}


def _iso_timestamp(value):
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return None


class Ashari(Provider):
    name = 'ashari'
    def __init__(self):
        self.api_key = core.secret('ASHARI_API_KEY')
        self.signing_secret = core.secret('ASHARI_WEBHOOK_SECRET')
        self.api = core.secret('ASHARI_API_URL', 'https://payments.ashari.tech').rstrip('/')
        if not self.api_key:
            raise PaymentError('ASHARI_API_KEY belum diisi di shop.env')

    def _req(self, method, path, body=None, idempotency_key=None):
        headers = {'Authorization': 'Bearer ' + self.api_key, 'Content-Type': 'application/json',
            'Accept': 'application/json', 'User-Agent': 'Sahira-Payments/1.0 (+https://sahira.pethalvoid.com)'}
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        request = urllib.request.Request(self.api + path, method=method,
            data=json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode() if body is not None else None,
            headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            raise PaymentError('Ashari %s: %s' % (exc.code, exc.read().decode(errors='replace')[:400]))
        except (urllib.error.URLError, ValueError) as exc:
            raise PaymentError('Ashari tidak dapat dihubungi: %s' % str(exc)[:200])
        if not payload.get('success'):
            raise PaymentError('Ashari API gagal: %s' % str(payload.get('error') or payload)[:300])
        return payload.get('data') or {}

    def create_qr(self, order_id, amount_idr, expiry_minutes, customer_email='', product_details='Sahira content pack', utm=None):
        customer = {'name': 'Pelanggan Sahira'}
        if customer_email:
            customer['email'] = str(customer_email)[:190]
        body = {'amount': int(amount_idr), 'currency': 'IDR', 'method': 'qris',
            'fee_bearer': core.secret('ASHARI_FEE_BEARER', 'merchant').lower(), 'reference': order_id,
            'customer': customer,
            'metadata': {'product': str(product_details or 'RACHEL content pack')[:200], 'source': 'rachel'},
            'expires_in': max(60, min(int(expiry_minutes) * 60, 86400))}
        if utm:
            body['metadata']['utm'] = dict(utm)
        data = self._req('POST', '/api/v1/charges', body, idempotency_key=order_id)
        qris = data.get('qris') or {}
        if not data.get('id') or not qris.get('string'):
            raise PaymentError('Ashari tidak mengembalikan charge/QRIS yang valid')
        return {'pay_ref': data['id'], 'qr_string': qris['string'], 'qr_url': qris.get('image_url'),
            'expires_at': _iso_timestamp(data.get('expires_at') or qris.get('expires_at'))}

    def verify_notification(self, body, headers=None, raw_body=None):
        if not self.signing_secret:
            return False, 'ASHARI_WEBHOOK_SECRET belum diisi'
        received = (headers or {}).get('X-Payments-Signature') or (headers or {}).get('x-payments-signature')
        if not received or raw_body is None:
            return False, 'signature header/body kurang'
        expected = 'sha256=' + hmac.new(self.signing_secret.encode(), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, str(received)), 'signature'

    def notification_order_id(self, body):
        return (body.get('data') or {}).get('reference')
    def notification_event_id(self, body):
        return str(body.get('id') or '')
    def notification_status(self, body):
        return (body.get('data') or {}).get('status')
    def notification_amount(self, body):
        return (body.get('data') or {}).get('amount')
    def fetch_status(self, order_id, notification=None):
        charge_id = str(((notification or {}).get('data') or {}).get('id') or '')
        if not charge_id:
            raise PaymentError('Webhook Ashari tidak membawa charge id')
        data = self._req('GET', '/api/v1/charges/%s/status' % urllib.parse.quote(charge_id))
        return {'transaction_status': data.get('status'), 'gross_amount': data.get('amount'),
            'fraud_status': 'accept', 'status_code': data.get('status'), 'transaction_id': data.get('id')}


class Mock(Provider):
    name = 'mock'
    def __init__(self):
        self.server_key = core.secret('MOCK_SERVER_KEY') or ('mock-' + hashlib.sha256(core.proxy_key().encode()).hexdigest()[:24])
    def create_qr(self, order_id, amount_idr, expiry_minutes, **_kwargs):
        return {'pay_ref': 'mock-' + core.new_id(8), 'qr_string': '', 'qr_url': None}
    def verify_notification(self, body, headers=None, raw_body=None):
        required = ('order_id', 'status_code', 'gross_amount', 'signature_key')
        if not all(body.get(key) for key in required):
            return False, 'field kurang'
        expected = sig(body['order_id'], body['status_code'], body['gross_amount'], self.server_key)
        return hmac.compare_digest(expected, str(body['signature_key'])), 'signature'
    def fetch_status(self, order_id, notification=None):
        row = core.db().execute('SELECT status, gross_amount FROM mock_gateway WHERE order_id=?', (order_id,)).fetchone()
        return {'transaction_status': row['status'] if row else None, 'gross_amount': row['gross_amount'] if row else None, 'fraud_status': 'accept'}
    def simulated_notification(self, order):
        gross = '%d.00' % order['amount_idr']
        body = {'transaction_time': core.fmt_time(core.now()), 'transaction_status': 'settlement',
            'transaction_id': order['pay_ref'], 'status_message': 'midtrans payment notification (MOCK)',
            'status_code': '200', 'payment_type': 'qris', 'order_id': order['id'], 'merchant_id': 'MOCK',
            'gross_amount': gross, 'fraud_status': 'accept', 'currency': 'IDR', 'acquirer': 'mock'}
        body['signature_key'] = sig(body['order_id'], body['status_code'], gross, self.server_key)
        core.db().execute('INSERT OR REPLACE INTO mock_gateway(order_id,status,gross_amount,updated_at) VALUES(?,?,?,?)',
            (order['id'], 'settlement', gross, core.now()))
        return body


# --- Dodo Payments (global card checkout, USD). Flag-gated: DODO_ENABLED=1 is required to create checkouts. ---
def dodo_enabled():
    return core.secret('DODO_ENABLED', '0') == '1' and bool(core.secret('DODO_PAYMENTS_API_KEY')) and bool(core.secret('DODO_PRODUCT_ID'))


def idr_to_usd_cents(amount_idr):
    """Explicit USD price for one IDR unit price: scaled from DODO_USD_BASE_CENTS per DODO_USD_BASE_IDR
    (owner-approved 23 Nov 2026: Rp19.000 carousel -> $2.99; poster Rp4.900 -> $0.99; video Rp29.000 -> $4.99),
    rounded UP to the next .99, never below the base."""
    base_c = int(core.secret('DODO_USD_BASE_CENTS') or 299); base_idr = int(core.secret('DODO_USD_BASE_IDR') or 19000)
    raw = max(int(amount_idr), 1) * base_c / base_idr  # exact cents
    cents = -(-int(raw) // 100) * 100 - 1        # x.99 at/above raw
    while cents < raw:
        cents += 100
    return cents


def idr_per_usd():
    """FX used for Indonesian orders paid by card via Dodo (config pricing.id_card_idr_per_usd; conservative, slightly below market)."""
    try:
        v = float((core.cfg().get('pricing') or {}).get('id_card_idr_per_usd') or 18000)
    except (TypeError, ValueError):
        v = 18000.0
    return v if 5000 <= v <= 50000 else 18000.0


def idr_fx_usd_cents(amount_idr):
    """USD equivalent of an IDR price (rounded UP to the cent, Dodo minimum $0.50). Rp19.000 @18.000 -> 106 cents.
    UNUSED since 24 Nov 2026: the ID card flow charges the same per-SKU USD list price as EN (snapshot_usd_cents)."""
    raw = max(int(amount_idr), 0) * 100 / idr_per_usd()
    cents = int(raw) if raw == int(raw) else int(raw) + 1
    return max(cents, 50)


def id_card_active():
    """Indonesian /mulai/id flow paid by card through Dodo (PAYMENT_MODE=dodo + Dodo enabled)."""
    return mode() == 'dodo' and dodo_enabled()


def approx_idr(usd_cents):
    """Display-only IDR estimate of a USD charge at pricing.id_card_idr_per_usd, rounded to the nearest Rp1.000 (299c @18k -> 54.000)."""
    return int(round(max(int(usd_cents or 0), 0) * idr_per_usd() / 100 / 1000.0)) * 1000


def approx_idr_label(usd_cents):
    """'~Rp54rb' style label for the ID page."""
    v = approx_idr(usd_cents)
    return '~Rp%drb' % (v // 1000) if v >= 1000 else '~Rp%d' % v


def id_card_min_usd_cents():
    """Minimum checkout in USD for the ID card flow = the USD price of pricing.min_order_idr (Rp19.000 -> $2.99), same as EN."""
    return idr_to_usd_cents((core.cfg().get('pricing') or {}).get('min_order_idr') or 19000)


def snapshot_usd_cents(snap):
    """USD total for a priced selection = sum(qty x per-item USD price). Same numbers the /mulai page shows."""
    lines = (snap or {}).get('lines') or []
    if not lines:
        return idr_to_usd_cents((snap or {}).get('total_idr') or 0)
    return sum(int(l['qty']) * idr_to_usd_cents(l['unit']) for l in lines)


def standard_webhook_ok(secret, headers, raw_body, tolerance=300, now=None):
    """Standard Webhooks signature (used by Dodo): base64(HMAC-SHA256(key, id.timestamp.body)), key = base64 part of whsec_..."""
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    wid, ts, sigs = h.get('webhook-id'), h.get('webhook-timestamp'), h.get('webhook-signature')
    if not (secret and wid and ts and sigs and raw_body is not None):
        return False, 'signature header/body/secret kurang'
    try:
        if abs((now or core.now()) - int(ts)) > tolerance:
            return False, 'timestamp di luar toleransi'
        key = base64.b64decode(secret.split('_', 1)[1] if secret.startswith('whsec_') else secret)
    except (ValueError, TypeError):
        return False, 'secret/timestamp tidak valid'
    signed = ('%s.%s.' % (wid, ts)).encode() + raw_body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for part in str(sigs).split():
        if part.startswith('v1,') and hmac.compare_digest(part[3:], expected):
            return True, 'signature'
    return False, 'signature mismatch'


class Dodo(Provider):
    name = 'dodo'

    def __init__(self):
        self.api_key = core.secret('DODO_PAYMENTS_API_KEY')
        self.base = 'https://live.dodopayments.com' if core.secret('DODO_LIVE', '0') == '1' else 'https://test.dodopayments.com'
        self.product_id = core.secret('DODO_PRODUCT_ID')
        self.webhook_secret = core.secret('DODO_WEBHOOK_SECRET')

    def _req(self, method, path, body=None):
        if not self.api_key:
            raise PaymentError('DODO_PAYMENTS_API_KEY belum diisi')
        req = urllib.request.Request(self.base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={'Authorization': 'Bearer ' + self.api_key, 'Content-Type': 'application/json', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise PaymentError('Dodo HTTP %s' % e.code) from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise PaymentError('Dodo network error: %s' % type(e).__name__) from None

    def create_qr(self, order_id, amount_idr, expiry_minutes, customer_email='', product_details='Sahira content pack', utm=None, usd_cents=None, language='en'):
        """Same interface as QRIS providers; returns a hosted checkout URL (qr_url) instead of a QR string."""
        if not dodo_enabled():
            raise PaymentError('Dodo dinonaktifkan (DODO_ENABLED!=1)')
        cents = int(usd_cents) if usd_cents else idr_to_usd_cents(amount_idr)
        base_url = core.cfg()['base_url'].rstrip('/')
        body = {'product_cart': [{'product_id': self.product_id, 'quantity': 1, 'amount': cents}],
                'metadata': {'order_id': order_id, 'amount_idr': str(int(amount_idr)), 'usd_cents': str(cents), 'source': 'rachel'},
                'return_url': '%s/order/%s' % (base_url, order_id), 'cancel_url': '%s/order/%s' % (base_url, order_id),
                # Global pivot (Nov 4 2026): always charge in USD (no adaptive local-currency markup), English checkout UI.
                'billing_currency': core.secret('DODO_BILLING_CURRENCY', 'USD') or None,
                'customization': {'force_language': core.secret('DODO_ID_LANGUAGE', 'en') if language == 'id' else 'en'}}
        if customer_email:
            body['customer'] = {'email': str(customer_email)[:190], 'name': str(customer_email).split('@')[0][:60] or 'Sahira customer'}
        data = self._req('POST', '/checkouts', body)
        if not data.get('session_id') or not str(data.get('checkout_url') or '').startswith('https://'):
            raise PaymentError('Dodo tidak mengembalikan checkout_url yang valid')
        return {'pay_ref': data['session_id'], 'qr_string': None, 'qr_url': data['checkout_url'],
                'expires_at': core.now() + max(30, int(expiry_minutes)) * 60}

    def create_pack_checkout(self, purchase_id, pack, customer_email='', lang='en'):
        """Credit pack checkout (27 Nov 2026): the pack's own fixed-price Dodo product (config credits.packs[].dodo_product_id),
        or the PWYW product at the pack price when no dedicated product is configured. Returns {pay_ref, checkout_url}."""
        if not dodo_enabled():
            raise PaymentError('Dodo dinonaktifkan (DODO_ENABLED!=1)')
        cents = int(pack['usd_cents'])
        item = {'product_id': pack.get('dodo_product_id') or self.product_id, 'quantity': 1}
        if not pack.get('dodo_product_id'):
            item['amount'] = cents
        base_url = core.cfg()['base_url'].rstrip('/')
        back = '%s/%s?p=%s' % (base_url, 'mulai/id/kredit' if lang == 'id' else 'mulai/credits', purchase_id)
        body = {'product_cart': [item],
                'metadata': {'purchase_id': purchase_id, 'pack_id': pack['id'], 'credits': str(int(pack['credits'])), 'usd_cents': str(cents), 'source': 'rachel-credits'},
                'return_url': back, 'cancel_url': back,
                'billing_currency': core.secret('DODO_BILLING_CURRENCY', 'USD') or None,
                'customization': {'force_language': 'en'}}
        if customer_email:
            body['customer'] = {'email': str(customer_email)[:190], 'name': str(customer_email).split('@')[0][:60] or 'Sahira customer'}
        data = self._req('POST', '/checkouts', body)
        if not data.get('session_id') or not str(data.get('checkout_url') or '').startswith('https://'):
            raise PaymentError('Dodo tidak mengembalikan checkout_url yang valid')
        return {'pay_ref': data['session_id'], 'checkout_url': data['checkout_url']}

    def fetch_pack_payment(self, notification):
        """Re-check a credit-pack payment with the Dodo API (never trust the webhook body alone)."""
        pid = str(((notification or {}).get('data') or {}).get('payment_id') or '')
        if not pid:
            raise PaymentError('Webhook Dodo tidak membawa payment_id')
        p = self._req('GET', '/payments/' + urllib.parse.quote(pid, safe=''))
        return {'status': p.get('status'), 'currency': p.get('currency'), 'total_amount': p.get('total_amount'),
                'metadata': p.get('metadata') or {}, 'payment_id': pid}

    def notification_order_id(self, body):
        meta = (body.get('data') or {}).get('metadata') or {}
        return meta.get('order_id') or meta.get('purchase_id')

    def verify_notification(self, body, headers=None, raw_body=None):
        return standard_webhook_ok(self.webhook_secret, headers, raw_body)

    def notification_event_id(self, body):
        d = body.get('data') or {}
        return '%s:%s' % (d.get('payment_id') or '', body.get('type') or '')

    def notification_status(self, body):
        return body.get('type')

    def notification_amount(self, body):
        return (body.get('data') or {}).get('total_amount')

    def fetch_status(self, order_id, notification=None):
        """Re-check the payment with Dodo. gross_amount is reported in IDR (the order's amount) only when the
        USD charge exactly matches the cents we asked for, so the generic amount check in app.py stays valid."""
        pid = str(((notification or {}).get('data') or {}).get('payment_id') or '')
        if not pid:
            raise PaymentError('Webhook Dodo tidak membawa payment_id')
        p = self._req('GET', '/payments/' + urllib.parse.quote(pid, safe=''))
        o = core.db().execute('SELECT amount_idr, package_snapshot FROM orders WHERE id=?', (order_id,)).fetchone()
        meta = p.get('metadata') or {}
        snap = json.loads(o['package_snapshot'] or '{}') if o else {}
        if snap.get('usd_cents'):  # the exact cents this order's checkout asked for (global list price or IDR equivalent)
            want = int(snap['usd_cents'])
        else:
            want = snapshot_usd_cents(snap) if snap.get('lines') else (idr_to_usd_cents(o['amount_idr']) if o else None)
        same = (o is not None and meta.get('order_id') == order_id and str(p.get('currency') or '').upper() == 'USD'
                and int(p.get('total_amount') or -1) >= want)
        return {'transaction_status': p.get('status'), 'gross_amount': (o['amount_idr'] if same else -1),
                'fraud_status': 'accept', 'transaction_id': pid}


def mode():
    return (core.secret('PAYMENT_MODE') or 'mock').lower()


def readiness():
    selected = mode()
    midtrans_key = bool(core.secret('MIDTRANS_SERVER_KEY'))
    midtrans_production = core.secret('MIDTRANS_IS_PRODUCTION', 'false').lower() in ('1', 'true', 'yes')
    ashari_key = bool(core.secret('ASHARI_API_KEY'))
    ashari_webhook = bool(core.secret('ASHARI_WEBHOOK_SECRET'))
    dodo_ready = dodo_enabled() and bool(core.secret('DODO_WEBHOOK_SECRET'))
    return {'mode': selected, 'dodo_ready': dodo_ready, 'ashari_api_key_configured': ashari_key,
        'ashari_webhook_configured': ashari_webhook, 'midtrans_server_key_configured': midtrans_key,
        'midtrans_production': midtrans_production,
        'live_checkout_ready': ((selected == 'dodo' and dodo_ready) or (selected == 'ashari' and ashari_key and ashari_webhook) or
                                (selected == 'midtrans' and midtrans_key and midtrans_production))}


def provider(name=None):
    name = (name or mode()).lower()
    if name == 'ashari':
        return Ashari()
    if name == 'midtrans':
        return Midtrans()
    if name == 'dodo':
        return Dodo()
    return Mock()
