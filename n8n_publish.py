"""Bridge: Rachel shop autopost item -> rachel.rachel_packages row -> n8n "Rachel – Publish Approved" (69OCCwTI3RvJQSe7).

n8n posts Instagram Reel, Facebook Page Reel, LinkedIn video and YouTube Short with the owner's own n8n credentials
(no Upload-Post, no monthly cap). The webhook re-checks every gate; `blockers()` below is a Python copy of that gate so
`publish.py --check` can prove a package would pass WITHOUT posting anything.

Double-post safety: one package per autopost item (approval.source_ref), and the webhook is POSTed at most once per
package unless n8n itself reported it 'blocked' (blocked = n8n posted nothing). Secrets come from shop.env / rachel_config
and are never logged.
"""
import datetime
import json
import os
import shutil
import time
import urllib.request

WEBHOOK_URL = os.environ.get('RACHEL_PUBLISH_WEBHOOK', 'https://n8n.pethalvoid.com/webhook/rachel-publish-approved')
SITE = 'https://rachel.pethalvoid.com'
FORMATS = {'instagram': 'ig_reels', 'facebook': 'fb_reels', 'linkedin': 'li_video', 'youtube': 'yt_shorts'}
PLATFORM_FORMAT = {'ig_reels': ('instagram', 'reels'), 'fb_reels': ('facebook', 'reels'),
                   'li_video': ('linkedin', 'video'), 'yt_shorts': ('youtube', 'shorts')}
# where n8n records each platform's result inside package.approval
RESULT_KEYS = {'instagram': ('instagram', 'media_id', 'permalink'), 'facebook': ('facebook_reel', 'video_id', 'post_id'),
               'linkedin': ('linkedin', 'post_id', None), 'youtube': ('youtube', 'video_id', 'url')}


class BridgeError(Exception):
    pass


def pg():
    import psycopg2
    import psycopg2.extras
    need = ('RACHEL_PG_HOST', 'RACHEL_PG_PORT', 'RACHEL_PG_DB', 'RACHEL_PG_USER', 'RACHEL_PG_PASSWORD')
    if not all(os.environ.get(k) for k in need):
        raise BridgeError('RACHEL_PG_* missing in shop.env')
    c = psycopg2.connect(host=os.environ['RACHEL_PG_HOST'], port=int(os.environ['RACHEL_PG_PORT']), dbname=os.environ['RACHEL_PG_DB'],
                         user=os.environ['RACHEL_PG_USER'], password=os.environ['RACHEL_PG_PASSWORD'], connect_timeout=10)
    c.autocommit = True
    return c


def _q(c, sql, args=()):
    with c.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else []


def load_cfg(c):
    rows = _q(c, "SELECT value FROM rachel.rachel_config WHERE key='active'")
    if not rows:
        raise BridgeError("rachel_config key='active' not found")
    v = rows[0][0]
    return json.loads(v) if isinstance(v, str) else v


def media_flags(order_dir):
    """voiceover/music flags for the n8n gate, read from the render's own motion_result.json (never guessed)."""
    for sub in sorted(os.listdir(order_dir)) if os.path.isdir(order_dir) else []:
        p = os.path.join(order_dir, sub, 'motion_result.json')
        if os.path.isfile(p):
            m = json.load(open(p, encoding='utf-8'))
            v = m.get('voice') or {}
            return {'voiceover': bool(v.get('used')) and v.get('used') != 'none', 'music': m.get('music') is True,
                    'seconds': m.get('seconds')}
    return {'voiceover': False, 'music': False, 'seconds': None}


def public_video(item_id, path, public_dir, public_url, copy=True):
    """Copy the mp4 to the public autopost folder (Caddy -> rachel-shop) and return its https URL."""
    fn = 'item%s.mp4' % item_id
    dst = os.path.join(public_dir, fn)
    if copy and (not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(path)):
        os.makedirs(public_dir, exist_ok=True)
        shutil.copyfile(path, dst)
    return public_url + fn, dst


def head_ok(url, size, opener=None):
    """n8n (IG/FB fetch, LinkedIn HEAD content-length, YT download) needs a public https mp4 with the right size."""
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'rachel-publish-check'})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            n = int(r.headers.get('Content-Length') or 0)
            ct = r.headers.get('Content-Type') or ''
            ok = r.status == 200 and n == size and ct.startswith('video/mp4')
            return ok, 'HTTP %s %s %s bytes' % (r.status, ct, n)
    except Exception as e:
        return False, 'HEAD failed: %s' % str(e)[:150]


def build_package(item_id, caption, title, video_url, platforms, flags, x_title=None, yt_title=None, cover_url=None):
    fmts = [FORMATS[p] for p in platforms if p in FORMATS]
    topic = (title or caption.split('\n')[0]).strip().rstrip('.')[:120] or 'Rachel promo video'
    return {
        'content_format': 'video', 'enabled_formats': fmts, 'topic': topic, 'language': 'en', 'source': 'rachel-shop-daily',
        'captions': {'instagram': caption[:2200], 'facebook': caption[:2000], 'linkedin': caption[:3000],
                     'youtube_title': (yt_title or (topic + ' #Shorts'))[:100], 'youtube_description': caption[:4800]},
        'media_outputs': {'video_url': video_url, 'voiceover': flags['voiceover'], 'music': flags['music'],
                          'video': {'width': 1080, 'height': 1920, 'duration': flags.get('seconds')}, 'video_source': 'rachel-shop',
                          **({'video_cover_url': cover_url} if cover_url else {})},
        'approval': {'source_ref': 'rachel-shop-autopost:%s' % item_id, 'approved_by': 'owner daily rule (rachel-shop autopost_queue approved)',
                     'approved_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'publish_state': 'queued', 'blockers': []},
    }


def blockers(cfg, pkg, status='approved', today=None):
    """Python copy of the n8n 'Gate (re-check all blockers)' node. Empty list = n8n would publish."""
    b = []
    key = str((cfg.get('security') or {}).get('webhook_api_key') or '')
    if len(key) < 16:
        b.append('rachel_config.security.webhook_api_key missing/short (n8n would answer unauthorized)')
    if status != 'approved':
        b.append('package status is %s, not approved' % status)
    if (pkg.get('approval') or {}).get('publish_state') == 'published':
        b.append('package already published')
    if not (cfg.get('publishing') or {}).get('auto_post_enabled'):
        b.append('rachel_config.publishing.auto_post_enabled=false')
    sel = list(dict.fromkeys(x for x in pkg.get('enabled_formats') or [] if isinstance(x, str)))
    if not sel:
        b.append('no formats selected')
    if pkg.get('content_format') != 'video' or any(f not in PLATFORM_FORMAT for f in sel):
        b.append('formats do not match the video family')
    plat = cfg.get('platforms') or {}
    for f in sel:
        name, fmt = PLATFORM_FORMAT.get(f, (None, None))
        if name and not (plat.get(name) or {}).get('enabled'):
            b.append('%s: platform disabled in rachel_config' % name)
        if name and fmt not in ((plat.get(name) or {}).get('formats') or []):
            b.append('%s: format %s not enabled in rachel_config.platforms.%s.formats' % (name, fmt, name))
    if any(f.startswith('ig_') for f in sel):
        ig = cfg.get('instagram') or {}
        if not str(ig.get('ig_user_id') or '').strip():
            b.append('Instagram: ig_user_id empty')
        e = str(ig.get('token_expires_at') or '')
        if not e or e[:10] < (today or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')):
            b.append('Instagram: token expired (%s)' % (e or 'missing'))
    if any(f.startswith('fb_') for f in sel) and not str((cfg.get('facebook') or {}).get('page_id') or '').strip():
        b.append('Facebook: page_id empty')
    mo = pkg.get('media_outputs') or {}
    if not mo.get('video_url'):
        b.append('video_url missing')
    if str((cfg.get('tts') or {}).get('provider') or 'edge') != 'none' and mo.get('voiceover') is not True:
        b.append('voiceover flag not true')
    if ((cfg.get('content') or {}).get('short_video') or {}).get('music') is not False and mo.get('music') is not True:
        b.append('music flag not true')
    if 'li_video' in sel:
        urn = str((cfg.get('linkedin') or {}).get('author_urn') or 'urn:li:person:JsnmaluuAE')
        if not urn.startswith(('urn:li:person:', 'urn:li:organization:')):
            b.append('LinkedIn author_urn invalid')
    return b


def find_package(c, item_id):
    rows = _q(c, "SELECT id, status, package FROM rachel.rachel_packages WHERE package->'approval'->>'source_ref'=%s ORDER BY id LIMIT 1",
              ('rachel-shop-autopost:%s' % item_id,))
    if not rows:
        return None
    pid, status, pkg = rows[0]
    return {'id': pid, 'status': status, 'package': json.loads(pkg) if isinstance(pkg, str) else pkg}


def ensure_package(c, item_id, pkg):
    cur = find_package(c, item_id)
    if cur:
        return cur, False
    rows = _q(c, "INSERT INTO rachel.rachel_packages(thesis, package, status) VALUES(%s, %s::jsonb, 'approved') RETURNING id",
              (pkg['topic'], json.dumps(pkg, ensure_ascii=False)))
    return {'id': rows[0][0], 'status': 'approved', 'package': pkg}, True


def mark(c, pid, patch):
    _q(c, "UPDATE rachel.rachel_packages SET package=jsonb_set(package,'{approval}',coalesce(package->'approval','{}'::jsonb)||%s::jsonb) WHERE id=%s",
       (json.dumps(patch), pid))


def dispatch(c, pid, key, opener=None):
    """POST package_id once. n8n answers immediately (responseMode onReceived); results land in package.approval."""
    data = json.dumps({'package_id': pid}).encode()
    req = urllib.request.Request(WEBHOOK_URL, data=data, method='POST',
                                 headers={'Content-Type': 'application/json', 'x-rachel-key': key, 'User-Agent': 'rachel-shop-publish'})
    mark(c, pid, {'dispatched_at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=30) as r:
            ok = r.status < 300
    except Exception as e:
        mark(c, pid, {'publish_state': 'dispatch_unknown'})
        raise BridgeError('n8n webhook not confirmed: %s' % str(e)[:200]) from None
    if not ok:
        mark(c, pid, {'publish_state': 'dispatch_unknown'})
        raise BridgeError('n8n webhook answered HTTP %s' % r.status)


def results(pkg, platforms):
    """{platform: url-or-id} confirmed by n8n so far."""
    a = (pkg or {}).get('approval') or {}
    out = {}
    for p in platforms:
        k, idk, urlk = RESULT_KEYS[p]
        v = a.get(k) or {}
        if v.get(idk):
            u = v.get(urlk) if urlk else None
            if p == 'facebook':
                u = 'https://www.facebook.com/reel/%s' % v['video_id']
            if p == 'linkedin':
                u = 'https://www.linkedin.com/feed/update/%s/' % v['post_id']
            out[p] = u or str(v[idk])
    return out


def wait(c, pid, platforms, timeout_s=1500, poll_s=20, sleep=time.sleep):
    """Poll the package until every platform is recorded, n8n blocks it, or timeout. Returns (state, results, blockers)."""
    end = time.time() + timeout_s
    while True:
        rows = _q(c, 'SELECT status, package FROM rachel.rachel_packages WHERE id=%s', (pid,))
        status, pkg = rows[0]
        pkg = json.loads(pkg) if isinstance(pkg, str) else pkg
        a = pkg.get('approval') or {}
        got = results(pkg, platforms)
        if a.get('publish_state') == 'blocked':
            return 'blocked', got, a.get('blockers') or []
        if status == 'published' or len(got) == len(platforms):
            return 'published', got, []
        if time.time() >= end:
            return 'timeout', got, []
        sleep(poll_s)
