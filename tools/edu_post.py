"""Educational B2B filler for the pethalvoid.com agency (owner rule Nov 20 2026: no Rachel promotion on B2B organic).

Separate from daily_post.py (Rachel flow untouched). One run = one internal Rp0 order (kind=internal_demo, pay_ref
daily-edu-en:<WIB date>, excluded from paid metrics, no payment/CAPI/email) for the business row pethalvoidEduEN
(no website capture, no brand images), with a pre-seeded content plan (topic + tip beats), TOFU funnel ->
rachel-shop-worker renders it -> autopost_queue item (subscription owner-daily-edu, awaiting_approval,
platforms instagram/linkedin/x) with an owner-reviewed caption + X caption. Never publishes.
Usage: venv/bin/python tools/edu_post.py --topic-file brief.json   (brief: topic, angle, caption, x_caption)
Idempotent per WIB day.
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, gen, publish, daily_post

SUB_ID = 'owner-daily-edu'
BIZ_ID = 'pethalvoidEduEN'
SOURCE_KEY = 'edu:pethalvoid.com:en'
PLATFORMS = ['instagram', 'linkedin', 'x']
PROFILE = {
    "business_name": "pethalvoid", "industry": "B2B lead generation, software development and workflow automation agency for small businesses",
    "products_services": "Done-for-you lead generation systems, business workflow automation (n8n), AI chat assistants for FAQs, "
                         "and custom software for small businesses worldwide.",
    "cta_contact": "Want the exact system breakdown? Comment the keyword below and I will DM it to you.",
    "website": "https://pethalvoid.com",
    "target_audience": "Small business owners and lean teams in the US, UK, Canada and Australia who lose leads and hours to manual admin",
    "brand_colors": "#ffd400, #111111, #f5f5f5",
    "usp": "Practical automations that answer, track and follow up every lead without extra staff.",
    "brand_voice": "practical, clear, friendly expert", "visual_style": "dark background, bold yellow accents, clean app and chat UI mockups",
    "avoid": "prices; discounts; Rachel; promo videos; invented statistics or results; guarantees; the word free; brand logos; any non-English text",
    "content_language": "en",
    "motion_mode": "explainer"}  # Nov 22 2026: calm VO-synced explainer render style (owner: visuals were messy, off the VO)
SNAPSHOT = {"poster": 0, "carousel": 0, "shorts": ["tofu"], "lines": [{"kind": "short", "qty": 1, "unit": 0, "subtotal": 0}],
            "total_idr": 0, "carousel_slides": 5, "name": "edu filler · 1 video", "output_language": "en", "price_idr": 0}


def ensure_biz(conn):
    prof = {'profile': dict(PROFILE), 'images': [], 'source_url': '', 'suggestions': {'tone': 'practical', 'topics': []}}
    src = conn.execute('SELECT customer_id FROM businesses WHERE id=?', (daily_post.RACHEL_BUSINESS,)).fetchone()
    t = time.time()
    if conn.execute('SELECT 1 FROM businesses WHERE id=?', (BIZ_ID,)).fetchone():
        conn.execute('UPDATE businesses SET profile=?, updated_at=? WHERE id=?', (json.dumps(prof, ensure_ascii=False), t, BIZ_ID))
    else:
        conn.execute('INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
                     (BIZ_ID, src['customer_id'], '', SOURCE_KEY, json.dumps(prof, ensure_ascii=False), '[]', t, t))
    return conn.execute('SELECT * FROM businesses WHERE id=?', (BIZ_ID,)).fetchone()


def ensure_order(conn, day, biz, brief):  # Nov 21 2026: tts_provider always edge (ElevenLabs unpaid; no spend on filler)
    ref = 'daily-edu-en:' + day
    o = conn.execute('SELECT * FROM orders WHERE pay_ref=?', (ref,)).fetchone()
    if o:
        return o
    t = time.time()
    oid = 'RCH-' + day[2:].replace('-', '') + '-E' + core.new_id(5).upper()
    conn.execute('''INSERT INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
        pay_provider,pay_ref,is_test,paid_at,created_at,updated_at,utm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (oid, biz['customer_id'], biz['id'], 'internal_demo', 'daily', json.dumps(SNAPSHOT), 0, 'paid',
         'edge', 'internal', ref, 0, t, t, t, json.dumps({'utm_source': 'daily_edu'})))
    gen.item_put(oid, -1, 'plan', 'done', {'posters': [], 'carousels': [], 'shorts': [{'topic': brief['topic'], 'angle': brief['angle']}]})
    conn.execute('INSERT OR IGNORE INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)', (oid, 'queued', t, t, t))
    core.log(oid, 'DAILY EDU order created (internal, amount 0): %s' % brief['topic'][:120])
    return conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()


def queue(conn, o, rel, brief):
    publish.ensure_schema(conn)
    t = time.time()
    x = brief['x_caption'].strip()
    xl = len(x) + (23 - len('pethalvoid.com') if 'pethalvoid.com' in x else 0)  # Nov 21 2026: X/Buffer count a link as 23 chars
    if xl > publish.X_LIMIT:
        raise RuntimeError('x_caption %d weighted chars > %d' % (xl, publish.X_LIMIT))
    conn.execute('''INSERT OR IGNORE INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,
        scheduled_at,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',
        (SUB_ID, o['id'], rel, brief['caption'].strip(), json.dumps(PLATFORMS), 'default', t, 'awaiting_approval', t, t))
    conn.execute('UPDATE autopost_queue SET x_caption=? WHERE subscription_id=? AND source_order_id=?', (x, SUB_ID, o['id']))
    return conn.execute('SELECT * FROM autopost_queue WHERE subscription_id=? AND source_order_id=?', (SUB_ID, o['id'])).fetchone()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--topic-file', required=True)
    ap.add_argument('--queue-only', action='store_true', help='order already rendered: just (re)create the queue item')
    a = ap.parse_args()
    brief = json.load(open(a.topic_file, encoding='utf-8'))
    core.init_db(); conn = core.db(); day = daily_post.wib_day()
    biz = ensure_biz(conn)
    o = ensure_order(conn, day, biz, brief)
    print('order', o['id'], flush=True)
    o = daily_post.wait_done(conn, o['id'], 90 * 60)
    rel, title = daily_post.video_of(o['id'])
    try:  # Nov 23 2026: never queue the generic profile template (spec_source 'fallback'); hand-write v0/motion_spec.json and re-render instead
        mr = json.load(open(os.path.join(core.FILES_DIR, 'orders', o['id'], 'v0', 'motion_result.json')))
    except (OSError, ValueError):
        mr = {}
    if mr.get('spec_source') == 'fallback':
        raise SystemExit('render used the generic fallback spec (LLM spec invalid): not queued. Write v0/motion_spec.json by hand and re-render.')
    item = queue(conn, o, rel, brief)
    print(json.dumps({'ok': True, 'order_id': o['id'], 'item_id': item['id'], 'file_rel': rel, 'title': title, 'status': item['status']}))
