"""RACHEL self-serve shop web service (aiohttp). Routes: /mulai, /order/<id>, /dl/<token>, /api/shop/*."""
import asyncio, base64, hashlib, hmac, io, json, os, random, re, time, urllib.parse
from aiohttp import web
import auth, accounts, core, mailer, payments, autofill, gen, script_mode, credits, icp, director
import automation, automation_web

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('SHOP_PORT', '8105'))
HOST = os.environ.get('SHOP_HOST', '127.0.0.1')
SECRET = (core.secret('SHOP_SECRET') or hashlib.sha256(('shop:' + core.proxy_key()).encode()).hexdigest()).encode()
PREVIEW_SEM = asyncio.Semaphore(2)
PREVIEW_MAX_BODY = 4_500_000  # preview requests may carry up to 3 downsized product photos (Script mode); every other route keeps 256 KB
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$')

def page(name):
    with open(os.path.join(HERE, 'web', name), encoding='utf-8') as f:
        html = f.read()
    with open(os.path.join(HERE, 'web', '_style.css'), encoding='utf-8') as f:
        html = html.replace('/*CSS*/', f.read())
    m = re.search(r'<!--CREDITS_JS:(en|id)-->', html)
    if m:  # credit-pack widget (web/_credits.js), shared by the EN and ID order pages
        with open(os.path.join(HERE, 'web', '_credits.js'), encoding='utf-8') as f:
            html = html.replace(m.group(0), "<script>window.RC_LANG='%s';</script><script>%s</script>" % (m.group(1), f.read()))
    brand = core.brand_name()
    html = html.replace('{{BRAND}}', brand)
    if brand != 'Rachel':  # pending rename (e.g. Sahira): visible copy follows config brand.name; URLs/JS ids are lowercase and untouched
        html = re.sub(r'(?<![\w/.-])Rachel(?![\w-])', brand, html)
    # LUXURY SKIN (12 Dec 2026): navy+gold override, injected last so it wins over page-level styles
    try:
        with open(os.path.join(HERE, 'web', '_luxury.css'), encoding='utf-8') as f:
            lux = '<style id="lux">' + f.read() + '</style>'
        html = html.replace('</body>', lux + '</body>', 1) if '</body>' in html else html + lux
    except OSError:
        pass
    head = tracking_head(name)
    html = html.replace('</head>', head + '</head>', 1) if head else html
    r2 = core.secret('R2_CDN_URL').rstrip('/')
    if r2:
        html = html.replace('"/mulai/demo/', '"%s/landing/demo/' % r2)
        html = html.replace('"/assets/v2-sample-', '"%s/landing/assets/v2-sample-' % r2)
    else:
        # Public R2 hostname is not available. Serve the uploaded objects through /mulai/cdn (Caddy already proxies /mulai/*).
        html = html.replace('"/mulai/demo/', '"/mulai/cdn/landing/demo/')
        html = html.replace('"/assets/v2-sample-', '"/mulai/cdn/landing/assets/v2-sample-')
    return html

# ---------------- ad tracking (UTM capture + optional Meta Pixel) ----------------
UTM_KEYS = ('utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term', 'fbclid')
_UTM_BAD = re.compile(r'[\x00-\x1f\x7f<>"\'`\\]')

def clean_utm(raw):
    """Whitelist + sanitize attribution params. Accepts a dict (order body) or JSON string (cookie). -> dict (may be empty)."""
    if isinstance(raw, str):
        try:
            raw = json.loads(urllib.parse.unquote(raw))
        except Exception:
            return {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k in UTM_KEYS:
        v = raw.get(k)
        if v is None or isinstance(v, (dict, list)):
            continue
        v = _UTM_BAD.sub('', str(v)).strip()[:200 if k != 'fbclid' else 500]
        if v:
            out[k] = v
    return out

def request_utm(r, body):
    u = clean_utm((body or {}).get('utm'))
    if not u:
        try:
            u = clean_utm(r.cookies.get('rachel_utm') or '')
        except Exception:
            u = {}
    return u

def meta_pixel_id():
    pid = core.secret('META_PIXEL_ID')
    return pid if re.fullmatch(r'\d{5,20}', pid or '') else ''

UTM_CAPTURE_JS = """<script>(function(){var K=%s,D=2592000;try{var q=new URLSearchParams(location.search),u={},n=0;K.forEach(function(k){var v=q.get(k);if(v){u[k]=v.slice(0,500);n++}});
if(n){var s=JSON.stringify(u);localStorage.setItem('rachel_utm',JSON.stringify({v:u,exp:Date.now()+D*1000}));document.cookie='rachel_utm='+encodeURIComponent(s)+';max-age='+D+';path=/;SameSite=Lax'+(location.protocol=='https:'?';Secure':'')}}catch(e){}
window.rachelUtm=function(){try{var o=JSON.parse(localStorage.getItem('rachel_utm')||'null');if(o&&o.exp>Date.now())return o.v||{};var m=document.cookie.match(/(?:^|; )rachel_utm=([^;]*)/);return m?JSON.parse(decodeURIComponent(m[1])):{}}catch(e){return {}}}})();</script>""" % json.dumps(list(UTM_KEYS))

PIXEL_JS = """<script>!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');
fbq('init','%s');fbq('track','PageView');%s</script><noscript><img height="1" width="1" style="display:none" alt="" src="https://www.facebook.com/tr?id=%s&ev=PageView&noscript=1"/></noscript>"""

def tracking_head(name):
    parts = []
    if name in ('home.html', 'home_id.html', 'mulai.html', 'mulai_en.html'):
        parts.append(UTM_CAPTURE_JS)
    pid = meta_pixel_id()
    if pid:
        extra = "fbq('track','ViewContent',{content_name:'Sahira /mulai',content_category:'builder'});" if name in ('mulai.html', 'mulai_en.html') else ''
        parts.append(PIXEL_JS % (pid, extra, pid))
    return ''.join(parts)

def J(d, status=200):
    return web.json_response(d, status=status, dumps=lambda x: json.dumps(x, ensure_ascii=False, default=str))

def client_ip(r):
    xff = r.headers.get('X-Forwarded-For', '')
    return (xff.split(',')[0].strip() if xff else '') or (getattr(r, 'remote', '') or '')

# ---------------- captcha (signed math challenge, no third party) + honeypot ----------------
def captcha_new():
    a, b = random.randint(2, 9), random.randint(2, 9)
    exp = int(time.time()) + 900
    issued = int(time.time())
    raw = '%d:%d:%d:%d' % (a, b, issued, exp)
    sig = hmac.new(SECRET, raw.encode(), 'sha256').hexdigest()[:20]
    return {'id': base64.urlsafe_b64encode(raw.encode()).decode() + '.' + sig, 'question': 'What is %d + %d?' % (a, b)}

def captcha_enabled():
    # 12 Dec 2026 (owner): math captcha removed from the forms. config.json captcha.enabled=true brings it back (needs the old HTML too).
    return bool((core.cfg().get('captcha') or {}).get('enabled', False))

def form_token_new():
    """Signed issue time (no question) so the 'too fast' bot check keeps working without the captcha."""
    raw = str(int(time.time()))
    return raw + '.' + hmac.new(SECRET, ('ft:' + raw).encode(), 'sha256').hexdigest()[:20]

def form_check(b):
    """-> (ok, why). Captcha when enabled; otherwise only the signed-token timing check (min 3 s after the page loaded its config)."""
    if captcha_enabled():
        return captcha_ok(str(b.get('captcha_id') or ''), b.get('captcha_answer'))
    try:
        raw, sig = str(b.get('form_token') or '').split('.')
        if not hmac.compare_digest(hmac.new(SECRET, ('ft:' + raw).encode(), 'sha256').hexdigest()[:20], sig):
            return False, 'form expired, reload the page'
        age = time.time() - int(raw)
        if age < 3:
            return False, 'too fast, please wait a moment'
        if age > 6 * 3600:
            return False, 'form expired, reload the page'
        return True, ''
    except Exception:
        return False, 'form expired, reload the page'

def captcha_ok(cid, answer):
    try:
        raw_b64, sig = cid.split('.')
        raw = base64.urlsafe_b64decode(raw_b64.encode()).decode()
        if not hmac.compare_digest(hmac.new(SECRET, raw.encode(), 'sha256').hexdigest()[:20], sig):
            return False, 'captcha is invalid'
        a, b, issued, exp = map(int, raw.split(':'))
        if time.time() > exp:
            return False, 'captcha expired, reload the page'
        if time.time() - issued < 3:
            return False, 'too fast, please wait a moment'
        if int(str(answer).strip()) != a + b:
            return False, 'wrong captcha answer'
        used = core.db().execute('SELECT 1 FROM events WHERE ref=? AND msg=?', ('captcha', sig)).fetchone()
        if used:
            return False, 'captcha already used, reload the page'
        core.db().execute('INSERT INTO events(ref,level,msg,created_at) VALUES(?,?,?,?)', ('captcha', 'info', sig, core.now()))
        return True, ''
    except Exception:
        return False, 'captcha is invalid'

# ---------------- pages ----------------
async def p_home(r):
    # Global pivot (owner, Nov 4 2026): '/' is the English conversion page (same as /mulai); Indonesian home at /mulai/id/home.
    return web.Response(text=page('mulai_en.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

# ---------------- brand static (logo, favicons, fonts) ----------------
STATIC_OK = {'sahira-n8n-template.json','cormorant.woff','inter.woff','sahira-wordmark.png','favicon-16.png','favicon-32.png','favicon-64.png','icon-192.png','icon-512.png','apple-touch-icon.png','favicon.ico'}
def _static_resp(fn):
    if fn not in STATIC_OK:
        raise web.HTTPNotFound()
    return web.FileResponse(os.path.join(HERE, 'web', 'static', fn), headers={'Cache-Control': 'public, max-age=86400', 'Content-Type': 'font/woff' if fn.endswith('.woff') else ('image/x-icon' if fn.endswith('.ico') else ('application/json' if fn.endswith('.json') else 'image/png'))})
async def p_static(r):
    return _static_resp(r.match_info['fn'])
async def p_favicon(r):
    return _static_resp('favicon.ico')
async def p_apple_icon(r):
    return _static_resp('apple-touch-icon.png')

async def p_robots(r):
    return web.Response(text=('User-agent: *\nAllow: /\nDisallow: /order/\nDisallow: /mulai/staging\nDisallow: /mulai/demo/\nDisallow: /dl/\n'
                              'Disallow: /akun\nDisallow: /login\nDisallow: /api/\nDisallow: /mulai/w/\n'
                              'Sitemap: https://sahira.pethalvoid.com/sitemap.xml\n'), content_type='text/plain')

async def p_sitemap(r):
    return web.Response(text=('<?xml version="1.0" encoding="UTF-8"?>\n'
                              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                              '<url><loc>https://sahira.pethalvoid.com/</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/mulai</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/mulai/credits</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/automation</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/privacy</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/terms</loc></url>'
                              '<url><loc>https://sahira.pethalvoid.com/refund</loc></url>'
                              '</urlset>'), content_type='application/xml')

async def p_privacy(r):
    return web.Response(text=page('privacy.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

async def p_terms(r):
    return web.Response(text=page('terms.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

async def p_refund(r):
    return web.Response(text=page('refund.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

async def p_mulai(r):
    # Global pivot (owner, Nov 4 2026): English + USD card checkout is the default /mulai; Indonesian stays at /mulai/id.
    return web.Response(text=page('mulai_en.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

DEMO_DIR = os.path.join(HERE, 'web', 'demo')
R2_ENDPOINT = 'https://2d7e2c678d6765b5d7dec4593dd344c9.r2.cloudflarestorage.com'
R2_BUCKET = 'promotion-video-everyday'
R2_ENV_FILE = os.path.expanduser('~/.config/sahira-r2.env')
SAMPLE_DIR = '/home/ubuntu/rachel-web/assets'
_CDN_TYPES = {'.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}


def _r2_creds():
    env = {}
    try:
        for line in open(R2_ENV_FILE, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        return None
    if env.get('R2_ACCESS_KEY_ID') and env.get('R2_SECRET_ACCESS_KEY'):
        return env
    return None


def _cdn_origin(key):
    if key.startswith('landing/demo/'):
        rel = key[len('landing/demo/'):]
        parts = rel.split('/')
        if len(parts) == 2:
            p = os.path.join(DEMO_DIR, parts[0], parts[1])
            return p if os.path.isfile(p) else None
    if key.startswith('landing/assets/'):
        fn = os.path.basename(key)
        p = os.path.join(SAMPLE_DIR, fn)
        return p if os.path.isfile(p) else None
    return None


async def p_cdn(r):
    """Serve landing demo media from R2, with an origin fallback so examples never go blank."""
    key = r.match_info.get('key') or ''
    if not re.fullmatch(r'landing/(demo/[a-z0-9-]{2,30}/[a-z0-9_.-]{1,40}|assets/v2-sample-[a-z0-9._-]{1,40})', key):
        raise web.HTTPNotFound()
    ext = os.path.splitext(key)[1].lower()
    ctype = _CDN_TYPES.get(ext)
    if not ctype:
        raise web.HTTPNotFound()
    cache = os.path.join(core.DATA_DIR, 'cdn-cache', key)
    if not os.path.isfile(cache) or os.path.getsize(cache) < 100:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        creds = _r2_creds()
        fetched = False
        if creds:
            try:
                import boto3
                from botocore.config import Config
                s3 = boto3.client('s3', endpoint_url=R2_ENDPOINT, aws_access_key_id=creds['R2_ACCESS_KEY_ID'],
                                  aws_secret_access_key=creds['R2_SECRET_ACCESS_KEY'], region_name='auto',
                                  config=Config(signature_version='s3v4'))
                tmp = cache + '.part'
                await asyncio.to_thread(s3.download_file, R2_BUCKET, key, tmp)
                os.replace(tmp, cache)
                fetched = os.path.isfile(cache)
            except Exception:
                fetched = False
        if not fetched:
            origin = _cdn_origin(key)
            if not origin:
                raise web.HTTPNotFound()
            return web.FileResponse(origin, headers={'Content-Type': ctype, 'Cache-Control': 'public, max-age=86400'})
    return web.FileResponse(cache, headers={'Content-Type': ctype, 'Cache-Control': 'public, max-age=86400'})

async def p_demo_site(r):
    """Fictional English demo brand mini-sites (inputs for the /mulai example videos). noindex."""
    slug, fn = r.match_info['slug'], r.match_info.get('fn') or 'index.html'
    if not re.fullmatch(r'[a-z0-9-]{2,30}', slug) or not re.fullmatch(r'[a-z0-9_-]{1,40}\.(html|jpg|png|webp|mp4|pdf)', fn):
        raise web.HTTPNotFound()
    p = os.path.join(DEMO_DIR, slug, fn)
    if not os.path.isfile(p):
        raise web.HTTPNotFound()
    if fn.endswith('.html'):
        return web.Response(text=open(p, encoding='utf-8').read(), content_type='text/html', headers={'X-Robots-Tag': 'noindex'})
    return web.FileResponse(p, headers={'Cache-Control': 'public, max-age=86400'})

# 27 Nov 2026 (owner): the Indonesian version is gone. Old ID URLs 301 to their English equivalents (query string kept for UTM).
ID_REDIRECTS = {'/mulai/id': '/', '/mulai/id/home': '/', '/mulai/id/kredit': '/mulai/credits', '/mulai/id/credits': '/mulai/credits'}

async def p_id_redirect(r):
    dest = ID_REDIRECTS.get(r.path.rstrip('/') or '/', '/')
    raise web.HTTPMovedPermanently(dest + (('?' + r.query_string) if r.query_string else ''))

p_home_id = p_mulai_id = p_id_redirect

async def p_mulai_staging(r):
    # The old poster/funnel builder is gone. Send leftover staging URLs to the dual-ICP landing.
    raise web.HTTPMovedPermanently('/' + (('?' + r.query_string) if r.query_string else ''))

async def p_order(r):
    return web.Response(text=page('order.html'), content_type='text/html', headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})

async def p_login(r):
    return web.Response(text=page('login.html'), content_type='text/html', headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})

async def p_account(r):
    return web.Response(text=page('akun.html'), content_type='text/html', headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})

AUTH_HITS = {}

def current_account(r):
    return auth.account_for_token(core.db(), SECRET, r.cookies.get('rachel_session'))

# ---- Owner bypass (owner test orders without QRIS) ----
# Applies ONLY to a session verified by the email OTP login (rachel_session cookie) whose account email is listed in
# OWNER_EMAILS (shop.env, comma separated, case-insensitive). A typed checkout email never triggers it.
def owner_emails():
    return {e.strip().lower() for e in re.split(r'[,;\s]+', core.secret('OWNER_EMAILS')) if e.strip()}

def owner_account(r):
    acc = current_account(r)
    if not acc:
        return None
    em = str(acc['email'] or '').strip().lower()
    return acc if em and em in owner_emails() else None

def owner_orders_last_day():
    return core.db().execute("SELECT COUNT(*) FROM orders WHERE kind='internal_demo' AND pay_ref LIKE 'owner-bypass:%' AND created_at>?",
                             (core.now() - 86400,)).fetchone()[0]

OWNER_PW_FAILS = {}

def resolve_owner_checkout(r, body, owner):
    """Session owner passes through. Otherwise an owner email can skip payment with OWNER_CHECKOUT_PASSWORD from shop.env.
    A typed owner email with no password, or the wrong password, never creates an order. -> (owner or None, error response or None)."""
    if owner:
        return owner, None
    email = str((body or {}).get('email') or '').strip().lower()[:200]
    secret = core.secret('OWNER_CHECKOUT_PASSWORD')
    if not secret or email not in owner_emails():
        return None, None
    ip = client_ip(r)
    recent = [t for t in OWNER_PW_FAILS.get(ip, []) if t > core.now() - 900]
    OWNER_PW_FAILS[ip] = recent
    if len(recent) >= 8:
        return None, J({'ok': False, 'owner_password_required': True,
                        'error': 'Too many password attempts. Try again in 15 minutes.'}, 429)
    given = str((body or {}).get('owner_password') or '')
    if not given:
        return None, J({'ok': False, 'owner_password_required': True,
                        'error': 'Enter the owner password to place this without payment.'}, 401)
    try:
        ok = hmac.compare_digest(secret.encode(), given.encode()[:500])
    except Exception:
        ok = False
    if not ok:
        recent.append(core.now())
        return None, J({'ok': False, 'owner_password_required': True, 'error': 'Owner password is not correct.'}, 401)
    return {'id': 'env-password', 'email': email}, None

async def api_auth_status(r):
    account = current_account(r)
    return J({'ok': True, 'login_enabled': mailer.login_configured(), 'account': dict(account) if account else None})

async def api_auth_request(r):
    if not mailer.login_configured():
        return J({'ok': False, 'error': 'Login email sedang disiapkan.'}, 503)
    try:
        body = await r.json()
    except Exception:
        body = {}
    email = str(body.get('email') or '').strip().lower()[:200]
    if not EMAIL_RE.match(email):
        return J({'ok': False, 'error': 'Please enter a valid email.'}, 400)
    key = (client_ip(r), email)
    recent = [t for t in AUTH_HITS.get(key, []) if t > core.now() - 900]
    if len(recent) >= 5:
        return J({'ok': False, 'error': 'Too many codes requested. Try again in 15 minutes.'}, 429)
    AUTH_HITS[key] = recent + [core.now()]
    otp = auth.issue_otp(core.db(), SECRET, email, now=core.now(), new_id=lambda: core.new_id(16))
    if not mailer.send_login_otp(email, otp['code']):
        core.db().execute('UPDATE login_otps SET consumed_at=? WHERE id=?', (core.now(), otp['id']))
        return J({'ok': False, 'error': 'The code could not be sent. Please try again in a moment.'}, 502)
    return J({'ok': True, 'message': 'Kode masuk dikirim. Berlaku 10 menit.'})

async def api_auth_verify(r):
    try:
        body = await r.json()
    except Exception:
        body = {}
    email = str(body.get('email') or '').strip().lower()[:200]
    code = str(body.get('code') or '').strip()
    if not EMAIL_RE.match(email) or not re.fullmatch(r'\d{6}', code):
        return J({'ok': False, 'error': 'Email or code is not correct.'}, 400)
    result = auth.verify_otp(core.db(), SECRET, email, code, now=core.now(), new_id=lambda: core.new_id(16))
    if not result['ok']:
        return J({'ok': False, 'error': 'The code is invalid or has expired.'}, 401)
    response = J({'ok': True, 'account': {'id': result['account_id'], 'email': email}})
    response.set_cookie('rachel_session', result['token'], max_age=auth.SESSION_TTL_SECONDS, httponly=True, secure=True, samesite='Lax', path='/')
    return response

async def api_auth_logout(r):
    auth.revoke_token(core.db(), SECRET, r.cookies.get('rachel_session'), now=core.now())
    response = J({'ok': True})
    response.del_cookie('rachel_session', path='/')
    return response

async def api_account(r):
    account = current_account(r)
    if not account:
        return J({'ok': False, 'error': 'Please sign in.'}, 401)
    data = accounts.snapshot(core.db(), account['id'], core.now())
    if not data:
        return J({'ok': False, 'error': 'Account not found.'}, 401)
    return J({'ok': True, **data})

async def api_config(r):
    c = core.cfg()
    return J({'pricing': c['pricing'], 'presets': c.get('presets', []),
              'funnels': {k: {'label': v['label'], 'ui': v['ui']} for k, v in c['funnels'].items()},
              'payment_mode': payments.mode(), 'checkout_available': core.checkout_available(),
              'captcha': (captcha_new() if captcha_enabled() else {'enabled': False}), 'captcha_enabled': captcha_enabled(), 'form_token': form_token_new(), 'preview_items': c['preview']['items'],
              'global_pricing': _global_pricing(c['pricing']),
              'id_card': ({'idr_per_usd': payments.idr_per_usd(), 'min_usd_cents': payments.id_card_min_usd_cents(), 'same_usd_as_en': True}
                          if payments.id_card_active() else None),
              'credits': credits_public()})

def credits_public():
    """Credit packs for the pricing section / order form; None while config credits.enabled is false or Dodo is off."""
    if not (credits.enabled() and payments.dodo_enabled()):
        return None
    return {'costs': credits.costs(), 'idr_per_usd': payments.idr_per_usd(),
            'packs': [{'id': p['id'], 'name': p['name'], 'usd_cents': int(p['usd_cents']), 'credits': int(p['credits']),
                       'popular': bool(p.get('popular')), 'approx_idr': payments.approx_idr(p['usd_cents'])} for p in credits.packs()]}

def _global_pricing(P):
    """USD unit prices for the card checkout; None (hidden UI, zero change) while DODO_ENABLED!=1."""
    if not payments.dodo_enabled():
        return None
    return {'poster_usd_cents': payments.idr_to_usd_cents(P['poster_idr']), 'carousel_usd_cents': payments.idr_to_usd_cents(P['carousel_idr']),
            'short_usd_cents': payments.idr_to_usd_cents(P['short_idr'])}

async def api_price(r):
    try:
        b = await r.json()
    except Exception:
        b = {}
    snap, err = core.price_selection(b.get('selection') or {})
    if err:
        return J({'ok': False, 'error': _id_min_error(err), 'total_label': None})
    if payments.id_card_active():  # ID page charges the EN USD list price; IDR is only an estimate
        cents = payments.snapshot_usd_cents(snap)
        return J({'ok': True, 'total_idr': payments.approx_idr(cents), 'usd_cents': cents,
                  'total_label': '$%.2f (%s)' % (cents / 100, payments.approx_idr_label(cents)), 'lines': snap['lines']})
    return J({'ok': True, 'total_idr': snap['total_idr'], 'total_label': core.rupiah(snap['total_idr']), 'lines': snap['lines']})

def _id_min_error(err):
    """ID card flow: state the minimum in the USD actually charged (same as EN), not the internal IDR unit."""
    if err and err.startswith('Minimal pesanan'):  # English-only shop (27 Nov 2026): state the USD minimum
        m = payments.id_card_min_usd_cents()
        return 'Minimum order is $%.2f, e.g. 1 carousel or 1 video.' % (m / 100)
    return err

# ---------------- preview ----------------
def _limits_ok(ip_h, email):
    c = core.cfg()['preview']
    day = core.today()
    q = lambda sql, *a: core.db().execute(sql, a).fetchone()[0]
    # Owner samples (OWNER_EMAILS, e.g. the shop owner testing the form) skip the per-network and per-email caps.
    owner = str(email or '').strip().lower() in owner_emails()
    if not owner and q("SELECT COUNT(*) FROM previews WHERE day=? AND ip_hash=? AND status!='rejected'", day, ip_h) >= c['per_ip_per_day']:
        return 'Free sample limit reached for your network today (%d/day). Try again tomorrow, or order directly.' % c['per_ip_per_day']
    if not owner and q("SELECT COUNT(*) FROM previews WHERE day=? AND email=? AND status!='rejected'", day, email) >= c['per_email_per_day']:
        return 'Free sample limit reached for this email today (%d/day).' % c['per_email_per_day']
    if q("SELECT COUNT(*) FROM previews WHERE day=? AND status IN ('running','done','queued')", day) >= c['global_per_day']:
        return 'Today\'s free samples are fully booked. Try again tomorrow.'
    if core.spent_today('preview') >= c['budget_usd_per_day']:
        return 'Today\'s free samples are fully booked. Try again tomorrow.'
    return None

def _request_script(b, allow_photos=True):
    """Optional Script mode input -> (script dict | None, photo bytes list, error). Empty/absent script = normal link flow."""
    if str(b.get('input_mode') or 'link') != 'script':
        return None, [], None
    raw = b.get('script')
    if raw is not None and not isinstance(raw, str):
        return None, [], 'The script is not valid.'
    if raw and len(raw) > script_mode.MAX_CHARS + 200:
        return None, [], 'The script is too long (max %d characters).' % script_mode.MAX_CHARS
    sc = script_mode.build(raw or '', str(b.get('business_name') or '')[:120])
    photos = []
    if allow_photos and b.get('photos'):
        try:
            photos = script_mode.decode_photos(b.get('photos'))
        except ValueError:
            return None, [], 'Invalid photos: max %d JPG/PNG/WEBP photos, 6 MB each.' % script_mode.MAX_PHOTOS
    if not sc and photos:
        sc = {'v': 1, 'text': '', 'mode': 'photos', 'scenes': [], 'business_name': script_mode.clean_text(b.get('business_name'), 80), 'lang': None, 'photos': []}
    return sc, photos, None

def _clean_icp_context(raw):
    """Sanitize optional dual-ICP workflow context (ICP A = saas, ICP B = local_ecom). Returns dict or None."""
    return icp.clean_context(raw)


def _apply_icp_to_profile(profile, icp_ctx):
    """Merge user-supplied structured ICP intake fields into a business profile dict without inventing facts."""
    return icp.apply_to_profile(profile, icp_ctx)


def _campaign_public(camp):
    data = dict(camp or {})
    data.pop('facts', None)
    data.pop('source_text', None)
    data.pop('ip_hash', None)
    return data


async def api_campaign_create(r):
    try:
        if (r.content_length or 0) > PREVIEW_MAX_BODY:
            return J({'ok': False, 'error': 'Upload too large.'}, 413)
        b = await r.clone(client_max_size=PREVIEW_MAX_BODY).json()
        if not isinstance(b, dict):
            raise ValueError
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    if str(b.get('website') or '').strip():
        return J({'ok': False, 'error': 'Request rejected'}, 400)
    ok, why = form_check(b)
    if not ok:
        return J({'ok': False, 'error': why[:1].upper() + why[1:], 'form_token': form_token_new()}, 400)
    icp_kind = str(b.get('icp') or '').strip().lower()
    if icp_kind not in ('saas', 'local_ecom'):
        return J({'ok': False, 'error': 'Choose SaaS or a local or ecommerce business.'}, 400)
    url = str(b.get('url') or '').strip()[:300]
    email = str(b.get('email') or '').strip().lower()[:200]
    name = str(b.get('business_name') or '').strip()[:120]
    description = str(b.get('description') or '').strip()[:600]
    if not url and not description:
        return J({'ok': False, 'error': 'Add a website, or a short description if the site cannot be read.'}, 400)
    if email and not EMAIL_RE.match(email):
        return J({'ok': False, 'error': 'Please enter a valid email.'}, 400)
    ip_h = core.hash_ip(client_ip(r))
    director.ensure_schema()
    started = core.db().execute('SELECT COUNT(*) FROM campaigns WHERE day=? AND ip_hash=?', (core.today(), ip_h)).fetchone()[0]
    if started >= 8:
        return J({'ok': False, 'error': 'Strategy starts for this network are finished for today. Continue an existing campaign, or try again tomorrow.'}, 429)
    profile, source_text, source_ok, images = {}, '', False, []
    if url:
        try:
            af = await autofill.collect(url)
            profile = dict(af.get('profile') or {})
            source_text = str(af.get('source_text') or '')
            images = list(af.get('images') or [])
            source_ok = True
        except autofill.AutofillError as e:
            if not description:
                return J({'ok': False, 'error': 'That website could not be read. Add a short description and try again.', 'needs_info': True, 'detail': str(e)[:180]}, 400)
            source_ok = False
        if name:
            profile['business_name'] = name
    if description:
        profile['products_services'] = description + ((' | ' + profile['products_services']) if profile.get('products_services') else '')
        profile.setdefault('business_name', name or 'Your business')
    if source_text:
        profile['brand_brief_text'] = source_text[:1800]
    try:
        bi, facts = await asyncio.to_thread(director.analyze_profile, profile, source_text, icp_kind)
    except Exception:
        return J({'ok': False, 'error': 'The business profile could not be created. Try again in a moment.'}, 502)
    issues = director.profile_issues(bi)
    cid = core.new_id(10)
    camp = {
        'id': cid, 'email': email, 'ip_hash': ip_h, 'day': core.today(), 'icp': icp_kind, 'source_url': url,
        'business_name': name or profile.get('business_name') or '', 'description': description,
        'channel': str(b.get('channel') or '')[:40], 'objective': str(b.get('objective') or '')[:40],
        'reviews': str(b.get('reviews') or '')[:600], 'formats': [], 'profile': bi, 'facts': facts,
        'source_text': source_text[:6000], 'source_ok': source_ok, 'images': len(images),
        'board': {}, 'selected': {}, 'locks': [], 'history': [], 'favorites': [],
        'concepts': [], 'concept': None, 'storyboard': None, 'creative_direction': None, 'qa': None,
        'status': 'needs_info' if issues else 'profile', 'issues': issues,
        'created_at': core.now(), 'updated_at': core.now(),
    }
    if not issues:
        try:
            board = await asyncio.to_thread(director.generate_strategy, profile, bi, icp_kind, None, None, facts)
        except Exception:
            board = {}
        camp['board'] = board
        camp['issues'] = director.strategy_issues(board)
        if not camp['issues']:
            camp['selected'] = {
                'icp': board['icps'][0]['name'],
                'pain': (board['pains'][0]['text'] if board.get('pains') else ''),
                'desire': (board['desires'][0]['text'] if board.get('desires') else ''),
                'angle': board['angles'][0]['text'],
                'offer': (board['offers'][0]['text'] if board.get('offers') else ''),
                'tone': (board.get('tones') or ['conversational'])[0],
                'hook': board['hooks'][0]['text'],
            }
            camp['status'] = 'strategy'
        else:
            camp['status'] = 'profile'
    director.save(camp)
    return J({'ok': True, 'campaign': _campaign_public(camp)})


async def api_campaign_get(r):
    camp = director.load(r.match_info['id'])
    if not camp:
        return J({'ok': False, 'error': 'not found'}, 404)
    return J({'ok': True, 'campaign': _campaign_public(camp)})


async def api_campaign_action(r):
    camp = director.load(r.match_info['id'])
    if not camp:
        return J({'ok': False, 'error': 'not found'}, 404)
    try:
        b = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    action = str(b.get('action') or '')
    try:
        if action == 'edit_profile':
            director.push_history(camp)
            facts = camp.get('facts') or ''
            edited = director.clean_profile(b.get('profile') or {}, facts, camp.get('source_ok'))
            for key in ('business_description', 'offering', 'positioning'):
                if (b.get('profile') or {}).get(key):
                    edited[key] = director.scrub_claims((b.get('profile') or {}).get(key), facts)
            camp['profile'] = edited
            camp['status'] = 'profile'
        elif action == 'rebuild_strategy':
            director.push_history(camp)
            board = await asyncio.to_thread(director.generate_strategy, {'business_name': camp.get('business_name'), 'products_services': (camp.get('profile') or {}).get('offering'), 'brand_brief_text': camp.get('source_text') or ''}, camp.get('profile'), camp.get('icp'), None, None, camp.get('facts'))
            camp['board'] = board
            camp['issues'] = director.strategy_issues(board)
            camp['status'] = 'strategy'
        elif action == 'select':
            field, value = str(b.get('field') or ''), director._s(b.get('value'), 300)
            if field not in director.FIELDS or not value:
                return J({'ok': False, 'error': 'Choose a strategy field and a value.'}, 400)
            if field in (camp.get('locks') or []):
                return J({'ok': False, 'error': 'That field is locked.'}, 400)
            director.push_history(camp)
            camp.setdefault('selected', {})[field] = value
        elif action == 'lock':
            field = str(b.get('field') or '')
            if field not in director.FIELDS:
                return J({'ok': False, 'error': 'Unknown field.'}, 400)
            locks = list(camp.get('locks') or [])
            if b.get('locked', True) and field not in locks:
                locks.append(field)
            if not b.get('locked', True):
                locks = [x for x in locks if x != field]
            camp['locks'] = locks
        elif action == 'undo':
            camp = director.undo(camp)
        elif action == 'favorite':
            favs = list(camp.get('favorites') or [])
            favs.append({'selected': dict(camp.get('selected') or {}), 'concept': camp.get('concept'), 'at': core.now()})
            camp['favorites'] = favs[-8:]
        elif action == 'explore':
            field = str(b.get('field') or '')
            options, _pick = await asyncio.to_thread(director.regenerate_field, camp, field)
            key = 'icps' if field == 'icp' else ('tones' if field == 'tone' else field + 's')
            if field == 'tone':
                camp.setdefault('board', {})['tones'] = [o['text'] for o in options if o.get('text') in director.TONES] or (camp.get('board') or {}).get('tones')
            elif field == 'icp':
                camp.setdefault('board', {}).setdefault('icps', [])
                camp['board']['icps'] = [{'name': o['text'], 'context': o.get('why') or '', 'status': 'hypothesis'} for o in options] + list(camp['board'].get('icps') or [])
                camp['board']['icps'] = camp['board']['icps'][:8]
            else:
                camp.setdefault('board', {})[key] = options + list((camp.get('board') or {}).get(key) or [])
                camp['board'][key] = camp['board'][key][:8]
        elif action == 'restore_favorite':
            favs = camp.get('favorites') or []
            idx = int(b.get('index') or 0)
            if idx < 0 or idx >= len(favs):
                return J({'ok': False, 'error': 'That saved strategy is not available.'}, 400)
            director.push_history(camp)
            camp['selected'] = dict(favs[idx].get('selected') or {})
            if favs[idx].get('concept'):
                camp['concept'] = favs[idx]['concept']
        elif action == 'randomize':
            field = str(b.get('field') or '')
            director.push_history(camp)
            options, pick = await asyncio.to_thread(director.regenerate_field, camp, field)
            key = 'icps' if field == 'icp' else field + 's' if field != 'tone' else 'tones'
            if field == 'tone':
                camp.setdefault('board', {})['tones'] = [o['text'] for o in options if o.get('text') in director.TONES] or camp.get('board', {}).get('tones')
            elif field == 'icp':
                camp.setdefault('board', {}).setdefault('icps', [])
                camp['board']['icps'] = [{'name': o['text'], 'context': o.get('why') or '', 'status': 'hypothesis'} for o in options] + list(camp['board'].get('icps') or [])
                camp['board']['icps'] = camp['board']['icps'][:6]
            else:
                camp.setdefault('board', {})[key] = options + list((camp.get('board') or {}).get(key) or [])
                camp['board'][key] = camp['board'][key][:6]
            camp.setdefault('selected', {})[field] = pick
        elif action == 'surprise':
            director.push_history(camp)
            camp['selected'] = await asyncio.to_thread(director.surprise_strategy, camp)
        elif action == 'concepts':
            director.push_history(camp)
            camp['formats'] = [str(x) for x in (b.get('formats') or camp.get('formats') or [])][:6]
            concepts = await asyncio.to_thread(director.generate_concepts, camp)
            if not director.concepts_differ(concepts):
                return J({'ok': False, 'error': 'The concepts were too similar. Generate them again.'}, 502)
            camp['concepts'] = concepts
            camp['status'] = 'concepts'
        elif action == 'choose_concept':
            cid = str(b.get('concept_id') or '')
            concept = next((c for c in camp.get('concepts') or [] if c.get('id') == cid), None)
            if not concept:
                return J({'ok': False, 'error': 'Choose one of the concepts.'}, 400)
            director.push_history(camp)
            camp['concept'] = concept
            camp['creative_direction'] = director.creative_direction(camp.get('selected'), concept)
            camp['status'] = 'concept'
        elif action == 'edit_concept':
            concept = dict(camp.get('concept') or {})
            if not concept:
                return J({'ok': False, 'error': 'Choose a concept first.'}, 400)
            director.push_history(camp)
            for key in ('name', 'core_idea', 'hook', 'message', 'cta', 'visual', 'narrative'):
                if b.get(key):
                    concept[key] = director.scrub_claims(b.get(key), camp.get('facts') or '')
            camp['concept'] = concept
            camp['creative_direction'] = director.creative_direction(camp.get('selected'), concept)
        elif action == 'improve_concept':
            if not camp.get('concept'):
                return J({'ok': False, 'error': 'Choose a concept first.'}, 400)
            director.push_history(camp)
            camp['concept'] = await asyncio.to_thread(director.improve_concept, camp, camp['concept'], b.get('instruction') or 'Make it sharper and more specific.')
            camp['creative_direction'] = director.creative_direction(camp.get('selected'), camp['concept'])
        elif action == 'formats':
            camp['formats'] = [str(x) for x in (b.get('formats') or [])][:6]
        elif action == 'storyboard':
            if not camp.get('concept'):
                return J({'ok': False, 'error': 'Approve a concept before the storyboard.'}, 400)
            camp['formats'] = [str(x) for x in (b.get('formats') or camp.get('formats') or [])][:6]
            camp['storyboard'] = await asyncio.to_thread(director.generate_storyboard, camp)
            camp['qa'] = director.qa_report(camp)
            camp['status'] = 'storyboard'
        else:
            return J({'ok': False, 'error': 'Unknown action.'}, 400)
    except ValueError as e:
        return J({'ok': False, 'error': str(e)}, 400)
    except Exception:
        return J({'ok': False, 'error': 'That strategy step failed. Try again.'}, 502)
    director.save(camp)
    return J({'ok': True, 'campaign': _campaign_public(camp)})


async def api_preview_create(r):
    try:
        if (r.content_length or 0) > PREVIEW_MAX_BODY:
            return J({'ok': False, 'error': 'Upload too large (max %d small photos).' % script_mode.MAX_PHOTOS}, 413)
        b = await r.clone(client_max_size=PREVIEW_MAX_BODY).json()
        if not isinstance(b, dict):
            raise ValueError
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    if str(b.get('website') or '').strip():  # honeypot
        return J({'ok': False, 'error': 'Request rejected'}, 400)
    url = str(b.get('url') or '').strip()[:300]
    email = str(b.get('email') or '').strip().lower()[:200]
    icp_ctx = _clean_icp_context(b.get('icp_context'))
    camp = director.load(str(b.get('campaign_id') or (icp_ctx or {}).get('campaign_id') or ''))
    if camp:
        icp_ctx = _clean_icp_context(director.icp_from_campaign(camp, icp_ctx or {}))
    script, photos, serr = _request_script(b)
    if serr:
        return J({'ok': False, 'error': serr}, 400)
    if not photos and icp_ctx and b.get('photos'):
        try:
            photos = script_mode.decode_photos(b.get('photos'))
        except ValueError:
            return J({'ok': False, 'error': 'Invalid photos: max %d JPG/PNG/WEBP photos, 6 MB each.' % script_mode.MAX_PHOTOS}, 400)
        if photos and url and not script:
            script = {'v': 1, 'text': '', 'mode': 'photos', 'scenes': [], 'business_name': icp_ctx.get('business_name') or '', 'lang': 'en', 'photos': []}
    if script and not script.get('text') and not url:
        script = None  # photos alone are not a script: need a link or a script
    if not url and not script:
        return J({'ok': False, 'error': 'Paste your Instagram (@yourshop) or website link first.'}, 400)
    if not icp_ctx and not (script and str(script.get('text') or '').strip()):
        return J({'ok': False, 'error': 'Finish the SaaS or local business brief first, or start from a script.'}, 400)
    if not EMAIL_RE.match(email):
        return J({'ok': False, 'error': 'Please enter a valid email.'}, 400)
    ok, why = form_check(b)
    if not ok:
        return J({'ok': False, 'error': ('Captcha: ' + why) if captcha_enabled() else why[:1].upper() + why[1:], 'captcha': captcha_new() if captcha_enabled() else None, 'form_token': form_token_new()}, 400)
    ip_h = core.hash_ip(client_ip(r))
    lim = _limits_ok(ip_h, email)
    if lim:
        return J({'ok': False, 'error': lim}, 429)
    rem = await asyncio.to_thread(core.remaining_usd)
    if rem is not None and rem < core.cfg()['preview']['min_openrouter_remaining_usd']:
        return J({'ok': False, 'error': 'Today\'s free samples are fully booked (capacity goes to paid orders first). Try again tomorrow, or order directly.'}, 429)
    pid = core.new_id(10)
    if script and photos:
        try:
            script['photos'] = await asyncio.to_thread(script_mode.save_photos, photos, os.path.join(core.FILES_DIR, 'previews', pid, 'uploads'))
        except Exception:
            return J({'ok': False, 'error': 'The photo could not be read. Try another JPG/PNG photo.'}, 400)
    core.db().execute('INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at,script) VALUES(?,?,?,?,?,?,?,?,?)',
                      (pid, email, ip_h, core.today(), url, 'queued', core.now(), core.now(), script_mode.dumps(script)))
    asyncio.get_running_loop().create_task(run_preview(pid, url, email, script, icp_ctx))
    return J({'ok': True, 'preview_id': pid})

def _preview_llm(pid):
    c = core.cfg()
    return lambda msgs, mt: core.llm(c['models']['preview_text'], msgs, 'preview', pid, max_tokens=mt, temperature=0.4)[0]

async def run_preview(pid, url, email, script=None, icp_ctx=None):
    t0 = time.monotonic()
    async with PREVIEW_SEM:
        core.db().execute("UPDATE previews SET status='running', updated_at=? WHERE id=?", (core.now(), pid))
        try:
            if script and script.get('text') and not script.get('scenes'):
                script['scenes'], script['split'] = await asyncio.to_thread(script_mode.split_plain, script['text'], script.get('lang'), _preview_llm(pid))
            if url:
                af = await autofill.collect(url)
                key = core.source_key(url)
            else:  # Script mode without a link: the profile comes from the script itself
                prof = await asyncio.to_thread(script_mode.profile_from_script, script, _preview_llm(pid))
                af = {'profile': prof, 'images': [], 'source': 'script', 'source_url': '', 'colors': []}
                key = 'script:' + pid
            if script:
                af = script_mode.apply_photos(af, script)
                af['uploaded_photos'] = list(script.get('photos') or [])
                core.db().execute('UPDATE previews SET script=? WHERE id=?', (script_mode.dumps(script), pid))
            af = dict(af, profile=gen.force_english(_apply_icp_to_profile(dict(af['profile']), icp_ctx)))  # English-only + optional ICP context
            camp = director.load((icp_ctx or {}).get('campaign_id')) if icp_ctx else None
            if camp:
                af['profile'] = director.apply_to_profile(af['profile'], camp)
                if camp.get('storyboard'):
                    script = director.as_script(camp.get('storyboard')) or script
                    if script:
                        core.db().execute('UPDATE previews SET script=? WHERE id=?', (script_mode.dumps(script), pid))
            cust = upsert_customer(email)
            bid = core.new_id(10)
            core.db().execute('INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                              (bid, cust, url, key, json.dumps(af, ensure_ascii=False), json.dumps(af.get('images', [])), core.now(), core.now()))
            out_dir = os.path.join(core.FILES_DIR, 'previews', pid)
            kind = icp.preview_kind(icp_ctx)
            items, sb, cost = [], None, 0
            if kind in ('video', 'both') or not icp_ctx:
                items, sb, cost = await asyncio.to_thread(gen.make_storyboard, pid, af, out_dir, script)  # 9:16 storyboard when video is requested
            if kind in ('image', 'both'):
                slides, slide_cost = await asyncio.to_thread(gen.make_image_preview, pid, af, out_dir, len(items) + 1)
                items = items + slides
                cost = (cost or 0) + (slide_cost or 0)
                if sb is None:
                    sb = {'v': 1, 'mode': 'image_preview', 'lang': 'en', 'business_name': str((af.get('profile') or {}).get('business_name') or '')[:80],
                          'photos': list((script or {}).get('photos') or []), 'scenes': []}
            if sb:
                core.db().execute('UPDATE previews SET script=? WHERE id=?', (script_mode.dumps(sb), pid))  # paid video follows a video storyboard only
            total = core.db().execute("SELECT COALESCE(SUM(usd),0) FROM spend WHERE ref=?", (pid,)).fetchone()[0]
            core.db().execute("UPDATE previews SET status='done', business_id=?, items=?, cost_usd=?, updated_at=? WHERE id=?",
                              (bid, json.dumps({'items': items, 'preview_kind': kind, 'profile': af['profile'], 'autofill_cached': af.get('cached'), 'secs': round(time.monotonic() - t0, 1)}, ensure_ascii=False), total, core.now(), pid))
            core.log(pid, 'preview done %.1fs cost=$%.5f cached_autofill=%s' % (time.monotonic() - t0, total, af.get('cached')))
        except autofill.AutofillError as e:
            core.db().execute("UPDATE previews SET status='rejected', error=?, updated_at=? WHERE id=?", (str(e)[:300], core.now(), pid))
        except Exception as e:
            core.log(pid, 'preview error: %r' % e, 'error')
            core.db().execute("UPDATE previews SET status='error', error=?, updated_at=? WHERE id=?", ('The samples could not be created. Please try again in a moment.', core.now(), pid))

def upsert_customer(email):
    row = core.db().execute('SELECT id FROM customers WHERE email=?', (email,)).fetchone()
    if row:
        return row['id']
    cid = core.new_id(10)
    core.db().execute('INSERT INTO customers(id,email,created_at) VALUES(?,?,?)', (cid, email, core.now()))
    return cid

async def api_preview_get(r):
    p = core.db().execute('SELECT * FROM previews WHERE id=?', (r.match_info['id'],)).fetchone()
    if not p:
        return J({'ok': False, 'error': 'not found'}, 404)
    d = {'ok': True, 'status': p['status'], 'error': p['error']}
    if p['status'] == 'done':
        it = json.loads(p['items'])
        for x in it['items']:
            x['image_url'] = '/api/shop/preview/%s/img/%s' % (p['id'], x['image'])
        d.update(items=it['items'], preview_kind=it.get('preview_kind') or 'video', business={k: it['profile'].get(k) for k in ('business_name', 'industry', 'location', 'handle', 'products_services')},
                 source_url=p['source_url'] or '')
        saved = _clean_icp_context((it.get('profile') or {}).get('icp_context'))
        if saved:
            d['icp_context'] = saved
        cid = ((it.get('profile') or {}).get('campaign') or {}).get('id') or (saved or {}).get('campaign_id')
        if cid:
            d['campaign_id'] = cid
        sc = script_mode.loads(p['script'])
        if sc:  # lets the order form carry the same script (and uploaded photos, via script_ref) into the paid render
            if sc.get('mode') == 'storyboard':
                d['storyboard'] = {'scenes': len(sc.get('scenes') or []), 'photos': len(sc.get('photos') or [])}
            else:
                d['script'] = {'text': sc.get('text'), 'scenes': len(sc.get('scenes') or []), 'photos': len(sc.get('photos') or []), 'business_name': sc.get('business_name') or ''}
    return J(d)

async def api_preview_img(r):
    pid, fn = r.match_info['id'], r.match_info['fn']
    if not re.fullmatch(r'[\w]+', pid) or not re.fullmatch(r'preview-\d{1,2}\.jpg', fn):
        raise web.HTTPNotFound()
    path = os.path.join(core.FILES_DIR, 'previews', pid, fn)
    if not os.path.isfile(path):
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={'Cache-Control': 'private, max-age=3600'})

# ---------------- orders & payment ----------------
async def api_order_create(r):
    if not core.checkout_available():
        return J({'ok': False, 'error': 'Checkout is unavailable right now because content generation is not ready. Please try again later.'}, 503)
    try:
        b = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    c = core.cfg()
    admin = core.secret('SHOP_ADMIN_KEY')
    is_admin_test = bool(admin and hmac.compare_digest(r.headers.get('X-Shop-Admin', ''), admin) and b.get('test'))
    owner = owner_account(r)
    if owner and owner_orders_last_day() >= int(core.secret('OWNER_DAILY_CAP') or 10):
        return J({'ok': False, 'error': 'Owner test order limit reached (max %s per 24 hours).' % (core.secret('OWNER_DAILY_CAP') or 10)}, 429)
    pay_credits = str(b.get('pay_method') or '') == 'credits' and credits.enabled() and not owner
    wallet = wallet_email(r) if pay_credits else None
    if pay_credits and not wallet:
        return J({'ok': False, 'error': 'Open your credits wallet link or sign in first.'}, 401)
    icp_ctx = _clean_icp_context(b.get('icp_context'))
    camp = director.load(str(b.get('campaign_id') or (icp_ctx or {}).get('campaign_id') or ''))
    if camp:
        icp_ctx = _clean_icp_context(director.icp_from_campaign(camp, icp_ctx or {'icp': camp.get('icp') or 'local_ecom'}))
    script, _, serr = _request_script(b, allow_photos=False)  # order form: text only; uploaded photos ride along via script_ref
    if serr:
        return J({'ok': False, 'error': serr}, 400)
    sref = str(b.get('script_ref') or b.get('preview_id') or '')[:20]
    ref_prev = None
    psc = None
    psc_mode = ''
    if sref and re.fullmatch(r'\w{6,20}', sref):
        ref_prev = core.db().execute("SELECT * FROM previews WHERE id=? AND status='done'", (sref,)).fetchone()
        if ref_prev:
            try:
                raw_sc = json.loads(ref_prev['script'] or '{}')
                psc_mode = str((raw_sc or {}).get('mode') or '')
            except Exception:
                raw_sc = {}
            psc = script_mode.loads(ref_prev['script'])
            if not psc and isinstance(raw_sc, dict) and raw_sc.get('photos'):
                psc = raw_sc
            if psc and script is None and (str(b.get('input_mode') or '') == 'script' or psc.get('mode') == 'storyboard'):
                script = psc  # the free storyboard drives the paid video (27 Nov 2026)
            elif psc and script is not None and script.get('text') == psc.get('text'):
                script = psc  # same text: keep the already-split scenes and the photos
            elif psc and script is not None:
                script['photos'] = psc.get('photos') or []
            elif psc and script is None and psc.get('photos'):
                script = {'v': 1, 'text': '', 'mode': 'photos', 'scenes': [], 'business_name': psc.get('business_name') or '',
                          'lang': 'en', 'photos': list(psc.get('photos') or [])}
    if not icp_ctx and ref_prev and ref_prev['business_id']:
        biz_prev = core.db().execute('SELECT * FROM businesses WHERE id=?', (ref_prev['business_id'],)).fetchone()
        try:
            saved = (json.loads(biz_prev['profile'] or '{}').get('profile') or {}).get('icp_context') if biz_prev else None
        except Exception:
            saved = None
        icp_ctx = _clean_icp_context(saved)
    if not camp and ref_prev and ref_prev['business_id']:
        try:
            biz_prev = core.db().execute('SELECT * FROM businesses WHERE id=?', (ref_prev['business_id'],)).fetchone()
            saved_camp = ((json.loads(biz_prev['profile'] or '{}').get('profile') or {}).get('campaign') or {}) if biz_prev else {}
            camp = director.load(saved_camp.get('id') or (icp_ctx or {}).get('campaign_id'))
            if camp:
                icp_ctx = _clean_icp_context(director.icp_from_campaign(camp, icp_ctx or {'icp': camp.get('icp') or 'local_ecom'}))
        except Exception:
            pass
    scriptish = bool(script and script.get('text')) or str(b.get('input_mode') or '') == 'script' or psc_mode == 'storyboard'
    if not icp_ctx and not scriptish and not ref_prev and not b.get('preview_id'):
        return J({'ok': False, 'error': 'Finish the SaaS or local business brief first. The pack follows that brief.'}, 400)
    if icp_ctx and not (icp_ctx.get('output_formats') or []):
        return J({'ok': False, 'error': 'Choose at least one output format.'}, 400)
    problem = icp.order_problem(icp_ctx)
    if problem:
        return J({'ok': False, 'error': problem}, 400)
    sel = dict(b.get('selection') or {})
    if icp_ctx and icp_ctx.get('output_formats') and not sel.get('output_formats'):
        sel['output_formats'] = icp_ctx['output_formats']
    snap, err = core.price_selection(sel, enforce_min=not (is_admin_test or owner or pay_credits))
    if err:
        return J({'ok': False, 'error': _id_min_error(err)}, 400)
    if icp_ctx:
        snap['icp_context'] = icp_ctx
        snap['name'] = icp.pack_name(icp_ctx, snap.get('name') or '')
    if camp:
        snap['campaign'] = director.snapshot_for_order(camp)
        snap['campaign_id'] = camp['id']
    owner, deny = resolve_owner_checkout(r, b, owner)
    if deny:
        return deny
    if owner and owner_orders_last_day() >= int(core.secret('OWNER_DAILY_CAP') or 10):
        return J({'ok': False, 'error': 'Owner test order limit reached (max %s per 24 hours).' % (core.secret('OWNER_DAILY_CAP') or 10)}, 429)
    p = None
    if b.get('preview_id'):
        p = core.db().execute("SELECT * FROM previews WHERE id=? AND status='done'", (str(b.get('preview_id') or ''),)).fetchone()
        if not p:
            return J({'ok': False, 'error': 'That sample was not found. Please start a new order.'}, 400)
        biz = core.db().execute('SELECT * FROM businesses WHERE id=?', (p['business_id'],)).fetchone()
    else:
        source_url = str(b.get('url') or '').strip()[:300]
        email = (str(owner['email']).strip().lower() if owner else (wallet or str(b.get('email') or '').strip().lower()))[:200]
        script_only = bool(script and script.get('text') and not source_url)
        if (not source_url and not script_only) or not EMAIL_RE.match(email):
            return J({'ok': False, 'error': 'Enter your business link and a valid email.'}, 400)
        if str(b.get('website') or '').strip():
            return J({'ok': False, 'error': 'Request rejected.'}, 400)
        ok, why = (True, '') if owner else form_check(b)
        if not ok:
            return J({'ok': False, 'error': ('Captcha: ' + why) if captcha_enabled() else why[:1].upper() + why[1:], 'captcha': captcha_new() if captcha_enabled() else None, 'form_token': form_token_new()}, 400)
        bot = None if script_only else autofill._bot()
        if script_only:
            pass  # no link to validate: the profile is built from the script (worker) or reused from the script preview
        elif bot._af_is_ig_input(source_url):
            if not bot._af_ig_handle(source_url):
                return J({'ok': False, 'error': 'That Instagram link is not valid.', 'captcha': captcha_new() if captcha_enabled() else None}, 400)
        else:
            try:
                bot._af_check_url(source_url)
            except bot._AFError as e:
                return J({'ok': False, 'error': str(e), 'captcha': captcha_new() if captcha_enabled() else None}, 400)
        cust = upsert_customer(email)
        bid = core.new_id(10)
        if script_only:
            key = 'script:' + bid
            ref_biz = core.db().execute('SELECT profile FROM businesses WHERE id=?', (ref_prev['business_id'],)).fetchone() if ref_prev else None
            placeholder = json.loads(ref_biz['profile']) if ref_biz else {'profile': {'business_name': script.get('business_name') or 'Your business'}, 'images': [], 'pending_script_profile': True}
            if ref_biz and script.get('text') != (script_mode.loads(ref_prev['script']) or {}).get('text'):
                placeholder['pending_script_profile'] = True  # edited script: rebuild the profile from the new text
        else:
            key = core.source_key(source_url)
            placeholder = {'profile': {'business_name': key.split(':', 1)[-1]}, 'images': [], 'pending_autofill': True}
        if icp_ctx:
            placeholder['profile'] = _apply_icp_to_profile(placeholder.get('profile') or {}, icp_ctx)
        core.db().execute('INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                          (bid, cust, source_url, key, json.dumps(placeholder, ensure_ascii=False), '[]', core.now(), core.now()))
        biz = core.db().execute('SELECT * FROM businesses WHERE id=?', (bid,)).fetchone()
    pkg = snap
    pkg['output_language'] = 'en'  # 27 Nov 2026 (owner): English-only shop, whatever the page or client sends
    pkg['price_idr'] = snap['total_idr']
    utm = request_utm(r, b)
    utm_json = json.dumps(utm, ensure_ascii=False) if utm else None
    pkg_id = str(b.get('preset') or 'custom')[:20]
    is_test = 0
    if is_admin_test:
        is_test = 1  # admin-only: cheap test models (config test_models)
    tts_p = str(b.get('tts_provider') or c['tts']['default_provider']).lower()
    if tts_p not in ('elevenlabs', 'edge'):
        tts_p = c['tts']['default_provider']
    oid = 'RCH-' + time.strftime('%y%m%d') + '-' + core.new_id(6).upper()
    exp_min = c['order_payment_expiry_minutes']
    if owner:
        # Owner-verified: zero-revenue order, no payment provider call, production models (is_test=0), straight to the queue.
        now_ = core.now()
        core.db().execute('''INSERT INTO orders(id,customer_id,business_id,preview_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
            pay_provider,pay_ref,is_test,paid_at,created_at,updated_at,utm,script) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (oid, biz['customer_id'], biz['id'], p['id'] if p else None, 'internal_demo', pkg_id, json.dumps(pkg, ensure_ascii=False), 0, 'paid', tts_p,
             'internal', 'owner-bypass:' + oid, 0, now_, now_, now_, utm_json, script_mode.dumps(script)))
        core.db().execute('INSERT OR IGNORE INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)', (oid, 'queued', now_, now_, now_))
        core.log(oid, 'OWNER BYPASS order %s account=%s amount=0 (no payment provider call)' % (snap['name'], owner['id']))
        return J({'ok': True, 'order_id': oid, 'url': '/order/' + oid, 'owner_bypass': True})
    if pay_credits:
        return create_credits_order(r, b, oid, biz, p, pkg, pkg_id, tts_p, utm_json, script)
    try:
        # Global card checkout (Dodo, USD global price list) when the customer picks 'card'. The Indonesian IDR flow (/mulai/id) uses
        # PAYMENT_MODE: since 23 Nov 2026 that is 'dodo' (Ashari merchant inactive): Dodo card checkout for the USD equivalent of the IDR price.
        global_card = payments.dodo_enabled() and (str(b.get('pay_method') or '') == 'card' or payments.mode() == 'dodo')  # English-only: no ID card flow
        prov = payments.provider('dodo') if global_card else payments.provider()
        customer = core.db().execute('SELECT email FROM customers WHERE id=?', (biz['customer_id'],)).fetchone()
        profile = json.loads(biz['profile'] or '{}')
        extra = {}
        if prov.name == 'dodo' and global_card:
            extra = {'usd_cents': payments.snapshot_usd_cents(pkg)}
        elif prov.name == 'dodo':
            # 24 Nov 2026 (owner): /mulai/id charges exactly the EN USD list price per SKU ($0.99/$2.99/$4.99); IDR is display-only.
            cents = payments.snapshot_usd_cents(pkg)
            extra = {'usd_cents': cents, 'language': 'id'}
            pkg['id_card'] = True
            pkg['list_idr'] = pkg['price_idr']  # internal SKU units (price_selection); not what the customer pays
            pkg['price_idr'] = payments.approx_idr(cents)  # IDR estimate of the USD charge (order amount_idr, analytics value)
        if extra:
            pkg['usd_cents'] = extra['usd_cents']
        q = await asyncio.to_thread(prov.create_qr, oid, pkg['price_idr'], exp_min,
                                    customer_email=(customer['email'] if customer else ''),
                                    product_details='RACHEL: ' + str(profile.get('business_name') or pkg['name']), utm=utm, **extra)
    except payments.PaymentError as e:
        core.log(oid, 'payment create failed: %s' % e, 'error')
        return J({'ok': False, 'error': 'Checkout could not be created, please try again in a moment.', 'captcha': captcha_new() if (not p and captcha_enabled()) else None}, 502)
    pay_expires_at = q.get('expires_at') or (core.now() + exp_min * 60)
    core.db().execute('''INSERT INTO orders(id,customer_id,business_id,preview_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
        pay_provider,pay_ref,pay_qr_string,pay_qr_url,pay_expires_at,is_test,created_at,updated_at,utm,script) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (oid, biz['customer_id'], biz['id'], p['id'] if p else None, 'one_time', pkg_id, json.dumps(pkg, ensure_ascii=False), pkg['price_idr'], 'pending_payment', tts_p,
         prov.name, q['pay_ref'], q.get('qr_string'), q.get('qr_url'), pay_expires_at, is_test, core.now(), core.now(), utm_json, script_mode.dumps(script)))
    core.log(oid, 'order created %s amount=%d provider=%s test=%d script=%s' % (snap['name'], pkg['price_idr'], prov.name, is_test,
                                                                              (script or {}).get('mode') or 'none'))
    try:
        import capi; capi.save_ctx(oid, r, utm)
    except Exception:
        pass
    if pkg.get('usd_cents'):  # card checkout: report the real USD amount to the pixel
        return J({'ok': True, 'order_id': oid, 'url': '/order/' + oid, 'value': round(int(pkg['usd_cents']) / 100, 2), 'currency': 'USD'})
    return J({'ok': True, 'order_id': oid, 'url': '/order/' + oid, 'value': pkg['price_idr'], 'currency': 'IDR'})

def _order(oid):
    if not re.fullmatch(r'RCH-\d{6}-[A-Z0-9]{6,12}', oid or ''):
        return None
    return core.db().execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()

SUPPORT_EMAIL = 'yafizham@pethalvoid.com'

def video_failed(o):
    return str(o['error'] or '').startswith('video_render_failed')

def failed_message(o, source_failed):
    if source_failed:
        return core.brand_name() + ' could not read your business link. Sign in with your order email, then fix the link on this page.'
    if 'qc_stop' in str(o['error'] or ''):
        return (core.brand_name() + ' could not find enough real information about your business to make honest, specific content, so nothing was '
                'delivered and your payment will be refunded. Email %s with order ID %s, or order again with a link that describes '
                'your product or service.' % (SUPPORT_EMAIL, o['id']))
    if video_failed(o):
        return ('Sorry, the video could not be created and your payment will be refunded. Email %s '
                'with order ID %s.' % (SUPPORT_EMAIL, o['id']))
    return 'Your content could not be created. Check the order status in your account.'

async def api_order_get(r):
    o = _order(r.match_info['id'])
    if not o:
        return J({'ok': False, 'error': 'Order not found'}, 404)
    if o['status'] == 'pending_payment' and o['pay_expires_at'] and core.now() > o['pay_expires_at'] + 120:
        core.db().execute("UPDATE orders SET status='expired', updated_at=? WHERE id=? AND status='pending_payment'", (core.now(), o['id']))
        o = _order(o['id'])
    pkg = json.loads(o['package_snapshot'])
    biz = json.loads(core.db().execute('SELECT profile FROM businesses WHERE id=?', (o['business_id'],)).fetchone()['profile'])
    source_failed = o['status'] == 'failed' and bool(biz.get('pending_autofill'))
    account = current_account(r)
    own_order = bool(account and core.db().execute('SELECT 1 FROM customers WHERE id=? AND account_id=?',
                                                   (o['customer_id'], account['id'])).fetchone())
    shown_name = ((pkg.get('icp_context') or {}).get('business_name') or biz['profile'].get('business_name'))
    d = {'ok': True, 'id': o['id'], 'status': o['status'], 'internal_demo': o['kind'] == 'internal_demo', 'package': {'id': o['package'], 'name': pkg['name'], 'lines': pkg.get('lines')},
         'amount_label': core.rupiah(o['amount_idr']), 'business_name': shown_name,
         'pay_provider': o['pay_provider'], 'expires_at': o['pay_expires_at'], 'progress': json.loads(o['progress']) if o['progress'] else None,
         'queue_ahead': None,
         'source_recovery_available': source_failed,
         'can_correct_source': source_failed and own_order,
         'error': failed_message(o, source_failed) if o['status'] == 'failed' else None}
    d['lang'] = 'en'  # 27 Nov 2026 (owner): English-only shop; every order page renders in English
    if pkg.get('usd_cents'):
        d['amount_label'] = '$%.2f' % (int(pkg['usd_cents']) / 100)
    if o['pay_provider'] == 'credits':
        d['paid_with_credits'] = True
        d['credits'] = int(pkg.get('credits') or 0)
        d['amount_label'] = '%d credits' % d['credits']
        if o['status'] == 'failed':
            back = credits.order_refunded(o['id'])
            if source_failed:
                d['error'] = (core.brand_name() + ' could not read your business link. %d credits were returned to your balance. Sign in with your order email to fix the link and retry.' % back)
            else:
                d['error'] = ('Sorry, this content could not be created. %d credits were returned to your balance automatically. Finished items stay downloadable. Need help? Email %s with order ID %s.' % (back, SUPPORT_EMAIL, o['id']))
            d['credits_refunded'] = back
            d['contact_email'] = SUPPORT_EMAIL
    elif o['status'] == 'failed' and video_failed(o):
        d['refund_pending'] = True
        d['contact_email'] = SUPPORT_EMAIL
    d['track_purchase'] = bool(o['kind'] == 'one_time' and not o['is_test'] and int(o['amount_idr'] or 0) > 0 and o['paid_at']
                               and o['status'] in ('paid', 'generating', 'waiting_budget', 'done'))
    if d['track_purchase']:
        d['value'] = int(o['amount_idr']); d['currency'] = 'IDR'
        if pkg.get('usd_cents'):  # card orders: report the real USD charge
            d['value'] = round(int(pkg['usd_cents']) / 100, 2); d['currency'] = 'USD'
    if o['status'] == 'pending_payment':
        if o['pay_provider'] in ('ipaymu', 'dodo'):
            d['checkout_url'] = o['pay_qr_url']
            d['card_checkout'] = o['pay_provider'] == 'dodo'
            d['card_checkout_id'] = bool(pkg.get('id_card'))
        else:
            d['qr'] = '/api/shop/order/%s/qr.svg' % o['id'] if (o['pay_qr_string'] or o['pay_provider'] == 'mock') else o['pay_qr_url']
        d['mock'] = o['pay_provider'] == 'mock'
        if o['pay_provider'] == 'midtrans' and core.secret('MIDTRANS_IS_PRODUCTION', 'false').lower() not in ('1', 'true', 'yes'):
            d['sandbox_simulator'] = 'https://simulator.sandbox.midtrans.com/v2/qris/index'
    if o['status'] in ('paid', 'generating', 'waiting_budget'):
        j = core.db().execute('SELECT id FROM jobs WHERE order_id=?', (o['id'],)).fetchone()
        if j:
            d['queue_ahead'] = core.db().execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running') AND id<?", (j['id'],)).fetchone()[0]
    dl = core.db().execute('SELECT * FROM downloads WHERE order_id=? ORDER BY created_at DESC LIMIT 1', (o['id'],)).fetchone()
    if o['status'] in ('paid', 'generating', 'waiting_budget', 'done', 'failed'):
        its = []
        cnt = {}
        for row in core.db().execute('SELECT * FROM order_items WHERE order_id=? AND idx>=0 ORDER BY idx', (o['id'],)):
            dd = json.loads(row['data'] or '{}')
            cnt[row['kind']] = cnt.get(row['kind'], 0) + 1
            x = {'kind': row['kind'], 'label': gen.LABEL[row['kind']] + ' %d' % cnt[row['kind']], 'status': row['status'], 'funnel': dd.get('funnel'),
                 'title': dd.get('title')}
            if row['status'] == 'done' and dl and core.now() <= dl['expires_at']:
                x['files'] = [{'name': os.path.basename(f), 'url': '/dl/%s/%s' % (dl['token'], f)} for f in dd.get('files', [])[:1]]
                if row['kind'] == 'carousel':
                    pz = next((f for f in dd['files'] if f.endswith('.zip')), dd['files'][1])
                    x['files'].append({'name': os.path.basename(pz), 'url': '/dl/%s/%s' % (dl['token'], pz)})
            its.append(x)
        d['items'] = its
    if o['status'] == 'done':
        if dl and dl['path']:
            d['download'] = {'url': '/dl/' + dl['token'], 'expires_label': core.fmt_time(dl['expires_at']), 'expired': core.now() > dl['expires_at'],
                             'emailed': bool(dl['emailed_at']), 'size_mb': round(os.path.getsize(dl['path']) / 1e6, 1) if os.path.isfile(dl['path']) else None}
    up = core.cfg().get('upsell', {}).get('autopost') or {}
    if up.get('enabled') and o['status'] in ('paid', 'generating', 'waiting_budget', 'done'):
        d['upsell'] = {k: up.get(k) for k in ('name', 'price_label', 'eyebrow', 'headline', 'body', 'terms', 'cta', 'thanks')}
        d['upsell']['joined'] = bool(core.db().execute('SELECT 1 FROM subscription_waitlist WHERE order_id=?', (o['id'],)).fetchone())
    return J(d)

async def api_order_correct_source(r):
    o = _order(r.match_info['id'])
    account = current_account(r)
    if not o or not account or not core.db().execute(
            'SELECT 1 FROM customers WHERE id=? AND account_id=?', (o['customer_id'], account['id'])).fetchone():
        return J({'ok': False, 'error': 'Sign in with your order email to fix the link.'}, 403)
    biz = core.db().execute('SELECT * FROM businesses WHERE id=?', (o['business_id'],)).fetchone()
    profile = json.loads(biz['profile'] or '{}')
    if o['status'] != 'failed' or not profile.get('pending_autofill'):
        return J({'ok': False, 'error': 'This order does not need a link fix.'}, 409)
    if core.db().execute('SELECT 1 FROM order_items WHERE order_id=? AND status=?', (o['id'], 'done')).fetchone():
        return J({'ok': False, 'error': 'Some content is already made; the link can no longer be changed.'}, 409)
    try:
        body = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Invalid request.'}, 400)
    url = str(body.get('url') or '').strip()[:300]
    if not url:
        return J({'ok': False, 'error': 'Enter a working business link.'}, 400)
    bot = autofill._bot()
    if bot._af_is_ig_input(url):
        if not bot._af_ig_handle(url):
            return J({'ok': False, 'error': 'That Instagram link is not valid.'}, 400)
    else:
        try:
            bot._af_check_url(url)
        except bot._AFError as e:
            return J({'ok': False, 'error': str(e)}, 400)
    if o['pay_provider'] == 'credits':  # the failure refunded the credits: hold them again before re-queueing
        need = int(json.loads(o['package_snapshot']).get('credits') or 0) - credits.order_net_spent(o['id'])
        if need > 0:
            spender = core.db().execute("SELECT email FROM credit_ledger WHERE order_id=? AND kind='spend' ORDER BY id LIMIT 1", (o['id'],)).fetchone()
            try:
                credits.spend_for_order(spender['email'] if spender else account['email'], o['id'], need)
            except credits.CreditError:
                return J({'ok': False, 'error': 'Not enough credits to retry (needs %d credits).' % need}, 402)
    db = core.db()
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute('UPDATE businesses SET source_url=?,source_key=?,profile=?,assets=?,updated_at=? WHERE id=?',
                   (url, core.source_key(url),
                    json.dumps({'profile': {'business_name': core.source_key(url).split(':',1)[-1]},
                                'images': [], 'pending_autofill': True}), '[]', core.now(), biz['id']))
        db.execute('UPDATE orders SET status=?,error=NULL,progress=?,updated_at=? WHERE id=?',
                   ('paid', json.dumps({'step': 'Link updated; queued again', 'done': 0, 'total': 1}), core.now(), o['id']))
        db.execute('UPDATE jobs SET status=?,attempts=0,run_after=0,last_error=NULL,updated_at=? WHERE order_id=?',
                   ('queued', core.now(), o['id']))
        db.execute('COMMIT')
    except Exception:
        db.execute('ROLLBACK')
        raise
    core.log(o['id'], 'customer corrected business source; queued again')
    return J({'ok': True})

WAIT_HITS = {}
async def api_waitlist(r):
    """Early-access waitlist for the (future) Auto-Post subscription: email + order_id + business URL."""
    try:
        b = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    o = _order(str(b.get('order_id') or ''))
    if not o or o['status'] not in ('paid', 'generating', 'waiting_budget', 'done'):
        return J({'ok': False, 'error': 'Order not found'}, 404)
    ip = client_ip(r); k = (ip, core.today())
    WAIT_HITS[k] = WAIT_HITS.get(k, 0) + 1
    if WAIT_HITS[k] > 20:
        return J({'ok': False, 'error': 'Too many attempts, try again tomorrow.'}, 429)
    email = str(b.get('email') or '').strip().lower()[:200]
    if not email:
        row = core.db().execute('SELECT email FROM customers WHERE id=?', (o['customer_id'],)).fetchone()
        email = row['email'] if row else ''
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return J({'ok': False, 'error': 'Invalid email'}, 400)
    bz = core.db().execute('SELECT source_url FROM businesses WHERE id=?', (o['business_id'],)).fetchone()
    core.db().execute('INSERT OR IGNORE INTO subscription_waitlist(email, order_id, business_url, product, ip, created_at) VALUES(?,?,?,?,?,?)',
                      (email, o['id'], bz['source_url'] if bz else None, 'autopost', ip, core.now()))
    core.log(o['id'], 'waitlist autopost joined', 'info')
    return J({'ok': True, 'message': core.cfg()['upsell']['autopost']['thanks']})

async def api_order_qr(r):
    o = _order(r.match_info['id'])
    if not o:
        raise web.HTTPNotFound()
    if o['pay_provider'] == 'mock':
        h = hashlib.sha256(o['id'].encode()).digest() * 13
        cells = ''.join('<rect x="%d" y="%d" width="10" height="10"/>' % (20 + (i % 20) * 10, 20 + (i // 20) * 10)
                        for i in range(400) if h[i] % 3 == 0)
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240"><rect width="240" height="240" rx="16" fill="#fff"/>'
               '<g fill="#26060f" opacity=".55">' + cells + '</g><rect x="30" y="92" width="180" height="56" rx="12" fill="#ff2e88"/>'
               '<text x="120" y="118" text-anchor="middle" font-family="sans-serif" font-weight="800" font-size="17" fill="#fff">QR CONTOH</text>'
               '<text x="120" y="139" text-anchor="middle" font-family="sans-serif" font-weight="700" font-size="12" fill="#fff">SANDBOX - jangan dipindai</text></svg>')
        return web.Response(text=svg, content_type='image/svg+xml')
    if not o['pay_qr_string']:
        raise web.HTTPNotFound()
    import segno
    buf = io.BytesIO()
    segno.make(o['pay_qr_string'], error='m').save(buf, kind='svg', scale=6, border=2, dark='#26060f')
    return web.Response(body=buf.getvalue(), content_type='image/svg+xml', headers={'Cache-Control': 'no-store'})

async def handle_notification(provider_name, body, headers=None, raw_body=None):
    """THE payment webhook handler (real Midtrans notifications and the sandbox simulation both land here)."""
    prov = payments.provider(provider_name)
    ok, why = prov.verify_notification(body, headers, raw_body)
    if not ok:
        core.log(body.get('order_id'), 'webhook rejected (%s): %s' % (provider_name, why), 'warn')
        return 403, {'ok': False}
    if str(prov.notification_order_id(body) or '').startswith('SUB-'):  # subscription branch (flag-gated); one-time path below untouched
        import subscriptions
        if not subscriptions.enabled():
            return 404, {'ok': False}
        return await asyncio.to_thread(lambda: subscriptions.handle_notification(core.db(), prov, body))
    if str(prov.notification_order_id(body) or '').startswith('CRD-'):  # credit pack purchase (27 Nov 2026)
        return await asyncio.to_thread(credits.handle_dodo_notification, prov, body)
    o = _order(str(prov.notification_order_id(body)))
    if not o or o['pay_provider'] != prov.name:
        return 404, {'ok': False}
    ev_id = prov.notification_event_id(body)
    core.db().execute('INSERT OR IGNORE INTO payment_events(order_id,provider,event_id,status,amount,raw,created_at) VALUES(?,?,?,?,?,?,?)',
                      (o['id'], prov.name, ev_id, prov.notification_status(body), int(float(prov.notification_amount(body) or 0)),
                       json.dumps({k: v for k, v in body.items() if k not in ('signature_key', 'signature')})[:4000], core.now()))
    # Re-check with the provider API: never trust the notification body alone.
    try:
        st = await asyncio.to_thread(prov.fetch_status, o['id'], body)
    except Exception as e:
        core.log(o['id'], 'status re-check failed: %s' % str(e)[:160], 'error')
        return 502, {'ok': False}
    state = payments.classify(st.get('transaction_status'), st.get('fraud_status'))
    amount_ok = st.get('gross_amount') is not None and int(float(st['gross_amount'])) == int(o['amount_idr'])
    if state == 'paid' and amount_ok:
        cur = core.db().execute("UPDATE orders SET status='paid', paid_at=?, updated_at=? WHERE id=? AND status IN ('pending_payment','expired')",
                                (core.now(), core.now(), o['id']))
        if cur.rowcount:
            core.db().execute('INSERT OR IGNORE INTO jobs(order_id,status,created_at,updated_at) VALUES(?,?,?,?)', (o['id'], 'queued', core.now(), core.now()))
            core.db().execute('INSERT INTO downloads(token,order_id,path,expires_at,created_at) VALUES(?,?,?,?,?)',
                              (core.new_id(24), o['id'], '', core.now() + core.cfg()['download_valid_days'] * 86400, core.now()))
            core.log(o['id'], 'PAID via %s -> queued for generation' % prov.name)
            try:
                import capi; capi.send_purchase(o)
            except Exception as e:
                core.log(o['id'], 'capi hook error: %s' % str(e)[:120], 'error')
    elif state == 'paid':
        core.log(o['id'], 'amount mismatch: got %s expected %s' % (st.get('gross_amount'), o['amount_idr']), 'error')
    elif state == 'failed' and o['status'] == 'pending_payment':
        core.db().execute("UPDATE orders SET status='expired', updated_at=? WHERE id=?", (core.now(), o['id']))
    return 200, {'ok': True}

async def api_webhook_midtrans(r):
    try:
        body = await r.json()
    except Exception:
        return J({'ok': False}, 400)
    code, d = await handle_notification('midtrans', body)
    return J(d, code)

async def api_webhook_ashari(r):
    try:
        raw_body = await r.read()
        body = json.loads(raw_body.decode())
    except Exception:
        return J({'ok': False}, 400)
    code, data = await handle_notification('ashari', body, r.headers, raw_body)
    return J(data, code)

async def api_webhook_dodo(r):
    try:
        raw_body = await r.read()
        body = json.loads(raw_body.decode())
    except Exception:
        return J({'ok': False}, 400)
    if not str(body.get('type') or '').startswith('payment.'):
        return J({'ok': True, 'ignored': True})  # refunds/disputes/etc: acknowledged, handled manually for now
    code, data = await handle_notification('dodo', body, r.headers, raw_body)
    return J(data, code)

async def api_mock_pay(r):
    if payments.mode() != 'mock':
        raise web.HTTPNotFound()
    o = _order(r.match_info['id'])
    if not o or o['pay_provider'] != 'mock':
        raise web.HTTPNotFound()
    if o['status'] != 'pending_payment':
        return J({'ok': True, 'status': o['status']})
    body = payments.Mock().simulated_notification(o)
    code, d = await handle_notification('mock', body)
    return J(d, code)

async def p_download(r):
    tok = r.match_info['token']
    if not re.fullmatch(r'[\w]{20,64}', tok):
        raise web.HTTPNotFound()
    dl = core.db().execute('SELECT * FROM downloads WHERE token=?', (tok,)).fetchone()
    if not dl or not dl['path'] or not os.path.isfile(dl['path']):
        raise web.HTTPNotFound()
    if core.now() > dl['expires_at']:
        return web.Response(status=410, text='<meta charset=utf-8><body style="font-family:sans-serif;padding:40px">This download link has expired (valid for 7 days). '
                            'Create a new order at <a href="/">sahira.pethalvoid.com</a>.</body>', content_type='text/html')
    core.db().execute('UPDATE downloads SET hits=hits+1 WHERE token=?', (tok,))
    return web.FileResponse(dl['path'], headers={'Content-Disposition': 'attachment; filename="%s"' % os.path.basename(dl['path']), 'X-Robots-Tag': 'noindex'})

async def p_download_item(r):
    tok, rel = r.match_info['token'], r.match_info['rel']
    if not re.fullmatch(r'[\w]{20,64}', tok) or not re.fullmatch(r'(poster|carousel|video)/[\w./-]{3,80}', rel) or '..' in rel:
        raise web.HTTPNotFound()
    dl = core.db().execute('SELECT * FROM downloads WHERE token=?', (tok,)).fetchone()
    if not dl:
        raise web.HTTPNotFound()
    if core.now() > dl['expires_at']:
        return web.Response(status=410, text='Link expired')
    ok = False
    for row in core.db().execute("SELECT data FROM order_items WHERE order_id=? AND status='done' AND idx>=0", (dl['order_id'],)):
        if rel in json.loads(row['data'] or '{}').get('files', []):
            ok = True; break
    if not ok:
        raise web.HTTPNotFound()
    path = os.path.join(core.FILES_DIR, 'orders', dl['order_id'], 'pack', rel)
    if not os.path.isfile(path):
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={'Content-Disposition': 'attachment; filename="%s"' % os.path.basename(path), 'X-Robots-Tag': 'noindex'})

async def health(r):
    q = core.db().execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status").fetchall()
    return J({'ok': True, 'checkout': payments.readiness(),
              'email_login_ready': mailer.login_configured(),
              'autopost_available': bool((core.cfg().get('upsell', {}).get('autopost') or {}).get('enabled')),
              'jobs': {x['status']: x['n'] for x in q},
              'credits': credits_health()})

def credits_health():
    """Daily-check counters (27 Nov 2026): live purchases by status, credits outstanding, and two must-be-zero alarms."""
    db = core.db()
    try:
        return {'enabled': credits.enabled(),
                'purchases': {x[0]: x[1] for x in db.execute('SELECT status, COUNT(*) FROM credit_purchases WHERE is_test=0 GROUP BY status')},
                'outstanding': int(db.execute('SELECT COALESCE(SUM(delta),0) FROM credit_ledger').fetchone()[0]),
                'negative_balances': db.execute('SELECT COUNT(*) FROM (SELECT email FROM credit_ledger GROUP BY email HAVING SUM(delta)<0)').fetchone()[0],
                'failed_credit_orders_unrefunded': len(credits.unrefunded_failed_orders())}
    except Exception as e:
        return {'error': type(e).__name__}

def _admin_ok(r):
    k = core.secret('SHOP_ADMIN_KEY')
    return bool(k and hmac.compare_digest(r.headers.get('X-Shop-Admin', ''), k))

async def api_admin_subs_list(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    import subscriptions; subscriptions.ensure_schema(core.db())
    subs = [dict(x) for x in core.db().execute('SELECT * FROM subscriptions ORDER BY created_at DESC LIMIT 200')]
    ch = [{k: v for k, v in dict(x).items() if k != 'qr_string'} for x in core.db().execute('SELECT * FROM subscription_charges ORDER BY created_at DESC LIMIT 200')]
    return J({'ok': True, 'subscriptions': subs, 'charges': ch})

async def api_admin_subs_start(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    import subscriptions
    b = await r.json()
    acct = core.db().execute('SELECT * FROM accounts WHERE email=?', (str(b.get('email') or '').strip().lower(),)).fetchone()
    if not acct: return J({'ok': False, 'error': 'account not found'}, 404)
    try:
        sub, ch = await asyncio.to_thread(lambda: subscriptions.start_subscription(core.db(), account_id=acct['id'], prov=payments.provider('ashari'), email=acct['email']))
    except (payments.PaymentError, ValueError) as e:
        return J({'ok': False, 'error': str(e)[:200]}, 502)
    return J({'ok': True, 'subscription_id': sub['id'], 'reference': ch['reference'], 'amount_idr': ch['amount_idr'], 'qr_url': ch['qr_url']})

async def api_admin_subs_renew(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    import subscriptions
    b = await r.json() if r.can_read_body else {}
    dry = b.get('dry_run', True) is not False
    out = await asyncio.to_thread(lambda: subscriptions.renew_due(core.db(), payments.provider('ashari'), days_before=int(b.get('days_before', 3)), dry_run=dry))
    return J({'ok': True, 'dry_run': dry, 'result': [{k: v for k, v in x.items() if k != 'qr_string'} for x in out]})

# ---- customer subscription page (registered only when SUBSCRIPTIONS_ENABLED=1) ----
async def p_langganan(r):
    return web.Response(text=page('langganan.html'), content_type='text/html')

def _sub_plans():
    ups = core.cfg().get('upsell', {})
    out = [{'id': k, 'name': v.get('name') or k, 'price_idr': int(v['price_idr'])} for k, v in ups.items()
           if isinstance(v, dict) and v.get('price_idr')]
    return sorted(out, key=lambda x: x['price_idr'])

async def api_subs_plans(r):
    pl = _sub_plans()
    return J({'ok': True, 'plans': pl, 'default': pl[0]['id'] if pl else None})

async def api_subs_start(r):
    import subscriptions
    try:
        b = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Permintaan tidak valid.'}, 400)
    email = str(b.get('email') or '').strip().lower()
    biz = str(b.get('business_url') or '').strip()[:300]
    if not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}', email):
        return J({'ok': False, 'error': 'Email tidak valid.'}, 400)
    if not re.match(r'https?://[^\s<>"]{3,}', biz):
        return J({'ok': False, 'error': 'Link bisnis harus diawali https://'}, 400)
    plans = {p['id']: p for p in _sub_plans()}
    plan_id = str(b.get('plan_id') or '') or (min(plans.values(), key=lambda p: p['price_idr'])['id'] if plans else '')
    if plan_id not in plans:
        return J({'ok': False, 'error': 'Paket tidak tersedia.'}, 400)
    conn = core.db(); subscriptions.ensure_schema(conn)
    acct = conn.execute('SELECT * FROM accounts WHERE email=?', (email,)).fetchone()
    if acct:
        n = conn.execute("""SELECT COUNT(*) FROM subscription_charges c JOIN subscriptions s ON s.id=c.subscription_id
            WHERE s.account_id=? AND c.status='pending' AND c.created_at>?""", (acct['id'], core.now() - 86400)).fetchone()[0]
        if n >= 3:
            return J({'ok': False, 'error': 'Terlalu banyak QRIS tertunda untuk email ini. Coba lagi besok.'}, 429)
    else:
        aid = 'acct-' + core.new_id(12).lower()
        conn.execute('INSERT OR IGNORE INTO accounts(id,email,created_at,updated_at) VALUES(?,?,?,?)', (aid, email, core.now(), core.now()))
        acct = conn.execute('SELECT * FROM accounts WHERE email=?', (email,)).fetchone()
    try:
        sub, ch = await asyncio.to_thread(lambda: subscriptions.start_subscription(core.db(), account_id=acct['id'], plan_id=plan_id,
                                                                                   prov=payments.provider('ashari'), email=email))
    except (payments.PaymentError, ValueError) as e:
        core.log(None, 'SUB start failed: %s' % str(e)[:160], 'error')
        return J({'ok': False, 'error': 'QRIS belum bisa dibuat, coba lagi sebentar lagi.'}, 502)
    conn.execute('UPDATE subscriptions SET metadata=json_set(COALESCE(metadata,\'{}\'),\'$.business_url\',?) WHERE id=?', (biz, sub['id']))
    return J({'ok': True, 'reference': ch['reference'], 'amount_idr': ch['amount_idr']})

def _sub_charge(ref):
    if not re.fullmatch(r'SUB-[\w-]{3,60}', ref):
        return None
    import subscriptions; subscriptions.ensure_schema(core.db())
    return core.db().execute('SELECT * FROM subscription_charges WHERE reference=?', (ref,)).fetchone()

async def api_subs_status(r):
    ch = _sub_charge(r.match_info['ref'])
    if not ch: raise web.HTTPNotFound()
    s = core.db().execute('SELECT status,current_period_end FROM subscriptions WHERE id=?', (ch['subscription_id'],)).fetchone()
    return J({'ok': True, 'charge_status': ch['status'], 'subscription_status': s['status'] if s else None,
              'period_end': s['current_period_end'] if s and ch['status'] == 'paid' else None})

async def api_subs_qr(r):
    ch = _sub_charge(r.match_info['ref'])
    if not ch or not ch['qr_string'] or ch['status'] != 'pending': raise web.HTTPNotFound()
    import segno
    buf = io.BytesIO()
    segno.make(ch['qr_string'], error='m').save(buf, kind='svg', scale=6, border=2, dark='#26060f')
    return web.Response(body=buf.getvalue(), content_type='image/svg+xml', headers={'Cache-Control': 'no-store'})

async def api_admin_owner_trial(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    import subscriptions
    owners = owner_emails()
    acct = next((a for a in core.db().execute('SELECT * FROM accounts') if a['email'].lower() in owners), None)
    if not acct: return J({'ok': False, 'error': 'owner account not found'}, 404)
    sub, planned = subscriptions.start_owner_trial(core.db(), account_id=acct['id'])
    return J({'ok': True, 'subscription': sub, 'planned_post': planned, 'published': False})

async def api_admin_autopost_queue(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    import autopost
    return J({'ok': True, 'live': False, 'queue': autopost.queue(core.db())})

INTEREST_HITS = {}
def _interest_db():
    c = core.db()
    c.execute("""CREATE TABLE IF NOT EXISTS autopost_interest(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL NOT NULL,
                 action TEXT NOT NULL, page TEXT, email TEXT, ip_hash TEXT, ua TEXT)""")
    return c

async def api_interest(r):
    """Demand test for a future 'fully automated daily posting' feature: counts clicks + optional emails. No payment."""
    try:
        b = await r.json()
    except Exception:
        return J({'ok': False, 'error': 'Invalid data'}, 400)
    action = str(b.get('action') or '')
    if action not in ('click', 'email'):
        return J({'ok': False, 'error': 'Invalid action'}, 400)
    ip = client_ip(r); k = (ip, core.today())
    INTEREST_HITS[k] = INTEREST_HITS.get(k, 0) + 1
    if INTEREST_HITS[k] > 30:
        return J({'ok': False, 'error': 'Too many requests, try again tomorrow.'}, 429)
    email = str(b.get('email') or '').strip().lower()[:200]
    if action == 'email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return J({'ok': False, 'error': 'Please enter a valid email.'}, 400)
    page = re.sub(r'[^A-Za-z0-9/_.-]', '', str(b.get('page') or ''))[:80]
    _interest_db().execute('INSERT INTO autopost_interest(created_at,action,page,email,ip_hash,ua) VALUES(?,?,?,?,?,?)',
                           (core.now(), action, page, email if action == 'email' else None, core.hash_ip(ip), (r.headers.get('User-Agent') or '')[:160]))
    return J({'ok': True})

def interest_stats():
    c = _interest_db()
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    return {'clicks': q("SELECT COUNT(*) FROM autopost_interest WHERE action='click'"),
            'unique_clickers': q("SELECT COUNT(DISTINCT ip_hash) FROM autopost_interest WHERE action='click'"),
            'emails': q("SELECT COUNT(DISTINCT email) FROM autopost_interest WHERE action='email'"),
            'by_page': {p: n for p, n in c.execute("SELECT page, COUNT(*) FROM autopost_interest WHERE action='click' GROUP BY page")},
            'by_day': {d: n for d, n in c.execute("SELECT date(created_at,'unixepoch','+7 hours'), COUNT(*) FROM autopost_interest WHERE action='click' GROUP BY 1 ORDER BY 1")}}

async def api_admin_interest(r):
    if not _admin_ok(r): raise web.HTTPNotFound()
    return J({'ok': True, **interest_stats()})

# ---------------- credit packs (27 Nov 2026) ----------------
WALLET_COOKIE = 'rachel_wallet'
CREDIT_HITS = {}

def wallet_email(r):
    """Email that owns the credit balance for this browser: an email-OTP login session first, else the signed wallet link cookie."""
    acc = current_account(r)
    if acc and acc['email']:
        return credits.norm_email(acc['email'])
    return credits.email_for_wallet_token(SECRET, r.cookies.get(WALLET_COOKIE))

def _set_wallet_cookie(resp, purchase):
    resp.set_cookie(WALLET_COOKIE, credits.wallet_token(SECRET, purchase), max_age=400 * 86400, httponly=True, secure=True, samesite='Lax', path='/')

def _mask(email):
    u, _, d = str(email or '').partition('@')
    return (u[:2] + '***@' + d) if d else ''

def create_credits_order(r, b, oid, biz, p, pkg, pkg_id, tts_p, utm_json, script):
    email = wallet_email(r)
    en = True  # English-only shop (27 Nov 2026)
    if not email:
        return J({'ok': False, 'error': 'Open your credits wallet link or sign in first.'}, 401)
    cost = credits.selection_cost(pkg)
    pkg['credits'] = cost
    pkg['page_lang'] = 'en'
    pkg['paid_with'] = 'credits'
    cust = upsert_customer(email)
    now_ = core.now()

    def insert(db):
        db.execute('''INSERT INTO orders(id,customer_id,business_id,preview_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
            pay_provider,pay_ref,is_test,paid_at,created_at,updated_at,utm,script) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (oid, cust, biz['id'], p['id'] if p else None, 'one_time', pkg_id, json.dumps(pkg, ensure_ascii=False), 0, 'paid', tts_p,
             'credits', 'credits:' + oid, 0, now_, now_, now_, utm_json, script_mode.dumps(script)))
        db.execute('INSERT OR IGNORE INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)', (oid, 'queued', now_, now_, now_))
        db.execute('INSERT INTO downloads(token,order_id,path,expires_at,created_at) VALUES(?,?,?,?,?)',
                   (core.new_id(24), oid, '', now_ + core.cfg()['download_valid_days'] * 86400, now_))
    try:
        left = credits.spend_for_order(email, oid, cost, insert_order=insert)
    except credits.CreditError as e:
        bal = credits.balance(email)
        return J({'ok': False, 'credits_needed': cost, 'credits_balance': bal,
                  'error': ('Not enough credits: this order needs %d, your balance is %d.' if en else
                            'Kredit tidak cukup: pesanan ini butuh %d, saldomu %d.') % (cost, bal)}, 402)
    core.log(oid, 'order created %s paid with %d credits (left %d) script=%s' % (pkg['name'], cost, left, (script or {}).get('mode') or 'none'))
    return J({'ok': True, 'order_id': oid, 'url': '/order/' + oid, 'paid_with_credits': True, 'credits_spent': cost, 'credits_left': left})

async def p_credits(r):
    html = page('credits.html')
    return web.Response(text=html, content_type='text/html', headers={'Cache-Control': 'no-store'})

async def p_wallet_link(r):
    tok = r.match_info['token']
    email = credits.email_for_wallet_token(SECRET, tok)
    dest = '/mulai/credits'  # English-only (old ?l=id links land on the English wallet)
    resp = web.HTTPFound(dest + ('' if email else '?w=invalid'))
    if email:
        resp.set_cookie(WALLET_COOKIE, tok, max_age=400 * 86400, httponly=True, secure=True, samesite='Lax', path='/')
    resp.headers['X-Robots-Tag'] = 'noindex'
    resp.headers['Cache-Control'] = 'no-store'
    raise resp

async def api_credits_me(r):
    email = wallet_email(r)
    if not email:
        return J({'ok': False, 'signed_in': False, 'login_enabled': mailer.login_configured()}, 401)
    via = 'login' if current_account(r) else 'wallet'
    return J({'ok': True, 'signed_in': True, 'email': email, 'via': via, 'balance': credits.balance(email),
              'costs': credits.costs(), 'history': credits.history(email, 30)})

async def api_credits_checkout(r):
    try:
        b = await r.json()
        if not isinstance(b, dict):
            raise ValueError
    except Exception:
        return J({'ok': False, 'error': 'Invalid request'}, 400)
    if str(b.get('website') or '').strip():
        return J({'ok': False, 'error': 'Request rejected.'}, 400)
    owner, deny = resolve_owner_checkout(r, b, owner_account(r))
    if deny:
        return deny
    if owner:
        credits.ensure_schema()
        pk = credits.pack(str(b.get('pack_id') or ''))
        if not pk:
            return J({'ok': False, 'error': 'Unknown pack.'}, 400)
        if owner_orders_last_day() >= int(core.secret('OWNER_DAILY_CAP') or 10):
            return J({'ok': False, 'error': 'Owner test order limit reached (max %s per 24 hours).' % (core.secret('OWNER_DAILY_CAP') or 10)}, 429)
        since = core.now() - 86400
        granted_n = core.db().execute("SELECT COUNT(*) FROM credit_purchases WHERE pay_ref LIKE 'owner-password:%' AND created_at>?", (since,)).fetchone()[0]
        if granted_n >= int(core.secret('OWNER_DAILY_CAP') or 10):
            return J({'ok': False, 'error': 'Owner test order limit reached (max %s per 24 hours).' % (core.secret('OWNER_DAILY_CAP') or 10)}, 429)
        try:
            pur = credits.grant_owner_pack(owner['email'], pk['id'], request_utm(r, b) or None)
        except Exception:
            return J({'ok': False, 'error': 'Checkout could not be created, please try again in a moment.'}, 502)
        resp = J({'ok': True, 'purchase_id': pur['id'], 'granted': True, 'url': '/mulai/credits', 'credits': pur['credits']})
        _set_wallet_cookie(resp, pur)
        return resp
    if not (credits.enabled() and payments.dodo_enabled()):
        return J({'ok': False, 'error': 'Credit packs are not available right now.'}, 503)
    lang = 'en'  # English-only shop (27 Nov 2026)
    pk = credits.pack(str(b.get('pack_id') or ''))
    if not pk:
        return J({'ok': False, 'error': 'Unknown pack.' if lang == 'en' else 'Paket tidak dikenal.'}, 400)
    email = str(b.get('email') or '').strip().lower()[:200] or (wallet_email(r) or '')
    if not EMAIL_RE.match(email):
        return J({'ok': False, 'error': 'Please enter a valid email.' if lang == 'en' else 'Please enter a valid email.'}, 400)
    admin = core.secret('SHOP_ADMIN_KEY')
    is_test = 1 if (admin and hmac.compare_digest(r.headers.get('X-Shop-Admin', ''), admin) and b.get('test')) else 0
    if not is_test:
        key = client_ip(r)
        recent = [t for t in CREDIT_HITS.get(key, []) if t > core.now() - 3600]
        if len(recent) >= 10:
            return J({'ok': False, 'error': 'Too many checkouts, try again later.' if lang == 'en' else 'Terlalu banyak percobaan, coba lagi nanti.'}, 429)
        CREDIT_HITS[key] = recent + [core.now()]
    utm = request_utm(r, b)
    try:
        pur = await asyncio.to_thread(credits.create_purchase, email, pk['id'], lang, is_test, utm or None)
    except Exception:
        return J({'ok': False, 'error': 'Checkout could not be created, please try again in a moment.' if lang == 'en' else
                  'Checkout belum bisa dibuat, coba lagi sebentar lagi.'}, 502)
    return J({'ok': True, 'purchase_id': pur['id'], 'checkout_url': pur['checkout_url'], 'usd_cents': pur['usd_cents'], 'credits': pur['credits']})

async def api_credits_purchase(r):
    pur = credits.get_purchase(r.match_info['id'])
    if not pur:
        return J({'ok': False, 'error': 'not found'}, 404)
    pay_id = str(r.query.get('payment_id') or '')
    if pur['status'] == 'pending' and re.fullmatch(r'pay_[A-Za-z0-9]{6,64}', pay_id):
        # Return from Dodo before the webhook arrived: re-check THIS payment with the Dodo API (same checks as the webhook).
        try:
            prov = payments.provider('dodo')
            st = await asyncio.to_thread(prov.fetch_pack_payment, {'data': {'payment_id': pay_id}})
            if (payments.classify(st.get('status')) == 'paid' and (st.get('metadata') or {}).get('purchase_id') == pur['id']
                    and str(st.get('currency') or '').upper() == 'USD' and int(st.get('total_amount') or -1) >= int(pur['usd_cents'])):
                await asyncio.to_thread(credits.grant_purchase, pur['id'], pay_id)
                pur = credits.get_purchase(pur['id'])
        except Exception as e:
            core.log(pur['id'], 'credit return re-check failed: %s' % str(e)[:120], 'warn')
    d = {'ok': True, 'id': pur['id'], 'status': pur['status'], 'pack_id': pur['pack_id'], 'credits': pur['credits'],
         'usd_cents': pur['usd_cents'], 'email': _mask(pur['email'])}
    resp_extra = None
    if pur['status'] == 'paid':
        d['balance'] = credits.balance(pur['email'])
        d['wallet_url'] = core.cfg()['base_url'].rstrip('/') + '/mulai/w/' + credits.wallet_token(SECRET, pur)
        resp_extra = pur
    elif pur['status'] == 'pending':
        d['checkout_url'] = pur['checkout_url']
    resp = J(d)
    if resp_extra:
        _set_wallet_cookie(resp, resp_extra)
    return resp

async def api_credits_forget(r):
    resp = J({'ok': True})
    resp.del_cookie(WALLET_COOKIE, path='/')
    return resp


def make_app():
    core.init_db()
    credits.ensure_schema()
    app = web.Application(client_max_size=256 * 1024)
    app.router.add_get('/', p_home)
    app.router.add_get('/robots.txt', p_robots)
    app.router.add_get('/sitemap.xml', p_sitemap)
    app.router.add_get('/mulai', p_mulai)
    app.router.add_get('/privacy', p_privacy)
    app.router.add_get('/mulai/static/{fn}', p_static)
    automation.init()
    automation_web.register(app, page, J, current_account)  # CSV exports, webhook settings, /automation, /mulai/m/*
    app.router.add_get('/favicon.ico', p_favicon)
    app.router.add_get('/apple-touch-icon.png', p_apple_icon)
    app.router.add_get('/apple-touch-icon-precomposed.png', p_apple_icon)
    app.router.add_get('/terms', p_terms)
    app.router.add_get('/refund', p_refund)
    for _p in ID_REDIRECTS:
        app.router.add_get(_p, p_id_redirect)
    app.router.add_get('/mulai/id/{rest:.*}', p_id_redirect)
    app.router.add_get('/mulai/cdn/{key:.+}', p_cdn)
    app.router.add_get('/mulai/demo/{slug}/', p_demo_site)
    app.router.add_get('/mulai/demo/{slug}/{fn}', p_demo_site)
    app.router.add_get('/mulai/staging', p_mulai_staging)
    app.router.add_get('/login', p_login)
    app.router.add_get('/akun', p_account)
    app.router.add_get('/order/{id}', p_order)
    app.router.add_get('/mulai/credits', p_credits)  # under /mulai/* so the existing Caddy shop matcher covers it
    app.router.add_get('/mulai/w/{token}', p_wallet_link)
    app.router.add_get('/api/shop/credits/me', api_credits_me)
    app.router.add_post('/api/shop/credits/checkout', api_credits_checkout)
    app.router.add_get('/api/shop/credits/purchase/{id}', api_credits_purchase)
    app.router.add_post('/api/shop/credits/forget', api_credits_forget)
    app.router.add_get('/dl/{token}', p_download)
    app.router.add_get('/dl/{token}/{rel:.+}', p_download_item)
    app.router.add_post('/api/shop/price', api_price)
    app.router.add_get('/api/shop/config', api_config)
    app.router.add_get('/api/shop/health', health)
    app.router.add_get('/api/shop/auth/status', api_auth_status)
    app.router.add_post('/api/shop/auth/request', api_auth_request)
    app.router.add_post('/api/shop/auth/verify', api_auth_verify)
    app.router.add_post('/api/shop/auth/logout', api_auth_logout)
    app.router.add_get('/api/shop/account', api_account)
    app.router.add_post('/api/shop/campaign', api_campaign_create)
    app.router.add_get('/api/shop/campaign/{id}', api_campaign_get)
    app.router.add_post('/api/shop/campaign/{id}/action', api_campaign_action)
    app.router.add_post('/api/shop/preview', api_preview_create)
    app.router.add_get('/api/shop/preview/{id}', api_preview_get)
    app.router.add_get('/api/shop/preview/{id}/img/{fn}', api_preview_img)
    app.router.add_post('/api/shop/order', api_order_create)
    app.router.add_get('/api/shop/order/{id}', api_order_get)
    app.router.add_post('/api/shop/order/{id}/correct-source', api_order_correct_source)
    app.router.add_get('/api/shop/order/{id}/qr.svg', api_order_qr)
    app.router.add_post('/api/shop/order/{id}/mock-pay', api_mock_pay)
    app.router.add_post('/api/shop/webhook/midtrans', api_webhook_midtrans)
    app.router.add_post('/api/shop/webhook/ashari', api_webhook_ashari)
    app.router.add_post('/api/shop/webhook/dodo', api_webhook_dodo)
    app.router.add_post('/api/shop/waitlist', api_waitlist)
    app.router.add_post('/api/shop/interest', api_interest)
    app.router.add_get('/api/shop/admin/interest', api_admin_interest)
    app.router.add_post('/api/shop/admin/subs/owner-trial', api_admin_owner_trial)  # admin-key only, 404 otherwise
    app.router.add_get('/api/shop/admin/autopost/queue', api_admin_autopost_queue)
    import subscriptions
    if subscriptions.enabled():  # hidden entirely (404) while SUBSCRIPTIONS_ENABLED=0
        app.router.add_get('/api/shop/admin/subs', api_admin_subs_list)
        app.router.add_post('/api/shop/admin/subs/start', api_admin_subs_start)
        app.router.add_post('/api/shop/admin/subs/renew-due', api_admin_subs_renew)
        app.router.add_get('/langganan', p_langganan)
        app.router.add_get('/api/shop/langganan/plans', api_subs_plans)
        app.router.add_post('/api/shop/langganan/start', api_subs_start)
        app.router.add_get('/api/shop/langganan/status/{ref}', api_subs_status)
        app.router.add_get('/api/shop/langganan/qr/{ref}.svg', api_subs_qr)
    return app

if __name__ == '__main__':
    web.run_app(make_app(), host=HOST, port=PORT, access_log=None)
