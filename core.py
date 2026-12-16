"""RACHEL self-serve shop: shared config, SQLite schema, spend ledger, OpenRouter proxy client."""
import json, os, sqlite3, time, secrets, hashlib, re, datetime, threading
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo('Asia/Jakarta')

def _load_env_file(path):
    try:
        with open(path) as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, _, v = line.partition('=')
                v = re.split(r'\s+#', v, 1)[0]          # allow inline comments
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))
    except OSError:
        pass

ENV_FILE = os.environ.get('SHOP_ENV_FILE', os.path.join(HERE, 'shop.env'))
_load_env_file(ENV_FILE)

DATA_DIR = os.environ.get('SHOP_DATA_DIR', os.path.join(HERE, 'data'))
DB_PATH = os.path.join(DATA_DIR, 'shop.db')
FILES_DIR = os.path.join(DATA_DIR, 'files')
CHECKOUT_PAUSE_FILE = os.path.join(DATA_DIR, 'checkout-paused.txt')
os.makedirs(FILES_DIR, exist_ok=True)

def checkout_available():
    if secret('SHOP_CHECKOUT_PAUSED') == '1':
        return False
    if os.path.exists(CHECKOUT_PAUSE_FILE) and now() - os.path.getmtime(CHECKOUT_PAUSE_FILE) < 120:
        return False
    try:
        rem = remaining_usd()
        ready = rem is not None and rem >= 0.5
    except Exception:
        ready = False
    if ready and os.path.exists(CHECKOUT_PAUSE_FILE):
        os.unlink(CHECKOUT_PAUSE_FILE)
    return ready

def pause_checkout(reason):
    with open(CHECKOUT_PAUSE_FILE, 'w') as f:
        f.write(str(reason)[:300])
PROXY_URL = os.environ.get('SHOP_PROXY_URL', 'https://n8n.pethalvoid.com/webhook/rachel-shop-proxy')

def brand_name():
    """Single source of truth for the product brand shown to customers (config brand.name; rename = one change)."""
    return str((cfg().get('brand') or {}).get('name') or 'Rachel')

def cfg():
    with open(os.environ.get('SHOP_CONFIG', os.path.join(HERE, 'config.json'))) as f:
        return json.load(f)

def secret(name, default=''):
    return os.environ.get(name, default).strip()

def proxy_key():
    k = secret('RACHEL_SHOP_KEY')
    if not k and secret('RACHEL_SHOP_KEY_FILE'):
        try:
            k = open(secret('RACHEL_SHOP_KEY_FILE')).read().strip()
        except OSError:
            k = ''
    return k

def now():
    return time.time()

def today():
    # OpenRouter's daily key limit resets at 00:00 UTC (07:00 WIB): the spend ledger uses the same day boundary.
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')

def fmt_time(ts):
    return datetime.datetime.fromtimestamp(ts, TZ).strftime('%d %b %Y %H:%M WIB')

def new_id(n=12):
    return secrets.token_urlsafe(n).replace('-', 'x').replace('_', 'y')

def rupiah(n):
    return 'Rp' + format(int(n), ',').replace(',', '.')

SCHEMA = """
PRAGMA journal_mode=WAL;
-- Model 2: each customer can authenticate once, own subscriptions, and consume
-- plan quotas without manual account management.
CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS login_otps (
  id TEXT PRIMARY KEY, email TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at REAL NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0, consumed_at REAL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_login_otps_email ON login_otps(email, expires_at);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, account_id TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires_at REAL NOT NULL,
  revoked_at REAL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_sessions_account ON sessions(account_id, expires_at);
CREATE TABLE IF NOT EXISTS customers (
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, account_id TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS businesses (
  id TEXT PRIMARY KEY, customer_id TEXT, source_url TEXT NOT NULL, source_key TEXT NOT NULL, profile TEXT NOT NULL,
  assets TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_biz_key ON businesses(source_key);
CREATE TABLE IF NOT EXISTS autofill_cache (
  source_key TEXT PRIMARY KEY, data TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS previews (
  id TEXT PRIMARY KEY, business_id TEXT, email TEXT, ip_hash TEXT, day TEXT NOT NULL, source_url TEXT,
  status TEXT NOT NULL, error TEXT, items TEXT, cost_usd REAL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_prev_day ON previews(day);
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, business_id TEXT NOT NULL, preview_id TEXT,
  kind TEXT NOT NULL DEFAULT 'one_time', subscription_id TEXT, package TEXT NOT NULL, package_snapshot TEXT NOT NULL,
  amount_idr INTEGER NOT NULL, status TEXT NOT NULL, tts_provider TEXT,
  pay_provider TEXT NOT NULL, pay_ref TEXT, pay_qr_string TEXT, pay_qr_url TEXT, is_test INTEGER DEFAULT 0, pay_expires_at REAL, paid_at REAL,
  progress TEXT, error TEXT, gen_started_at REAL, gen_finished_at REAL, cost_usd REAL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS payment_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, provider TEXT NOT NULL, event_id TEXT, status TEXT,
  amount INTEGER, raw TEXT, created_at REAL NOT NULL, UNIQUE(provider, event_id));
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL, attempts INTEGER DEFAULT 0,
  run_after REAL DEFAULT 0, last_error TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS order_items (
  order_id TEXT NOT NULL, idx INTEGER NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, data TEXT,
  PRIMARY KEY(order_id, idx));
CREATE TABLE IF NOT EXISTS downloads (
  token TEXT PRIMARY KEY, order_id TEXT NOT NULL, path TEXT NOT NULL, expires_at REAL NOT NULL, created_at REAL NOT NULL,
  hits INTEGER DEFAULT 0, emailed_at REAL);
CREATE TABLE IF NOT EXISTS spend (
  id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT, model TEXT, usd REAL NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_spend_day ON spend(day, kind);
CREATE TABLE IF NOT EXISTS mock_gateway (order_id TEXT PRIMARY KEY, status TEXT, gross_amount TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS subscription_waitlist (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, order_id TEXT, business_url TEXT, product TEXT DEFAULT 'autopost',
  ip TEXT, created_at REAL NOT NULL, UNIQUE(email, order_id));
CREATE TABLE IF NOT EXISTS subscriptions (
  id TEXT PRIMARY KEY, account_id TEXT NOT NULL, plan_id TEXT NOT NULL, status TEXT NOT NULL,
  provider TEXT NOT NULL, provider_subscription_id TEXT, current_period_start REAL NOT NULL, current_period_end REAL NOT NULL,
  cancel_at_period_end INTEGER NOT NULL DEFAULT 0, metadata TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(provider, provider_subscription_id));
CREATE INDEX IF NOT EXISTS ix_subscriptions_account ON subscriptions(account_id, status, current_period_end);
CREATE TABLE IF NOT EXISTS subscription_cycles (
  id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL, starts_at REAL NOT NULL, ends_at REAL NOT NULL,
  quotas TEXT NOT NULL, usage TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(subscription_id, starts_at));
CREATE INDEX IF NOT EXISTS ix_subscription_cycles_window ON subscription_cycles(subscription_id, starts_at, ends_at);
CREATE TABLE IF NOT EXISTS subscription_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id TEXT, provider TEXT NOT NULL, event_id TEXT NOT NULL,
  event_type TEXT NOT NULL, status TEXT, raw TEXT, created_at REAL NOT NULL,
  UNIQUE(provider, event_id));
CREATE INDEX IF NOT EXISTS ix_subscription_events_subscription ON subscription_events(subscription_id, created_at);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, level TEXT, msg TEXT, created_at REAL NOT NULL);
"""

_local = threading.local()

def db():
    c = getattr(_local, 'c', None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA busy_timeout=30000')
        _local.c = c
    return c

def init_db():
    db().executescript(SCHEMA)
    migrate_db()

def migrate_db():
    """Idempotent additive migrations (ADD COLUMN only; never drops or rewrites data)."""
    for table in ('orders', 'previews'):  # optional Script mode (23 Nov 2026): JSON, see script_mode.py; NULL = normal link flow
        cols_t = {r[1] for r in db().execute('PRAGMA table_info(%s)' % table)}
        if cols_t and 'script' not in cols_t:
            try:
                db().execute('ALTER TABLE %s ADD COLUMN script TEXT' % table)
            except Exception as e:
                if 'duplicate column' not in str(e).lower():
                    raise
    cols = {r[1] for r in db().execute('PRAGMA table_info(orders)')}
    if 'utm' not in cols:
        try:
            db().execute('ALTER TABLE orders ADD COLUMN utm TEXT')  # JSON: utm_source/medium/campaign/content/term + fbclid
        except Exception as e:
            if 'duplicate column' not in str(e).lower():
                raise

def log(ref, msg, level='info'):
    print('[%s] %s %s' % (level, ref or '-', msg), flush=True)
    try:
        db().execute('INSERT INTO events(ref,level,msg,created_at) VALUES(?,?,?,?)', (ref, level, str(msg)[:2000], now()))
    except Exception:
        pass

def add_spend(kind, ref, model, usd):
    if usd:
        db().execute('INSERT INTO spend(day,kind,ref,model,usd,created_at) VALUES(?,?,?,?,?,?)', (today(), kind, ref, model, float(usd), now()))

def spent_today(kind=None):
    if kind:
        r = db().execute('SELECT COALESCE(SUM(usd),0) s FROM spend WHERE day=? AND kind=?', (today(), kind)).fetchone()
    else:
        r = db().execute('SELECT COALESCE(SUM(usd),0) s FROM spend WHERE day=?', (today(),)).fetchone()
    return float(r['s'])

def source_key(url):
    s = (url or '').strip().lower()
    m = re.match(r'^@([a-z0-9._]{1,30})/?$', s) or re.match(r'^(?:https?://)?(?:(?:www|m)\.)?(?:instagram\.com|instagr\.am)/@?([a-z0-9._]{1,30})', s)
    if m:
        return 'ig:' + m.group(1).strip('.')
    s = re.sub(r'^https?://', '', s).split('#')[0].split('?')[0].rstrip('/')
    s = re.sub(r'^www\.', '', s)
    return 'web:' + s

def hash_ip(ip):
    return hashlib.sha256(('rachel-shop:' + (ip or '')).encode()).hexdigest()[:24]

# ---------------- OpenRouter via n8n proxy (key stays inside n8n credentials) ----------------
import urllib.request

def _proxy(payload, timeout=260):
    key = proxy_key()
    if len(key) < 16:
        raise RuntimeError('RACHEL_SHOP_KEY belum diatur')
    req = urllib.request.Request(PROXY_URL, data=json.dumps(payload).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'x-rachel-key': key, 'User-Agent': 'rachel-shop/1'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode() or '{}')
        except Exception:
            return {'ok': False, 'error': 'proxy http %s' % e.code}

_budget_cache = {'t': 0, 'v': None}
_credits_cache = {'t': 0, 'v': None}

def openrouter_budget(max_age=None):
    max_age = cfg()['budget']['budget_cache_seconds'] if max_age is None else max_age
    if _budget_cache['v'] and now() - _budget_cache['t'] < max_age:
        return _budget_cache['v']
    d = _proxy({'op': 'budget'}, timeout=30)
    if d.get('ok'):
        _budget_cache.update(t=now(), v=d)
    return d

def openrouter_credits(max_age=None):
    max_age = cfg()['budget']['budget_cache_seconds'] if max_age is None else max_age
    if _credits_cache['v'] and now() - _credits_cache['t'] < max_age:
        return _credits_cache['v']
    d = _proxy({'op': 'credits'}, timeout=30)
    if d.get('ok'):
        _credits_cache.update(t=now(), v=d)
    return d

def remaining_usd():
    key = openrouter_budget()
    account = openrouter_credits()
    if (not key.get('ok') or key.get('limit_remaining') is None or
            not account.get('ok') or account.get('total_credits') is None or account.get('total_usage') is None):
        return None
    # Image API refuses requests when the account balance is at or below $1.
    account_usable = float(account['total_credits']) - float(account['total_usage']) - 1.0
    return min(float(key['limit_remaining']), account_usable)

def llm(model, messages, kind, ref, max_tokens=1500, temperature=0.7, json_mode=True, schema=None):
    if re.search(r'anthropic|claude', model, re.I):
        raise RuntimeError('model not allowed')
    p = {'op': 'chat', 'model': model, 'messages': messages, 'max_tokens': max_tokens, 'temperature': temperature}
    if schema:
        p['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'rachel_shop', 'strict': True, 'schema': schema}}
    elif json_mode:
        p['response_format'] = {'type': 'json_object'}
    last = None
    for attempt in range(3):
        d = _proxy(p, timeout=200)
        u = d.get('usage') or {}
        add_spend(kind, ref, model, u.get('cost') or 0)
        if d.get('ok') and d.get('content'):
            txt = d['content'].strip()
            if not json_mode and not schema:
                return txt, u
            txt = re.sub(r'^```(?:json)?|```$', '', txt, flags=re.M).strip()
            m = re.search(r'\{.*\}', txt, re.S)
            try:
                return json.loads(m.group(0) if m else txt), u
            except Exception as e:
                last = 'invalid JSON from LLM'
                continue
        last = d.get('error') or d.get('status') or 'llm error'
        if 'insufficient credits' in str(last).lower():
            raise RuntimeError('Insufficient credits: OpenRouter account balance is depleted')
        time.sleep(3 + attempt * 4)
    raise RuntimeError('LLM gagal: %s' % str(last)[:200])

def gen_image(model, prompt, kind, ref, aspect='4:5', resolution=None, refs=None, seed=None):
    import base64
    p = {'op': 'image', 'model': model, 'prompt': prompt, 'aspect_ratio': aspect}
    if resolution: p['resolution'] = resolution
    if refs: p['input_references'] = refs
    if seed: p['seed'] = seed
    last = None
    for attempt in range(3):
        d = _proxy(p, timeout=260)
        u = d.get('usage') or {}
        add_spend(kind, ref, model, u.get('cost') or (cfg()['models']['est_cost_usd']['image'] if d.get('ok') and not u else 0))
        if d.get('ok'):
            if d.get('b64'):
                return base64.b64decode(d['b64']), u
            if d.get('url'):
                with urllib.request.urlopen(d['url'], timeout=60) as r:
                    return r.read(), u
        last = d.get('error') or 'image error'
        if 'insufficient credits' in str(last).lower():
            raise RuntimeError('Insufficient credits: OpenRouter account balance is depleted')
        if refs and attempt == 0:
            p.pop('input_references', None)  # some refs (expired CDN URLs) can be rejected: retry without
        time.sleep(4 + attempt * 6)
    raise RuntimeError('Gambar gagal: %s' % str(last)[:200])

def gen_video_clip(model, prompt, kind, ref, duration=6, first_frame_url=None, resolution='720p', timeout_s=900):
    p = {'op': 'video_submit', 'model': model, 'prompt': prompt, 'duration': duration, 'resolution': resolution}
    if first_frame_url: p['first_frame_url'] = first_frame_url
    d = _proxy(p, timeout=120)
    if not d.get('ok') or not d.get('id'):
        raise RuntimeError('Video AI gagal dikirim: %s' % str(d.get('error') or d.get('status'))[:200])
    jid = d['id']
    t0 = now()
    while now() - t0 < timeout_s:
        time.sleep(20)
        s = _proxy({'op': 'video_poll', 'id': jid}, timeout=60)
        st = str(s.get('job_status') or '')
        if st in ('failed', 'cancelled', 'expired'):
            raise RuntimeError('Video AI %s: %s' % (st, str(s.get('error'))[:160]))
        if st == 'completed':
            cost = s.get('cost') or (s.get('usage') or {}).get('cost')
            est = cfg()['models']['est_cost_usd'].get('video_per_second', {}).get(model, 0.1) * duration
            add_spend(kind, ref, model, cost if cost else est)
            key = proxy_key()
            req = urllib.request.Request(PROXY_URL, data=json.dumps({'op': 'video_content', 'id': jid}).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'x-rachel-key': key, 'User-Agent': 'rachel-shop/1'})
            with urllib.request.urlopen(req, timeout=320) as r:
                data = r.read()
            if len(data) < 10000:
                raise RuntimeError('Video AI kosong')
            return data, {'cost': cost, 'estimated': not cost, 'job': jid}
    raise RuntimeError('Video AI timeout')

def price_selection(sel, enforce_min=True):
    """Server-side price for a builder selection. -> (snapshot dict, error str|None)."""
    c = cfg(); P = c['pricing']
    sel = dict(sel or {})
    # Dual-ICP formats (carousel/screenshot/static/review/copy/video) map onto the existing SKUs
    # only when the client did not already send poster/carousel/shorts counts.
    if sel.get('output_formats') and not int(sel.get('poster') or 0) and not int(sel.get('carousel') or 0) and not (sel.get('shorts') or []):
        import icp
        mapped = icp.selection_from_formats(sel.get('output_formats'))
        sel['carousel'] = mapped['carousel']
        sel['shorts'] = mapped['shorts']
    try:
        poster = int(sel.get('poster') or 0); carousel = int(sel.get('carousel') or 0)
    except (TypeError, ValueError):
        return None, 'Jumlah tidak valid'
    shorts = [str(x).lower() for x in (sel.get('shorts') or [])]
    if any(f not in c['funnels'] for f in shorts):
        return None, 'Tipe funnel video tidak dikenal'
    if poster and not (c.get('formats') or {}).get('poster', True):
        return None, 'Posters are no longer offered. Choose a carousel or a short video.'  # 11 Dec 2026 (owner): 2 formats only
    if not (0 <= poster <= P['max_posters']) or not (0 <= carousel <= P['max_carousels']):
        return None, 'Jumlah poster/carousel melebihi batas (%d poster, %d carousel)' % (P['max_posters'], P['max_carousels'])
    if len(shorts) > P['max_shorts']:
        return None, 'Maksimal %d video per pesanan' % P['max_shorts']
    lines = []
    if poster: lines.append({'kind': 'poster', 'qty': poster, 'unit': P['poster_idr'], 'subtotal': poster * P['poster_idr']})
    if carousel: lines.append({'kind': 'carousel', 'qty': carousel, 'unit': P['carousel_idr'], 'subtotal': carousel * P['carousel_idr']})
    if shorts: lines.append({'kind': 'short', 'qty': len(shorts), 'unit': P['short_idr'], 'subtotal': len(shorts) * P['short_idr']})
    total = sum(l['subtotal'] for l in lines)
    if total <= 0:
        return None, 'Pilih minimal satu konten'
    if enforce_min and total < P['min_order_idr']:
        return None, 'Minimal pesanan %s (sekarang %s)' % (rupiah(P['min_order_idr']), rupiah(total))
    return {'poster': poster, 'carousel': carousel, 'shorts': shorts, 'lines': lines, 'total_idr': total,
            'carousel_slides': P['carousel_slides'], 'name': ('%d poster · ' % poster if poster else '') + '%d carousel · %d video' % (carousel, len(shorts))}, None
