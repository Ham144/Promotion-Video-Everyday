"""Sahira automation (12 Dec 2026): scheduler CSV exports + per-customer signed webhook.
Sahira never posts to social platforms and never stores social tokens. It hands ready-to-post content to the
customer's own tools (Buffer / Metricool CSV, or a webhook into Zapier / Make / n8n). Cost to us: $0.
"""
import csv, datetime, hashlib, hmac, http.client, io, ipaddress, json, os, re, secrets, socket, ssl, threading, time, urllib.parse, zipfile
import core

MEDIA_DAYS = 30                      # public media links are kept valid at least this long once exported/delivered
RETRY_DELAYS = (10, 60, 300)         # seconds after failure 1, 2, 3 -> 1 try + 3 retries
HTTP_TIMEOUT = 10
ALLOWED_PORTS = (443, 8443)

# suggested posting times per platform (wall-clock, the customer's scheduler timezone applies)
PLAT_TIME = {'linkedin': '09:00', 'x': '10:30', 'facebook': '12:00', 'youtube': '17:00', 'instagram': '18:00', 'tiktok': '19:00'}
PLAT_ORDER = ['linkedin', 'x', 'facebook', 'youtube', 'instagram', 'tiktok']
HASHTAG_PLATFORMS = ('instagram', 'facebook', 'tiktok')

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_webhooks (
  account_id TEXT PRIMARY KEY, url TEXT NOT NULL, secret TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS webhook_deliveries (
  id INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL, order_id TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'order',
  status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at REAL, http_status INTEGER, error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(account_id, order_id, kind));
CREATE INDEX IF NOT EXISTS ix_whd_due ON webhook_deliveries(status, next_attempt_at);
"""
_inited = False
def init():
    """Idempotent, additive only (CREATE IF NOT EXISTS)."""
    global _inited
    if _inited:
        return
    core.db().executescript(SCHEMA)
    _inited = True

# ---------------------------------------------------------------- text helpers
_EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_URL_RE = re.compile(r'(?i)\b(?:https?://|www\.)\S+|\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|co|ai|app|dev|id|me|us|uk|au|ly|gl|link|store|shop|xyz|info|site|online|page)\b(?:/\S*)?')
def strip_urls(text):
    """Brand rule: captions never contain URLs (or e-mail addresses)."""
    t = str(text or '')
    t = _EMAIL_RE.sub('', t)
    t = _URL_RE.sub('', t)
    t = re.sub(r'[ \t]{2,}', ' ', t)
    t = re.sub(r' +([,.;:!?])', r'\1', t)
    t = re.sub(r'[ \t]+\n', '\n', t)
    return t.strip()

def _cut(s, n):
    s = str(s or '')
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'

def _cut_words(s, n):
    s = str(s or '')
    if len(s) <= n:
        return s
    c = s[:n].rsplit(' ', 1)[0]
    return (c or s[:n]).rstrip(' ,.;:-—')

# ---------------------------------------------------------------- order data -> posts
def business_name(order_id):
    try:
        o = core.db().execute('SELECT business_id FROM orders WHERE id=?', (order_id,)).fetchone()
        p = json.loads(core.db().execute('SELECT profile FROM businesses WHERE id=?', (o['business_id'],)).fetchone()['profile'] or '{}')
        prof = p.get('profile') if isinstance(p.get('profile'), dict) else p
        return str(prof.get('business_name') or p.get('business_name') or '').strip()
    except Exception:
        return ''

def media_token(order_id):
    """Download token whose media links stay valid >= MEDIA_DAYS. None if the order has no (unexpired) download."""
    db = core.db()
    dl = db.execute('SELECT * FROM downloads WHERE order_id=? ORDER BY created_at DESC LIMIT 1', (order_id,)).fetchone()
    if not dl or core.now() > dl['expires_at']:
        return None
    want = core.now() + MEDIA_DAYS * 86400
    if dl['expires_at'] < want:
        db.execute('UPDATE downloads SET expires_at=? WHERE token=?', (want, dl['token']))
    return dl['token']

def media_valid_until(order_id):
    r = core.db().execute('SELECT MAX(expires_at) e FROM downloads WHERE order_id=?', (order_id,)).fetchone()
    return r['e'] if r and r['e'] else None

def _slide_key(f):
    m = re.search(r'slide(\d+)\.', f)
    return int(m.group(1)) if m else 999

def _items(order_id):
    out = []
    for row in core.db().execute("SELECT idx,kind,data FROM order_items WHERE order_id=? AND status='done' AND idx>=0 ORDER BY idx", (order_id,)):
        try:
            d = json.loads(row['data'] or '{}')
        except ValueError:
            continue
        out.append({'idx': row['idx'], 'kind': row['kind'], 'd': d})
    return out

def _item_posts(order_id, it, base, token, day):
    d = it['d']; kind = it['kind']; files = d.get('files') or []
    pl = d.get('platforms') or {}
    title = str(d.get('title') or '').strip()
    tags = str(pl.get('hashtags') or d.get('hashtags') or '').strip()
    def url(rel):
        return '%s/mulai/m/%s/%s' % (base, token, urllib.parse.quote(rel, safe='/'))
    mp4 = next((f for f in files if f.lower().endswith('.mp4')), None)
    pdf = next((f for f in files if f.lower().endswith('.pdf')), None)
    imgs = sorted([f for f in files if re.search(r'slide\d+\.(png|jpe?g)$', f, re.I)], key=_slide_key)
    if not imgs and kind in ('poster',):
        imgs = [f for f in files if f.lower().endswith(('.png', '.jpg', '.jpeg'))][:1]
    def caption(p):
        txt = pl.get(p)
        if p == 'tiktok':
            txt = pl.get('instagram') or d.get('caption')
        if p == 'youtube':
            txt = pl.get('youtube_description')
        if not txt and p == 'instagram':
            txt = d.get('caption')
        txt = strip_urls(txt)
        if txt and tags and p in HASHTAG_PLATFORMS and '#' not in txt:
            txt = txt + '\n\n' + strip_urls(tags)
        return txt
    posts = []
    def add(p, media_type, rels, alt, ptitle=''):
        cap = caption(p)
        if not cap and not ptitle:
            return
        t = PLAT_TIME[p]
        posts.append({'order_id': order_id, 'item_index': it['idx'], 'item_type': kind, 'platform': p, 'caption': cap,
                      'title': strip_urls(ptitle), 'media_type': media_type, 'media_urls': [url(r) for r in rels], 'alt_text': alt,
                      'first_comment': '', 'date': day.isoformat(), 'time': t, 'cover': url(imgs[0]) if imgs else ''})
    n = len(imgs)
    alts = ' | '.join('%s (slide %d of %d)' % (title or 'Carousel slide', i + 1, n) for i in range(n))
    if kind == 'carousel' or (imgs and not mp4):
        if pdf:
            add('linkedin', 'pdf', [pdf], title or 'Carousel')
        if imgs:
            add('x', 'image', imgs[:4], alts)
            add('facebook', 'image', imgs, alts)
            add('instagram', 'carousel', imgs, alts)
    elif mp4:
        for p in ('linkedin', 'x', 'facebook', 'instagram'):
            if pl.get(p) or (p == 'instagram' and d.get('caption')):
                add(p, 'video', [mp4], title)
        if pl.get('youtube_title') or pl.get('youtube_description'):
            add('youtube', 'video', [mp4], title, _cut(pl.get('youtube_title') or title, 100))
        if pl.get('instagram') or d.get('caption'):
            add('tiktok', 'video', [mp4], title)
    return posts

def parse_start(s):
    try:
        d = datetime.date.fromisoformat(str(s)[:10])
        if datetime.date.today() - datetime.timedelta(days=1) <= d <= datetime.date.today() + datetime.timedelta(days=365):
            return d
    except Exception:
        pass
    return datetime.datetime.utcnow().date() + datetime.timedelta(days=1)

def build_posts(order_ids, start=None, base=None):
    """-> (posts, error). One calendar day per content item, starting tomorrow (UTC date) unless start is given."""
    base = (base or core.cfg()['base_url']).rstrip('/')
    day0 = start if isinstance(start, datetime.date) else parse_start(start)
    posts, n = [], 0
    for oid in order_ids:
        tok = media_token(oid)
        if not tok:
            continue
        for it in _items(oid):
            ps = _item_posts(oid, it, base, tok, day0 + datetime.timedelta(days=n))
            if ps:
                posts.extend(ps); n += 1
    posts.sort(key=lambda p: (p['date'], p['time'], PLAT_ORDER.index(p['platform'])))
    return posts

def summary(posts):
    by = {}
    for p in posts:
        by[p['platform']] = by.get(p['platform'], 0) + 1
    buf = [p for p in posts if buffer_ok(p)]
    return {'posts': len(posts), 'platforms': by, 'buffer_rows': len(buf), 'buffer_platforms': sorted({p['platform'] for p in buf}),
            'video_skipped_for_buffer': sum(1 for p in posts if p['media_type'] == 'video'),
            'first_date': posts[0]['date'] if posts else None, 'last_date': posts[-1]['date'] if posts else None}

# ---------------------------------------------------------------- CSV writers
def _csv(rows, header):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue()

GENERIC_HEADER = ['date', 'time', 'platform', 'caption', 'media_urls', 'media_type', 'alt_text', 'first_comment', 'title']
def generic_csv(posts):
    return _csv([[p['date'], p['time'], p['platform'], p['caption'], '|'.join(p['media_urls']), p['media_type'], p['alt_text'], p['first_comment'], p['title']] for p in posts], GENERIC_HEADER)

# Buffer bulk upload: one CSV per channel; columns Text, Image URL, Tags, Posting Time (YYYY-MM-DD HH:mm).
# Buffer bulk upload supports text + ONE image per post only (no video, carousels, PDFs, first comments; YouTube unsupported).
BUFFER_HEADER = ['Text', 'Image URL', 'Tags', 'Posting Time']
def buffer_ok(p):
    return p['media_type'] != 'video' and bool(p.get('cover'))

def buffer_csv(posts, platform):
    rows = [[p['caption'], p['cover'], '', '%s %s' % (p['date'], p['time'])] for p in posts if p['platform'] == platform and buffer_ok(p)]
    return _csv(rows, BUFFER_HEADER)

def buffer_platforms(posts):
    return sorted({p['platform'] for p in posts if buffer_ok(p)})

def buffer_zip(posts):
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, 'w', zipfile.ZIP_DEFLATED) as z:
        for pf in buffer_platforms(posts):
            z.writestr('buffer-%s.csv' % pf, buffer_csv(posts, pf))
        z.writestr('README.txt',
                   'Sahira -> Buffer bulk upload\r\n\r\n'
                   'One CSV per channel. In Buffer: Publish > pick the channel > gear icon > General > Bulk Upload > Upload File.\r\n'
                   'Columns: Text, Image URL, Tags, Posting Time (YYYY-MM-DD HH:mm, in your Buffer timezone).\r\n'
                   'Buffer bulk upload supports text plus one image per post. Video, multi-image carousels, PDFs and first comments are not supported by Buffer CSV,\r\n'
                   'so each carousel is scheduled with its cover slide (slide 1). Use the Metricool/generic CSV or the webhook for videos and full carousels.\r\n'
                   'Free plan: 10 scheduled posts per channel (Buffer limit); extra rows are skipped by Buffer.\r\n'
                   'Image links stay valid for 30 days from export.\r\n')
    return mem.getvalue()

METRICOOL_HEADER = (['Text', 'Date', 'Time', 'Draft', 'Facebook', 'Twitter/X', 'LinkedIn', 'GBP', 'Instagram', 'Pinterest', 'TikTok', 'YouTube', 'Threads', 'Bluesky']
    + ['Picture Url %d' % i for i in range(1, 11)] + ['Alt text picture %d' % i for i in range(1, 11)]
    + ['Document title', 'Shortener', 'Video Thumbnail Url', 'Video Cover Frame', 'Twitter/X Can reply', 'Twitter/X Type', 'Twitter/X Poll Duration minutes']
    + ['Twitter/X Poll Option %d' % i for i in range(1, 5)]
    + ['Pinterest Board', 'Pinterest Pin Title', 'Pinterest Pin Link', 'Pinterest Pin New Format', 'Instagram Post Type', 'Instagram Show Reel On Feed',
       'YouTube Video Title', 'YouTube Video Type', 'YouTube Video Privacy', 'YouTube video for kids', 'YouTube Video Category', 'YouTube Video Tags', 'YouTube Playlist',
       'YouTube Notify Subscribers', 'GBP Post Type', 'Facebook Post Type', 'Facebook Title', 'First Comment Text', 'TikTok Title', 'TikTok disable comments',
       'TikTok disable duet', 'TikTok disable stitch', 'TikTok Post Privacy (personal accounts only)', 'TikTok Branded Content (personal accounts only)',
       'TikTok Your Brand (personal accounts only)', 'TikTok Auto Add Music (personal accounts only)', 'TikTok Photo Cover Index', 'TikTok musicId', 'TikTok music title',
       'TikTok music author', 'TikTok music previewUrl', 'TikTok music thumbnailUrl', 'TikTok music soundVolume', 'TikTok music originalVolume', 'TikTok music startMillis',
       'TikTok music endMillis', 'LinkedIn Type', 'LinkedIn Poll Question']
    + ['LinkedIn Poll Option %d' % i for i in range(1, 5)]
    + ['LinkedIn Poll Duration', 'LinkedIn Show link preview', 'LinkedIn Images as Carousel', 'Threads Reply Control', 'Threads Is Spoiler', 'Threads Post Type', 'Brand name (Optional)'])
_MC_NET = {'facebook': 'Facebook', 'x': 'Twitter/X', 'linkedin': 'LinkedIn', 'instagram': 'Instagram', 'tiktok': 'TikTok', 'youtube': 'YouTube'}
_MC_NETS_ALL = ['Facebook', 'Twitter/X', 'LinkedIn', 'GBP', 'Instagram', 'Pinterest', 'TikTok', 'YouTube', 'Threads', 'Bluesky']

def metricool_csv(posts):
    idx = {h: i for i, h in enumerate(METRICOOL_HEADER)}
    rows = []
    for p in posts:
        r = [''] * len(METRICOOL_HEADER)
        def put(h, v):
            r[idx[h]] = v
        put('Text', p['caption'] if p['platform'] != 'youtube' else p['caption'])
        put('Date', p['date']); put('Time', p['time'] + ':00'); put('Draft', 'FALSE')
        for n in _MC_NETS_ALL:
            put(n, 'TRUE' if n == _MC_NET[p['platform']] else 'FALSE')
        urls = p['media_urls'][:10]
        for i, u in enumerate(urls):
            put('Picture Url %d' % (i + 1), u)
        if p['media_type'] in ('image', 'carousel') and p['alt_text']:
            for i, a in enumerate(p['alt_text'].split(' | ')[:len(urls)]):
                put('Alt text picture %d' % (i + 1), a)
        if p['platform'] == 'linkedin' and p['media_type'] == 'pdf':
            put('Document title', _cut_words(p['alt_text'] or 'Carousel', 58))
        if p['platform'] == 'instagram':
            put('Instagram Post Type', 'REEL' if p['media_type'] == 'video' else 'POST')
        if p['platform'] == 'facebook':
            put('Facebook Post Type', 'REEL' if p['media_type'] == 'video' else 'POST')
            if p['media_type'] == 'video' and p['title']:
                put('Facebook Title', _cut(p['title'] or '', 100))
        if p['platform'] == 'youtube':
            put('YouTube Video Title', _cut(p['title'], 100)); put('YouTube Video Type', 'SHORT'); put('YouTube Video Privacy', 'PUBLIC'); put('YouTube video for kids', 'false')
        if p['platform'] == 'x':
            put('Twitter/X Type', 'POST')
        put('First Comment Text', p['first_comment'])
        rows.append(r)
    return _csv(rows, METRICOOL_HEADER)

# ---------------------------------------------------------------- webhook payload + signing
def payload_for_order(order_id, start=None, event='order.completed'):
    posts = build_posts([order_id], start)
    o = core.db().execute('SELECT created_at FROM orders WHERE id=?', (order_id,)).fetchone()
    until = media_valid_until(order_id)
    iso = lambda t: datetime.datetime.utcfromtimestamp(t).strftime('%Y-%m-%dT%H:%M:%SZ') if t else None
    return {'event': event, 'version': 1, 'order_id': order_id, 'brand': business_name(order_id), 'source': 'sahira',
            'created_at': iso(o['created_at']) if o else None, 'media_valid_until': iso(until),
            'schedule_note': 'Suggested wall-clock date/time, one content item per day starting tomorrow. Apply your own timezone.',
            'items': [{'item_index': p['item_index'], 'item_type': p['item_type'], 'platform': p['platform'], 'caption': p['caption'], 'title': p['title'],
                       'media_type': p['media_type'], 'media_urls': p['media_urls'], 'alt_text': p['alt_text'], 'first_comment': p['first_comment'],
                       'suggested_schedule': {'date': p['date'], 'time': p['time']}} for p in posts]}

def test_payload(base=None):
    base = (base or core.cfg()['base_url']).rstrip('/')
    tomorrow = (datetime.datetime.utcnow().date() + datetime.timedelta(days=1)).isoformat()
    return {'event': 'webhook.test', 'version': 1, 'order_id': 'TEST-000000', 'brand': 'Sample Brand', 'source': 'sahira',
            'created_at': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'media_valid_until': None,
            'schedule_note': 'This is a test event. No real order or content.',
            'items': [{'item_index': 0, 'item_type': 'carousel', 'platform': 'linkedin', 'caption': 'Sample caption for LinkedIn (test).', 'title': '',
                       'media_type': 'image', 'media_urls': [base + '/og.png'], 'alt_text': 'Sahira sample image', 'first_comment': '',
                       'suggested_schedule': {'date': tomorrow, 'time': PLAT_TIME['linkedin']}}]}

def new_secret():
    return 'whsec_' + secrets.token_urlsafe(24)

def sign(secret, ts, body):
    return hmac.new(secret.encode(), str(ts).encode() + b'.' + body, hashlib.sha256).hexdigest()

# ---------------------------------------------------------------- SSRF-safe URL validation + pinned HTTPS POST
def _ip_ok(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, 'ipv4_mapped', None):
        a = a.ipv4_mapped
    if getattr(a, 'sixtofour', None) and a.sixtofour:
        a = a.sixtofour
    return bool(a.is_global and not (a.is_multicast or a.is_unspecified or a.is_loopback or a.is_link_local or a.is_reserved or a.is_private))

def validate_url(url, resolve=True):
    """-> (ok, error, host, port, [ips]). https only, no credentials, ports 443/8443, every resolved address must be public."""
    url = str(url or '').strip()
    if not url or len(url) > 500:
        return False, 'Enter a webhook URL (max 500 characters).', None, None, []
    if re.search(r'[\x00-\x20\x7f\\]', url):
        return False, 'That URL contains invalid characters.', None, None, []
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port or 443
    except ValueError:
        return False, 'That URL is not valid.', None, None, []
    if u.scheme != 'https':
        return False, 'Only https:// URLs are allowed.', None, None, []
    host = (u.hostname or '').lower().rstrip('.')
    if not host or u.username or u.password:
        return False, 'The URL must have a host and no username/password.', None, None, []
    if port not in ALLOWED_PORTS:
        return False, 'Only ports 443 and 8443 are allowed.', None, None, []
    if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal', '.lan', '.home', '.corp', '.intranet')):
        return False, 'Private or internal addresses are not allowed.', None, None, []
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip and not _ip_ok(host):
        return False, 'Private or internal addresses are not allowed.', None, None, []
    ips = []
    if resolve:
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            return False, 'That host name could not be resolved.', None, None, []
        ips = []
        for i in infos:
            ip = i[4][0]
            if ip not in ips:
                ips.append(ip)
        if not ips or not all(_ip_ok(ip) for ip in ips):
            return False, 'Private or internal addresses are not allowed.', None, None, []
    return True, '', host, port, ips

class _Pinned(http.client.HTTPSConnection):
    """Connects to a pre-validated IP (no second DNS lookup -> no DNS-rebinding), TLS verified against the real host name."""
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip
    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)

def post_signed(url, secret, payload, event, delivery_id):
    """One attempt. Never follows redirects. -> (http_status|None, error|None)."""
    ok, err, host, port, ips = validate_url(url)
    if not ok:
        return None, err
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    ts = int(time.time())
    headers = {'Content-Type': 'application/json; charset=utf-8', 'User-Agent': 'Sahira-Webhook/1.0', 'X-Sahira-Event': event,
               'X-Sahira-Delivery': str(delivery_id), 'X-Sahira-Timestamp': str(ts),
               'X-Sahira-Signature': 'sha256=' + sign(secret, ts, body)}
    u = urllib.parse.urlsplit(url)
    path = (u.path or '/') + ('?' + u.query if u.query else '')
    last = 'connection failed'
    for ip in ips[:2]:
        conn = None
        try:
            conn = _Pinned(host, ip, port, HTTP_TIMEOUT)
            conn.request('POST', path, body=body, headers=headers)
            resp = conn.getresponse()
            resp.read(2048)
            if 200 <= resp.status < 300:
                return resp.status, None
            if 300 <= resp.status < 400:
                return resp.status, 'redirects are not followed (HTTP %d)' % resp.status
            return resp.status, 'HTTP %d' % resp.status
        except Exception as e:
            last = type(e).__name__
        finally:
            try:
                conn and conn.close()
            except Exception:
                pass
    return None, last

# ---------------------------------------------------------------- per-account settings + deliveries
def get_webhook(account_id):
    init()
    r = core.db().execute('SELECT * FROM account_webhooks WHERE account_id=?', (account_id,)).fetchone()
    return dict(r) if r else None

def set_webhook(account_id, url, enabled=True):
    init()
    ok, err, *_ = validate_url(url)
    if not ok:
        return None, err
    db = core.db(); now = core.now()
    cur = db.execute('SELECT secret FROM account_webhooks WHERE account_id=?', (account_id,)).fetchone()
    if cur:
        db.execute('UPDATE account_webhooks SET url=?, enabled=?, updated_at=? WHERE account_id=?', (url.strip(), 1 if enabled else 0, now, account_id))
    else:
        db.execute('INSERT INTO account_webhooks(account_id,url,secret,enabled,created_at,updated_at) VALUES(?,?,?,?,?,?)', (account_id, url.strip(), new_secret(), 1 if enabled else 0, now, now))
    return get_webhook(account_id), None

def delete_webhook(account_id):
    init()
    core.db().execute('DELETE FROM account_webhooks WHERE account_id=?', (account_id,))

def regen_secret(account_id):
    init()
    core.db().execute('UPDATE account_webhooks SET secret=?, updated_at=? WHERE account_id=?', (new_secret(), core.now(), account_id))
    return get_webhook(account_id)

def recent_deliveries(account_id, n=10):
    init()
    return [dict(r) for r in core.db().execute(
        'SELECT id,order_id,kind,status,attempts,http_status,error,updated_at FROM webhook_deliveries WHERE account_id=? ORDER BY id DESC LIMIT ?', (account_id, n))]

def send_test(account_id):
    """Synchronous single attempt (no retries), logged."""
    init()
    w = get_webhook(account_id)
    if not w:
        return None, 'Save a webhook URL first.'
    db = core.db(); now = core.now(); oid = 'test-%d' % int(now)
    cur = db.execute('INSERT INTO webhook_deliveries(account_id,order_id,kind,status,attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?)', (account_id, oid, 'test', 'pending', 0, now, now))
    did = cur.lastrowid
    status, err = post_signed(w['url'], w['secret'], test_payload(), 'webhook.test', did)
    db.execute('UPDATE webhook_deliveries SET status=?, attempts=1, http_status=?, error=?, updated_at=? WHERE id=?', ('delivered' if not err else 'failed', status, err, core.now(), did))
    db.execute("DELETE FROM webhook_deliveries WHERE kind='test' AND account_id=? AND id NOT IN (SELECT id FROM webhook_deliveries WHERE kind='test' AND account_id=? ORDER BY id DESC LIMIT 10)", (account_id, account_id))
    core.log(oid, 'webhook test acct=%s http=%s err=%s' % (account_id[:6], status, err))
    return {'http_status': status, 'delivered': not err, 'error': err}, None

def enqueue_for_order(order_id):
    """Called when an order completes. Never raises; never blocks delivery of the order itself."""
    try:
        init()
        db = core.db()
        row = db.execute('SELECT c.account_id a FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.id=?', (order_id,)).fetchone()
        if not row or not row['a']:
            return False
        w = db.execute('SELECT * FROM account_webhooks WHERE account_id=? AND enabled=1', (row['a'],)).fetchone()
        if not w:
            return False
        now = core.now()
        db.execute("INSERT OR IGNORE INTO webhook_deliveries(account_id,order_id,kind,status,attempts,next_attempt_at,created_at,updated_at) VALUES(?,?,'order','pending',0,?,?,?)",
                   (row['a'], order_id, now, now, now))
        core.log(order_id, 'webhook queued acct=%s' % row['a'][:6])
        return True
    except Exception as e:
        try:
            core.log(order_id, 'webhook enqueue error: %s' % type(e).__name__, 'warn')
        except Exception:
            pass
        return False

def process_due(limit=5):
    """Attempts due deliveries. 1 try + 3 retries (10s, 60s, 300s). Returns number processed. Never raises."""
    n = 0
    try:
        init()
        db = core.db()
        rows = db.execute("SELECT * FROM webhook_deliveries WHERE kind='order' AND status IN ('pending','retry') AND next_attempt_at<=? ORDER BY id LIMIT ?", (core.now(), limit)).fetchall()
        for d in rows:
            n += 1
            w = db.execute('SELECT * FROM account_webhooks WHERE account_id=? AND enabled=1', (d['account_id'],)).fetchone()
            if not w:
                db.execute("UPDATE webhook_deliveries SET status='cancelled', error='webhook removed or disabled', updated_at=? WHERE id=?", (core.now(), d['id']))
                continue
            try:
                payload = payload_for_order(d['order_id'])
                status, err = post_signed(w['url'], w['secret'], payload, 'order.completed', d['id'])
            except Exception as e:
                status, err = None, 'payload error: %s' % type(e).__name__
            att = d['attempts'] + 1
            if not err:
                db.execute("UPDATE webhook_deliveries SET status='delivered', attempts=?, http_status=?, error=NULL, next_attempt_at=NULL, updated_at=? WHERE id=?", (att, status, core.now(), d['id']))
                core.log(d['order_id'], 'webhook delivered attempt=%d http=%s' % (att, status))
            elif att > len(RETRY_DELAYS):
                db.execute("UPDATE webhook_deliveries SET status='failed', attempts=?, http_status=?, error=?, next_attempt_at=NULL, updated_at=? WHERE id=?", (att, status, err, core.now(), d['id']))
                core.log(d['order_id'], 'webhook FAILED after %d attempts: %s' % (att, err), 'warn')
            else:
                db.execute("UPDATE webhook_deliveries SET status='retry', attempts=?, http_status=?, error=?, next_attempt_at=?, updated_at=? WHERE id=?",
                           (att, status, err, core.now() + RETRY_DELAYS[att - 1], core.now(), d['id']))
                core.log(d['order_id'], 'webhook attempt %d failed (%s), retry in %ds' % (att, err, RETRY_DELAYS[att - 1]), 'warn')
    except Exception as e:
        try:
            core.log('webhook', 'process_due error: %s' % type(e).__name__, 'warn')
        except Exception:
            pass
    return n

def delivery_loop(is_stopped):
    """Daemon thread in the worker process: persistent queue, restart-safe."""
    while not is_stopped():
        try:
            if not process_due():
                for _ in range(5):
                    if is_stopped():
                        return
                    time.sleep(1)
        except Exception:
            time.sleep(5)
