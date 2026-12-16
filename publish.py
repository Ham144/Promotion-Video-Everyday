"""Rachel Auto-Post publish step: post one approved autopost_queue item.

Backend (PUBLISH_BACKEND, default 'n8n', switched Nov 10 2026 to leave the Upload-Post free-plan cap):
  * n8n (default): video -> rachel.rachel_packages row -> owner's self-hosted n8n "Rachel – Publish Approved"
    (69OCCwTI3RvJQSe7) posts Instagram Reel, Facebook Page Reel, LinkedIn video, YouTube Short.
    X goes through Buffer (free plan, X channel), TikTok through Zernio. Upload-Post is NOT called.
    Carousels are not wired to n8n here (raise) so nothing silently falls back to Upload-Post.
  * upload_post (legacy, explicit opt-in only): one Upload-Post call per item (Reel or carousel).
Dry run: `publish.py <item_id> --check` evaluates every guard + the n8n gate and posts nothing.

Guards (all must hold, otherwise nothing is sent):
  * AUTOPOST_LIVE=1 in shop.env
  * the queue item status is 'approved' (owner-approved), never 'awaiting_approval'
  * the caption passes honest_caption() (has the Rachel link, no free/preview claims)
Each item gets a fixed Idempotency-Key so a retry can never double-post.
"""
import json
import os
import re
import time

import autopost
import core

LINK = 'https://rachel.pethalvoid.com/'
HASHTAGS = '#rachelpethalvoid #videopromo #umkm #jualanonline #kontenbisnis #promosibisnis'
BANNED = re.compile(r'\b(gratis|free|preview|contoh gratis|uji coba gratis)\b', re.I)
COLUMNS = {'published_at': 'REAL', 'post_url': 'TEXT', 'request_id': 'TEXT', 'error': 'TEXT', 'post_urls': 'TEXT', 'x_caption': 'TEXT'}
EDU_SUB = 'owner-daily-edu'  # Nov 20 2026: educational pethalvoid.com agency posts (tools/edu_post.py); no Rachel link
EDU_LINK = 'pethalvoid.com'
SUPPORTED = ('instagram', 'linkedin', 'x', 'facebook', 'youtube', 'tiktok')
ZERNIO_ONLY = ('tiktok',)  # posted with one extra Zernio call per video (Upload-Post profile has no TikTok)
N8N_PLATFORMS = ('instagram', 'facebook', 'linkedin', 'youtube')  # n8n Publish Approved video family
BUFFER_PLATFORMS = ('x',)  # Buffer free plan, X channel
PUBLIC_MEDIA_DIR = os.environ.get('RACHEL_PUBLIC_MEDIA_DIR') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'demo', 'autopost')
PUBLIC_MEDIA_URL = 'https://rachel.pethalvoid.com/mulai/demo/autopost/'
FACEBOOK_PAGE_ID = '1229109773621459'  # Pethalvoid page only, never other pages
X_LIMIT = 280
HASHTAGS_EN = '#smallbusiness #videomarketing #shopsmall #promovideo #marketingtips'
LINK_EN = 'https://rachel.pethalvoid.com/mulai'  # English/global landing (owner rule Nov 5 2026: English only)
LAUNCH_END_UTC = 1806512399  # 2027-03-31 23:59:59 WIB; launch-price line drops after this



class PublishError(Exception):
    pass


def ensure_schema(conn):
    autopost.ensure_schema(conn)
    have = {r[1] for r in conn.execute('PRAGMA table_info(autopost_queue)')}
    for col, typ in COLUMNS.items():
        if col not in have:
            conn.execute('ALTER TABLE autopost_queue ADD COLUMN %s %s' % (col, typ))


def daily_caption(brand=None, title=''):  # brand kept for callers; daily content is always about Rachel
    t = title.strip()
    hook = (t + ('' if t[-1:] in '.!?' else '.') + '\n\n') if t else ''
    return (hook + 'Video ini dibuat otomatis oleh Rachel sendiri, dari satu link.\n\n'
            'Mau video promo buat bisnismu tanpa syuting dan edit? Kirim link bisnismu, harga jelas sebelum bayar, '
            'bayar sekali pakai kartu, tanpa langganan.\n\nPesan di %s\n\n%s') % (LINK, HASHTAGS)


def daily_caption_en(title=''):
    """English/global caption (USD). Always about Rachel itself."""
    t = title.strip()
    hook = (t + ('' if t[-1:] in '.!?' else '.') + '\n\n') if t else ''
    launch = time.time() <= LAUNCH_END_UTC
    price = ('Launch pricing until Mar 31: $4.99 per video (regular $12.99). Carousel $2.99, poster $0.99. Pay once by card in USD, no subscription.'
             if launch else '$12.99 per video. Pay once by card in USD, no subscription.')
    return (hook + 'This promo video was made by Rachel itself, from one link.\n\n'
            'Run a small business and need scroll-stopping video ads without filming or editing? Paste your website or '
            'Instagram link, and Rachel turns it into a motion-graphics promo video with voice-over and music.\n\n'
            + price + '\n\nTry it: %s\n\n%s') % (LINK_EN, HASHTAGS_EN)


def x_text(caption, title=''):
    """Short X version (<=280). Upload-Post strips https links on X, so use the bare host."""
    t = (title or caption.split('\n')[0]).strip()
    tail = ' Promo videos for small businesses, made from one link. No subscription. rachel.pethalvoid.com/mulai'
    room = X_LIMIT - len(tail)
    if len(t) > room:
        t = t[:room - 1].rsplit(' ', 1)[0] + '…'
    return (t + tail).strip()[:X_LIMIT]


def platform_extra(platforms, caption, title='', video=True):
    ex = {}
    if 'x' in platforms:
        ex['x_title'] = x_text(caption, title)
    if 'facebook' in platforms:
        ex['facebook_page_id'] = FACEBOOK_PAGE_ID
    if 'youtube' in platforms and video:
        ex['youtube_title'] = ((title or caption.split('\n')[0]).strip().rstrip('.') + ' #Shorts')[:100]
        ex['description'] = caption
    elif 'linkedin' in platforms or 'facebook' in platforms:
        ex['description'] = caption
    return ex


def with_link(caption):
    """Make sure the full https link is in the caption (older captions used the short form)."""
    cap = (caption or '').strip()
    if LINK.rstrip('/') in cap:
        return cap
    return cap + '\n\nPesan di ' + LINK


def is_edu(row):
    try:
        return row['subscription_id'] == EDU_SUB
    except (KeyError, IndexError, TypeError):
        return False


def caption_for(row):
    return (row['caption'] or '').strip() if is_edu(row) else with_link(row['caption'])


def honest_caption_edu(caption):
    if 'rachel.pethalvoid' in (caption or '').lower():
        return False, 'edu caption must never mention the Rachel link'
    m = BANNED.search(caption)
    if m:
        return False, 'caption makes a free/preview claim (%r)' % m.group(0)
    if len(caption) > 2200:
        return False, 'caption longer than 2200 chars'
    return True, ''


def honest_for(row, caption):
    return honest_caption_edu(caption) if is_edu(row) else honest_caption(caption)


def honest_caption(caption):
    if LINK.rstrip('/') not in caption:
        return False, 'caption has no %s link' % LINK
    m = BANNED.search(caption)
    if m:
        return False, 'caption makes a free/preview claim (%r)' % m.group(0)
    if len(caption) > 2200:
        return False, 'caption longer than 2200 chars'
    return True, ''


def carousel_slides(folder):
    """Image carousel = a folder of slideNN.jpg/png files (sorted), each non-trivial in size."""
    return [os.path.join(folder, f) for f in sorted(os.listdir(folder))
            if f.lower().endswith(('.jpg', '.jpeg', '.png')) and not f.startswith('_')
            and os.path.getsize(os.path.join(folder, f)) > 5000]


def _result_url(res):
    ig = ((res or {}).get('results') or {}).get('instagram') or {}
    return ig.get('url') or ig.get('post_url') or ''


def _result_urls(res):
    out = {}
    for k, v in (((res or {}).get('results') or {}).items()):
        if isinstance(v, dict):
            out[k] = v.get('url') or v.get('post_url') or ('error: %s' % (v.get('error') or '')[:150] if not v.get('success', True) else '')
    return out


def backend():
    return (os.environ.get('PUBLISH_BACKEND') or 'n8n').strip().lower()


def _item_path(row):
    return row['file_rel'] if os.path.isabs(row['file_rel'] or '') else os.path.join(
        core.FILES_DIR, 'orders', row['source_order_id'] or '', 'pack', row['file_rel'] or '')


def _order_dir(row, path):
    """Folder that holds the render's motion_result.json (v0/...): order folder, or the sample folder for absolute paths."""
    if not os.path.isabs(row['file_rel'] or ''):
        return os.path.join(core.FILES_DIR, 'orders', row['source_order_id'] or '')
    d = os.path.dirname(path)
    while d and d != '/' and not any(os.path.isfile(os.path.join(d, s, 'motion_result.json')) for s in (os.listdir(d) if os.path.isdir(d) else [])):
        d = os.path.dirname(d)
    return d


class N8nBridge:
    """Real bridge (Postgres + n8n webhook + Buffer/Zernio). Tests pass a fake with the same methods."""
    def __init__(self):
        import n8n_publish
        self.m = n8n_publish
        self.c = n8n_publish.pg()

    def cfg(self):
        return self.m.load_cfg(self.c)

    def flags(self, order_dir):
        return self.m.media_flags(order_dir)

    def public_video(self, item_id, path, copy=True):
        return self.m.public_video(item_id, path, PUBLIC_MEDIA_DIR, PUBLIC_MEDIA_URL, copy=copy)

    def head_ok(self, url, size):
        return self.m.head_ok(url, size)

    def find(self, item_id):
        return self.m.find_package(self.c, item_id)

    def ensure(self, item_id, pkg):
        return self.m.ensure_package(self.c, item_id, pkg)

    def mark(self, pid, patch):
        self.m.mark(self.c, pid, patch)

    def dispatch(self, pid, key):
        self.m.dispatch(self.c, pid, key)

    def wait(self, pid, platforms):
        return self.m.wait(self.c, pid, platforms)

    def x_ready(self):
        import social_post
        return 'twitter' in social_post.Buffer().channels()

    def tiktok_ready(self):
        import social_post
        return 'tiktok' in social_post.Zernio().accounts()

    def post_x(self, item_id, video_url, text):
        import social_post
        r = social_post.Buffer().post('video', [video_url], text, services=('twitter',))
        core.log('autopost-%s' % item_id, 'buffer x %s' % (r[0].get('id') if r else ''))
        return 'buffer:%s' % (r[0].get('id') if r else '')

    def post_tiktok(self, item_id, path, caption):
        return zernio_video(item_id, path, caption, 'tiktok')


def _n8n_plan(conn, row, item_id, bridge, copy=True):
    """Shared by publish and --check: everything n8n needs, plus local + gate blockers. Sends nothing."""
    caption = caption_for(row)
    path = _item_path(row)
    platforms = json.loads(row['platforms'] or '["instagram"]')
    title = (caption.split('\n')[0] if '\n' in caption else '')
    b = []
    ok, why = honest_for(row, caption)
    if not ok:
        b.append(why)
    if os.path.isdir(path):
        b.append('carousel items are not wired to n8n (daily path is video); nothing sent')
    elif not os.path.isfile(path) or os.path.getsize(path) < 10000:
        b.append('video file missing or empty: %s' % os.path.basename(path))
    bad = [x for x in platforms if x not in SUPPORTED]
    if bad or not platforms:
        b.append('unsupported platforms %s' % bad)
    n8n_plat = [p for p in platforms if p in N8N_PLATFORMS]
    plan = {'caption': caption, 'path': path, 'platforms': platforms, 'n8n_platforms': n8n_plat, 'title': title, 'blockers': b}
    if b:
        return plan
    url, _ = bridge.public_video(item_id, path, copy=copy)
    hok, hwhy = bridge.head_ok(url, os.path.getsize(path))
    plan.update(video_url=url, public_check=hwhy)
    if not hok:
        b.append('public video URL not fetchable as expected: %s (%s)' % (url, hwhy))
    flags = bridge.flags(_order_dir(row, path))
    ex = platform_extra(['x', 'youtube'], caption, title, video=True)
    cover = ig_cover_url(item_id, title or caption, n8n_plat, plan)
    pkg = n8n_publish_build(item_id, caption, title, url, n8n_plat, flags, ex.get('youtube_title'), cover)
    cfg = bridge.cfg()
    if is_edu(row):
        xc = (row['x_caption'] or '').strip()
        if not xc or len(xc) > X_LIMIT:
            b.append('edu item needs x_caption <= %d chars' % X_LIMIT)
        ex['x_title'] = xc
    plan.update(package=pkg, x_text=ex.get('x_title'), cfg_key=str((cfg.get('security') or {}).get('webhook_api_key') or ''))
    if n8n_plat:
        import n8n_publish
        b.extend(n8n_publish.blockers(cfg, pkg))
    return plan


def ig_cover_url(item_id, title, platforms, plan):
    """Branded IG Reel cover (tools/ig_cover.py) -> public JPEG URL, only when RACHEL_IG_COVER=1 (default off).
    Any failure just means no cover (IG falls back to the first frame); it never blocks publishing."""
    if core.secret('RACHEL_IG_COVER', '0') != '1' or 'instagram' not in platforms:
        return None
    try:
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
        import ig_cover
        url, path = ig_cover.cover_for_item(item_id, title=title)
        plan['cover_url'] = url
        return url
    except Exception as e:
        plan['cover_error'] = str(e)[:200]
        return None


def n8n_publish_build(item_id, caption, title, url, platforms, flags, yt_title, cover_url=None):
    import n8n_publish
    return n8n_publish.build_package(item_id, caption, title, url, platforms, flags, yt_title=yt_title, cover_url=cover_url)


def check(conn, item_id, bridge=None):
    """Dry run: guards + public URL + n8n gate + X/TikTok readiness. Posts nothing, inserts no package, changes no status."""
    ensure_schema(conn)
    row = conn.execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone()
    if not row:
        raise PublishError('queue item %s not found' % item_id)
    bridge = bridge or N8nBridge()
    plan = _n8n_plan(conn, row, item_id, bridge)
    notes = []
    if not autopost.live():
        notes.append('AUTOPOST_LIVE is not 1 in this shell (the real run must set it)')
    if row['status'] not in ('approved', 'publish_failed'):
        notes.append('item status is %s; --publish/--approve marks it approved' % row['status'])
    existing = bridge.find(item_id)
    if existing:
        notes.append('package %s already exists for this item (state %s)' % (existing['id'], (existing['package'].get('approval') or {}).get('publish_state')))
    extra = {}
    for p, fn in (('x', getattr(bridge, 'x_ready', None)), ('tiktok', getattr(bridge, 'tiktok_ready', None))):
        if p in plan['platforms'] and fn:
            try:
                extra[p] = 'ready' if fn() else 'no connected account'
            except Exception as e:
                extra[p] = 'error: %s' % str(e)[:120]
    pkg = plan.get('package') or {}
    return {'item_id': item_id, 'backend': backend(), 'gate_pass': not plan['blockers'], 'blockers': plan['blockers'], 'notes': notes,
            'video_url': plan.get('video_url'), 'public_check': plan.get('public_check'), 'n8n_formats': pkg.get('enabled_formats'),
            'media_flags': {k: (pkg.get('media_outputs') or {}).get(k) for k in ('voiceover', 'music')}, 'other_platforms': extra,
            'caption_preview': plan['caption'][:160], 'x_text': plan.get('x_text'), 'youtube_title': (pkg.get('captions') or {}).get('youtube_title')}


def _publish_n8n(conn, row, item_id, t, bridge):
    plan = _n8n_plan(conn, row, item_id, bridge)
    if plan['blockers']:
        raise PublishError('n8n gate would block, nothing sent: ' + '; '.join(plan['blockers']))
    caption, path, platforms = plan['caption'], plan['path'], plan['platforms']
    conn.execute("UPDATE autopost_queue SET status='publishing', caption=?, updated_at=? WHERE id=?", (caption, t, item_id))
    prev = json.loads(row['post_urls'] or '{}') if 'post_urls' in row.keys() else {}
    urls = {k: v for k, v in prev.items() if v and not str(v).startswith('error:')}
    n8n_plat = plan['n8n_platforms']
    pid = None
    if n8n_plat and not all(p in urls for p in n8n_plat):
        pkg, created = bridge.ensure(item_id, plan['package'])
        pid = pkg['id']
        state = (pkg['package'].get('approval') or {}).get('publish_state')
        sent_before = (pkg['package'].get('approval') or {}).get('dispatched_at')
        if not sent_before or state == 'blocked':  # blocked = n8n posted nothing, safe to send again
            if state == 'blocked':
                bridge.mark(pid, {'publish_state': 'queued', 'blockers': []})
            bridge.dispatch(pid, plan['cfg_key'])
        else:
            core.log('autopost-%s' % item_id, 'package %s already dispatched (%s): not re-sending, only reading results' % (pid, state))
        state, got, why = bridge.wait(pid, n8n_plat)
        urls.update(got)
        if state == 'blocked':
            raise PublishError('n8n gate blocked package %s: %s' % (pid, '; '.join(why)))
        if not got:
            raise PublishError('n8n package %s: no platform confirmed (%s). Check n8n executions before any retry; '
                               'a retry never re-sends a dispatched package.' % (pid, state))
        for p in n8n_plat:
            if p not in urls:
                urls[p] = 'error:not confirmed by n8n (%s)' % state
    if 'x' in platforms and 'x' not in urls:
        try:
            urls['x'] = bridge.post_x(item_id, plan['video_url'], plan['x_text'])
        except Exception as e:
            urls['x'] = 'error:%s' % str(e)[:200]
    if 'tiktok' in platforms and 'tiktok' not in urls:
        urls['tiktok'] = bridge.post_tiktok(item_id, path, caption)
    failed = {k: v for k, v in urls.items() if str(v).startswith('error:')}
    conn.execute("""UPDATE autopost_queue SET status='published', published_at=?, post_url=?, request_id=?, error=?, post_urls=?, updated_at=?
                    WHERE id=?""", (t, urls.get('instagram') if not str(urls.get('instagram', '')).startswith('error:') else '',
                                    'n8n-package:%s' % pid if pid else row['request_id'], json.dumps(failed) if failed else None,
                                    json.dumps(urls), t, item_id))
    core.log('autopost-%s' % item_id, 'published via n8n package %s: %s' % (pid, json.dumps(urls)))
    return dict(conn.execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone())


def publish(conn, item_id, client=None, now=None, bridge=None):
    """Publish one approved item. Returns the updated row dict. Raises PublishError on any failure."""
    ensure_schema(conn)
    row = conn.execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone()
    if not row:
        raise PublishError('queue item %s not found' % item_id)
    if row['status'] == 'published':
        return dict(row)
    if not autopost.live():
        raise PublishError('AUTOPOST_LIVE is not 1: publishing disabled')
    if row['status'] not in ('approved', 'publish_failed'):
        raise PublishError('item %s is %s, needs owner approval first' % (item_id, row['status']))
    if backend() == 'n8n':
        t = time.time() if now is None else now
        try:
            return _publish_n8n(conn, row, item_id, t, bridge or N8nBridge())
        except Exception as e:
            conn.execute("UPDATE autopost_queue SET status='publish_failed', error=?, updated_at=? WHERE id=?", (str(e)[:500], t, item_id))
            core.log('autopost-%s' % item_id, 'n8n publish failed: %s' % str(e)[:300], 'error')
            raise PublishError(str(e)) from None
    if backend() != 'upload_post':
        raise PublishError('unknown PUBLISH_BACKEND %r' % backend())
    caption = caption_for(row)
    ok, why = honest_for(row, caption)
    if not ok:
        raise PublishError(why)
    path = row['file_rel'] if os.path.isabs(row['file_rel'] or '') else os.path.join(
        core.FILES_DIR, 'orders', row['source_order_id'] or '', 'pack', row['file_rel'] or '')
    slides = carousel_slides(path) if os.path.isdir(path) else None
    if slides is None and (not os.path.isfile(path) or os.path.getsize(path) < 10000):
        raise PublishError('video file missing or empty: %s' % os.path.basename(path))
    if slides is not None and not 2 <= len(slides) <= 10:
        raise PublishError('carousel needs 2-10 slides, found %d in %s' % (len(slides), os.path.basename(path)))
    platforms = json.loads(row['platforms'] or '["instagram"]')
    bad = [x for x in platforms if x not in SUPPORTED]
    if bad or not platforms:
        raise PublishError('unsupported platforms %s' % bad)
    if slides is not None:
        platforms = [x for x in platforms if x not in ('youtube',) + ZERNIO_ONLY]  # YouTube/TikTok = video only
        if len(slides) > 4:
            platforms = [x for x in platforms if x != 'x']  # X takes at most 4 images
    zplat = [x for x in platforms if x in ZERNIO_ONLY]
    platforms = [x for x in platforms if x not in ZERNIO_ONLY]
    title = (caption.split('\n')[0] if '\n' in caption else '')
    extra = platform_extra(platforms, caption, title, video=slides is None) if platforms != ['instagram'] else None
    real_client = client is None
    if client is None:
        import upload_post
        client = upload_post.UploadPost()
    t = time.time() if now is None else now
    conn.execute("UPDATE autopost_queue SET status='publishing', caption=?, updated_at=? WHERE id=?", (caption, t, item_id))
    try:
        if slides is not None:
            args = dict(platforms=platforms, extra=extra) if extra else {}
            res = client.upload_carousel(row['upload_profile'] or 'default', slides, caption, key='rachel-autopost-%s' % item_id, **args)
        else:
            args = dict(platforms=platforms, extra=extra) if extra else {}
            res = client.upload_reel(row['upload_profile'] or 'default', path, caption, key='rachel-autopost-%s' % item_id, **args)
        results = (res or {}).get('results') or {}
        ok_any = any(isinstance(v, dict) and v.get('success', True) for v in results.values()) if results else True
        if not res.get('success') or not ok_any:
            first = next((v for v in results.values() if isinstance(v, dict) and v.get('error')), {})
            raise PublishError('upload-post rejected: %s' % (first.get('error') or res.get('message') or 'unknown')[:300])
    except Exception as e:
        conn.execute("UPDATE autopost_queue SET status='publish_failed', error=?, updated_at=? WHERE id=?", (str(e)[:500], t, item_id))
        core.log('autopost-%s' % item_id, 'publish failed: %s' % str(e)[:300], 'error')
        raise PublishError(str(e)) from None
    urls = _result_urls(res)
    for zp in zplat:
        zpost = getattr(client, 'zernio_post', None)
        urls[zp] = zernio_video(item_id, path, caption, zp, poster=zpost) if (real_client or zpost) else 'error:skipped (no zernio client)'
    failed = {k: v for k, v in urls.items() if v.startswith('error:')}
    conn.execute("""UPDATE autopost_queue SET status='published', published_at=?, post_url=?, request_id=?, error=?, post_urls=?, updated_at=?
                    WHERE id=?""", (t, _result_url(res), res.get('request_id'), json.dumps(failed) if failed else None,
                                    json.dumps(urls), t, item_id))
    core.log('autopost-%s' % item_id, 'published to %s %s' % (','.join(platforms), json.dumps(urls) if urls else (res.get('request_id') or '')))
    return dict(conn.execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone())


def zernio_video(item_id, path, caption, platform, poster=None):
    """One extra call per video: copy it to a public URL, then post via Zernio. Never raises (returns url or 'error:...')."""
    try:
        import shutil
        import social_post
        os.makedirs(PUBLIC_MEDIA_DIR, exist_ok=True)
        fn = 'item%s.mp4' % item_id
        shutil.copyfile(path, os.path.join(PUBLIC_MEDIA_DIR, fn))
        r = (poster or social_post.Zernio().post)('video', [PUBLIC_MEDIA_URL + fn], caption, platforms=(platform,))
        core.log('autopost-%s' % item_id, 'zernio %s %s %s' % (platform, r.get('id'), r.get('status')))
        return 'zernio:%s:%s' % (r.get('id'), r.get('status'))
    except Exception as e:
        core.log('autopost-%s' % item_id, 'zernio %s failed: %s' % (platform, str(e)[:300]), 'error')
        return 'error:%s' % str(e)[:200]

def approve(conn, item_id, now=None):
    ensure_schema(conn)
    conn.execute("UPDATE autopost_queue SET status='approved', updated_at=? WHERE id=? AND status='awaiting_approval'",
                 (time.time() if now is None else now, item_id))
    return dict(conn.execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone())


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Publish one approved Auto-Post item (needs AUTOPOST_LIVE=1).')
    ap.add_argument('item_id', type=int)
    ap.add_argument('--approve', action='store_true', help='mark awaiting_approval -> approved first (owner said yes)')
    ap.add_argument('--check', action='store_true', help='dry run: guards + n8n gate + public URL; posts nothing')
    a = ap.parse_args()
    c = core.db()
    if a.check:
        print(json.dumps(check(c, a.item_id), ensure_ascii=False, indent=1))
        raise SystemExit(0)
    if a.approve:
        approve(c, a.item_id)
    r = publish(c, a.item_id)
    print('published', r['id'], r.get('post_url') or r.get('request_id') or '')
