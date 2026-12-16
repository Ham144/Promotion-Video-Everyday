"""Wrapper around edu_post.py for a 2nd daily slot (3 Dec 2026): separate pay_ref suffix so the
per-day idempotency does not reuse the morning order; platforms instagram+facebook only. edu_post.py untouched."""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import edu_post as E
import core, gen, daily_post


def ensure_order(conn, day, biz, brief, slot):
    ref = 'daily-edu-en:%s:%s' % (day, slot)
    o = conn.execute('SELECT * FROM orders WHERE pay_ref=?', (ref,)).fetchone()
    if o:
        return o
    t = time.time()
    oid = 'RCH-' + day[2:].replace('-', '') + '-E' + core.new_id(5).upper()
    conn.execute('''INSERT INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,tts_provider,
        pay_provider,pay_ref,is_test,paid_at,created_at,updated_at,utm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (oid, biz['customer_id'], biz['id'], 'internal_demo', 'daily', json.dumps(E.SNAPSHOT), 0, 'paid',
         'edge', 'internal', ref, 0, t, t, t, json.dumps({'utm_source': 'daily_edu'})))
    gen.item_put(oid, -1, 'plan', 'done', {'posters': [], 'carousels': [], 'shorts': [{'topic': brief['topic'], 'angle': brief['angle']}]})
    conn.execute('INSERT OR IGNORE INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)', (oid, 'queued', t, t, t))
    core.log(oid, 'DAILY EDU order created (internal, amount 0, slot %s): %s' % (slot, brief['topic'][:120]))
    return conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--topic-file', required=True)
    ap.add_argument('--slot', required=True)
    a = ap.parse_args()
    brief = json.load(open(a.topic_file, encoding='utf-8'))
    E.PLATFORMS[:] = ['instagram', 'facebook']
    core.init_db(); conn = core.db(); day = daily_post.wib_day()
    biz = E.ensure_biz(conn)
    o = ensure_order(conn, day, biz, brief, a.slot)
    print('order', o['id'], flush=True)
    o = daily_post.wait_done(conn, o['id'], 90 * 60)
    rel, title = daily_post.video_of(o['id'])
    try:
        mr = json.load(open(os.path.join(core.FILES_DIR, 'orders', o['id'], 'v0', 'motion_result.json')))
    except (OSError, ValueError):
        mr = {}
    if mr.get('spec_source') == 'fallback':
        raise SystemExit('render used the generic fallback spec (LLM spec invalid): not queued.')
    item = E.queue(conn, o, rel, brief)
    print(json.dumps({'ok': True, 'order_id': o['id'], 'item_id': item['id'], 'file_rel': rel, 'title': title,
                      'status': item['status'], 'spec_source': mr.get('spec_source')}))
