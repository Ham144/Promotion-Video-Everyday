"""Rachel daily Instagram cycle (canary + content).

One run = one real Rachel order through the normal worker pipeline, then one Reel on the owner's IG:
  1. create an internal order (kind=internal_demo, amount 0, pay_provider=internal, pay_ref daily-autopost:<date>)
     for the Rachel business (always Rachel, no rotation). Zero revenue, no payment call, no CAPI event, no customer email,
     not counted in the owner-bypass daily cap -> excluded from paid metrics.
  2. wait for rachel-shop-worker to finish it (same models/pipeline as a paid order).
  3. queue the finished video in autopost_queue with an honest caption + https://rachel.pethalvoid.com/
  4. only with --publish AND AUTOPOST_LIVE=1: publish it (publish.py; since Nov 10 2026 via the owner's n8n for
     IG/FB/LinkedIn/YouTube, Buffer for X, Zernio for TikTok; Upload-Post is no longer called).
Any failure (order failed, timeout, missing file, upload rejected) sends a Telegram owner alert and exits 1.
Idempotent per WIB day: re-running reuses that day's order/queue item.
"""
import argparse
import datetime
import json
import os
import sys
import time

import alerts
import core
import publish

SUB_ID = 'owner-daily-ig'
RACHEL_BUSINESS = 'aDMgKaxBUQvr3Q'  # owner rule: daily IG content is ALWAYS about Rachel itself
DEFAULT_BUSINESSES = [RACHEL_BUSINESS]
SNAPSHOT = {"poster": 0, "carousel": 0, "shorts": ["bofu"], "lines": [{"kind": "short", "qty": 1, "unit": 29000, "subtotal": 29000}],
            "total_idr": 29000, "carousel_slides": 5, "name": "0 poster · 0 carousel · 1 video", "output_language": "id", "price_idr": 29000}
# English / global (USD) variant: same order shape, English output, about the global Rachel offer (owner rule Nov 3 2026).
RACHEL_BUSINESS_EN = 'rachelGlobalEN01'
EN_SITE = 'https://rachel.pethalvoid.com/mulai'
DEFAULT_LANG = 'en'  # owner rule Nov 5 2026: English/global only, never Indonesian posts again  # English landing (default /mulai since Nov 4 2026): website-scene screenshots
SNAPSHOT_EN = dict(SNAPSHOT, output_language='en', price_usd=4.99)
PLATFORMS = {'id': ['instagram'], 'en': ['instagram', 'linkedin', 'x', 'facebook', 'youtube', 'tiktok']}
EN_PROFILE = {
    "business_name": "Rachel", "industry": "AI promo video studio for small businesses",
    "products_services": "Short vertical promo videos (9:16, script + voice-over + music, real motion graphics) $4.99 per video; "
                         "Poster $0.99; 5-slide carousel $2.99. Pay per order, no subscription. Price shown before you pay.",
    "cta_contact": "Order at rachel.pethalvoid.com/mulai",
    "target_audience": "Small business owners in the US, UK, Canada and Australia who need promo videos for Instagram, TikTok and Reels but have no time to film or edit",
    "brand_colors": "#ff2e88, #c9186a, #e53682, #ae3066",
    "usp": "Paste your website or Instagram link, see the price, pay once, and Rachel makes a motion-graphics promo video for you. No filming, no editing, no subscription.",
    "brand_voice": "friendly, clear, confident", "visual_style": "modern, bright, pink magenta accents, phone screens and content examples",
    "avoid": "exaggerated claims; health claims; free or trial claims", "content_language": "en"}


def wib_day(ts=None):
    return datetime.datetime.fromtimestamp(time.time() if ts is None else ts, datetime.timezone(datetime.timedelta(hours=7))).strftime('%Y-%m-%d')


def settings():
    s = core.cfg().get('daily_autopost') or {}
    return {'businesses': DEFAULT_BUSINESSES, 'profile': s.get('upload_profile') or 'default',
            'timeout_min': int(s.get('timeout_minutes') or 90)}


def pick_business(conn, day, ids):
    ids = [b for b in ids if conn.execute('SELECT 1 FROM businesses WHERE id=?', (b,)).fetchone()]
    if not ids:
        raise RuntimeError('no daily_autopost businesses exist')
    n = datetime.date.fromisoformat(day).toordinal()
    return conn.execute('SELECT * FROM businesses WHERE id=?', (ids[n % len(ids)],)).fetchone()


def ensure_en_business(conn, now=None):
    """English twin of the Rachel business row (same owner customer + brand images, English USD profile)."""
    if conn.execute('SELECT 1 FROM businesses WHERE id=?', (RACHEL_BUSINESS_EN,)).fetchone():
        return
    src = conn.execute('SELECT * FROM businesses WHERE id=?', (RACHEL_BUSINESS,)).fetchone()
    prof = json.loads(src['profile'])
    prof['profile'] = dict(EN_PROFILE)
    prof['suggestions'] = dict(prof.get('suggestions') or {}, tone='friendly',
                               topics=['what Rachel makes from one link', 'how ordering works', 'pricing in USD', 'example promo videos'])
    prof.pop('sample_captions', None)
    prof['images'] = []  # Indonesian-text brand images stay out of global videos
    prof['source_url'] = EN_SITE
    t = time.time() if now is None else now
    conn.execute('INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                 (RACHEL_BUSINESS_EN, src['customer_id'], EN_SITE, 'web:rachel.pethalvoid.com:en',
                  json.dumps(prof, ensure_ascii=False), '[]', t, t))


def ensure_order(conn, day, biz, now=None, lang='id'):
    ref = ('daily-autopost:' if lang == 'id' else 'daily-autopost-%s:' % lang) + day
    o = conn.execute('SELECT * FROM orders WHERE pay_ref=?', (ref,)).fetchone()
    if o:
        return o, False
    t = time.time() if now is None else now
    oid = 'RCH-' + day[2:].replace('-', '') + '-D' + core.new_id(5).upper()
    conn.execute('''INSERT INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
        pay_provider,pay_ref,is_test,paid_at,created_at,updated_at,utm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (oid, biz['customer_id'], biz['id'], 'internal_demo', 'daily', json.dumps(SNAPSHOT_EN if lang == 'en' else SNAPSHOT, ensure_ascii=False), 0, 'paid',
         core.cfg()['tts']['default_provider'], 'internal', ref, 0, t, t, t, json.dumps({'utm_source': 'daily_autopost'})))
    conn.execute('INSERT OR IGNORE INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)', (oid, 'queued', t, t, t))
    core.log(oid, 'DAILY AUTOPOST order created for %s (internal, amount 0)' % biz['id'])
    return conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone(), True


def wait_done(conn, oid, timeout_s, poll_s=30, sleep=time.sleep):
    end = time.time() + timeout_s
    while True:
        o = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        if o['status'] == 'done':
            return o
        if o['status'] == 'failed':
            raise RuntimeError('order %s failed: %s' % (oid, (o['error'] or '')[:300]))
        if time.time() >= end:
            raise RuntimeError('order %s not done after %d min (status %s)' % (oid, timeout_s // 60, o['status']))
        sleep(poll_s)


def video_of(oid):
    base = os.path.join(core.FILES_DIR, 'orders', oid)
    for sub in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, sub, 'motion_result.json')
        if os.path.isfile(p):
            m = json.load(open(p, encoding='utf-8'))
            for f in m.get('files') or []:
                if os.path.isfile(os.path.join(base, 'pack', f)):
                    return f, m.get('title') or ''
    vids = os.path.join(base, 'pack', 'video')
    for f in sorted(os.listdir(vids)) if os.path.isdir(vids) else []:
        if f.endswith('.mp4'):
            return 'video/' + f, ''
    raise RuntimeError('order %s finished but has no video file' % oid)


def queue_item(conn, o, brand, rel, title, profile, approved, now=None, lang='id'):
    publish.ensure_schema(conn)
    t = time.time() if now is None else now
    conn.execute('''INSERT OR IGNORE INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,
        scheduled_at,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',
        (SUB_ID, o['id'], rel, publish.daily_caption_en(title) if lang == 'en' else publish.daily_caption(brand, title),
         json.dumps(PLATFORMS[lang]), profile, t,
         'approved' if approved else 'awaiting_approval', t, t))
    if approved:
        conn.execute("UPDATE autopost_queue SET status='approved' WHERE subscription_id=? AND source_order_id=? AND status='awaiting_approval'",
                     (SUB_ID, o['id']))
    return conn.execute('SELECT * FROM autopost_queue WHERE subscription_id=? AND source_order_id=?', (SUB_ID, o['id'])).fetchone()


def run(conn=None, do_publish=False, day=None, sleep=time.sleep, client=None, alert=alerts.send, lang='id'):
    conn = conn or core.db()
    s = settings(); day = day or wib_day()
    if lang == 'en':
        ensure_en_business(conn)
        s['businesses'] = [RACHEL_BUSINESS_EN]
    stage = 'start'
    try:
        stage = 'order'
        biz = pick_business(conn, day, s['businesses'])
        prof = json.loads(biz['profile'] or '{}')
        brand = (prof.get('profile') or prof).get('business_name') or ''
        o, _ = ensure_order(conn, day, biz, lang=lang)
        stage = 'render'
        o = wait_done(conn, o['id'], s['timeout_min'] * 60, sleep=sleep)
        rel, title = video_of(o['id'])
        stage = 'queue'
        item = queue_item(conn, o, brand, rel, title, s['profile'], approved=do_publish, lang=lang)
        if not do_publish:
            core.log(o['id'], 'daily autopost dry-run: queued item %s (not published)' % item['id'])
            return {'ok': True, 'order_id': o['id'], 'item_id': item['id'], 'published': False}
        stage = 'publish'
        r = publish.publish(conn, item['id'], client=client)
        alert('✅ Rachel daily post OK (%s, %s)\n%s' % (brand, o['id'], (r.get('post_urls') or r.get('post_url') or r.get('request_id') or 'dikirim ke n8n')
              + ('\n⚠️ sebagian gagal: %s' % r['error'] if r.get('error') else '')), o['id'])
        return {'ok': True, 'order_id': o['id'], 'item_id': item['id'], 'published': True, 'url': r.get('post_url')}
    except Exception as e:
        alert('🚨 Rachel daily post GAGAL di tahap %s (%s)\n%s\nKemungkinan Rachel lagi bermasalah. Cek: journalctl -u rachel-shop-worker'
              % (stage, day, str(e)[:500]), 'daily-autopost')
        core.log('daily-autopost', 'FAILED at %s: %s' % (stage, str(e)[:300]), 'error')
        return {'ok': False, 'stage': stage, 'error': str(e)[:500]}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--publish', action='store_true', help='actually post the Reel (also needs AUTOPOST_LIVE=1)')
    ap.add_argument('--lang', choices=('en',), default=DEFAULT_LANG, help='English/USD global post to all platforms (Indonesian disabled)')
    a = ap.parse_args()
    core.init_db()
    res = run(do_publish=a.publish, lang=a.lang)
    print(json.dumps(res, ensure_ascii=False))
    sys.exit(0 if res['ok'] else 1)
