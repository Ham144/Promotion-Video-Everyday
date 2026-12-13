"""Meta Conversions API: server-side Purchase (dedup with browser fbq eventID = order id). Non-blocking, never logs the token."""
import hashlib, json, os, threading, time, urllib.parse, urllib.request
import core

CTX_DIR = os.path.join(core.FILES_DIR, 'capi_ctx')

def _h(v):
    v = str(v or '').strip().lower()
    return hashlib.sha256(v.encode()).hexdigest() if v else None

def save_ctx(order_id, r, utm=None):
    """Called at checkout: store client IP / UA / fbp / fbc for this order (small JSON file, no DB schema change)."""
    try:
        ip = (r.headers.get('X-Forwarded-For') or '').split(',')[0].strip() or (r.remote or '')
        fbp = r.cookies.get('_fbp') or ''
        fbc = r.cookies.get('_fbc') or ''
        fbclid = (utm or {}).get('fbclid') or ''
        if not fbc and fbclid:
            fbc = 'fb.1.%d.%s' % (int(time.time() * 1000), fbclid)
        os.makedirs(CTX_DIR, exist_ok=True)
        with open(os.path.join(CTX_DIR, order_id + '.json'), 'w') as f:
            json.dump({'ip': ip[:64], 'ua': (r.headers.get('User-Agent') or '')[:400], 'fbp': fbp[:200], 'fbc': fbc[:300]}, f)
    except Exception as e:
        core.log(order_id, 'capi ctx save failed: %s' % str(e)[:120], 'warn')

def load_ctx(order_id):
    try:
        return json.load(open(os.path.join(CTX_DIR, order_id + '.json')))
    except Exception:
        return {}

def eligible(o):
    return o['kind'] == 'one_time' and not o['is_test'] and int(o['amount_idr'] or 0) > 0

def build_payload(o, email, ctx, base_url, test_code=''):
    ud = {}
    if _h(email): ud['em'] = [_h(email)]
    if ctx.get('ip'): ud['client_ip_address'] = ctx['ip']
    if ctx.get('ua'): ud['client_user_agent'] = ctx['ua']
    if ctx.get('fbp'): ud['fbp'] = ctx['fbp']
    if ctx.get('fbc'): ud['fbc'] = ctx['fbc']
    ev = {'event_name': 'Purchase', 'event_time': int(o['paid_at'] or time.time()), 'event_id': o['id'],
          'action_source': 'website', 'event_source_url': base_url.rstrip('/') + '/order/' + o['id'],
          'user_data': ud, 'custom_data': {'value': int(o['amount_idr']), 'currency': 'IDR', 'content_type': 'product', 'order_id': o['id']}}
    p = {'data': json.dumps([ev])}
    if test_code: p['test_event_code'] = test_code
    return p

def _send(o, email):
    pid = core.secret('META_PIXEL_ID'); tok = core.secret('META_CAPI_TOKEN')
    if not pid or not tok:
        core.log(o['id'], 'capi skipped: META_PIXEL_ID/META_CAPI_TOKEN not set', 'warn'); return
    p = build_payload(o, email, load_ctx(o['id']), core.cfg()['base_url'], core.secret('META_CAPI_TEST_CODE'))
    p['access_token'] = tok
    try:
        req = urllib.request.Request('https://graph.facebook.com/v21.0/%s/events' % pid, data=urllib.parse.urlencode(p).encode(), method='POST')
        with urllib.request.urlopen(req, timeout=8) as resp:
            core.log(o['id'], 'capi Purchase sent: %s' % resp.read().decode()[:200])
    except urllib.error.HTTPError as e:
        core.log(o['id'], 'capi Purchase HTTP %s: %s' % (e.code, e.read().decode()[:300]), 'error')
    except Exception as e:
        core.log(o['id'], 'capi Purchase failed: %s' % str(e)[:200], 'error')

def send_purchase(o):
    """Fire-and-forget. o = orders row (paid_at may be stale; re-read)."""
    try:
        row = core.db().execute('SELECT * FROM orders WHERE id=?', (o['id'],)).fetchone()
        if not row or not eligible(row): return
        c = core.db().execute('SELECT email FROM customers WHERE id=?', (row['customer_id'],)).fetchone()
        threading.Thread(target=_send, args=(dict(row), c['email'] if c else ''), daemon=True).start()
    except Exception as e:
        core.log(o['id'], 'capi schedule failed: %s' % str(e)[:160], 'error')
