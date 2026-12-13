"""Rachel Auto-Post: plan posts for an active subscription. DRY-RUN ONLY.

Nothing is ever published from here: there is no publish call yet. Each planned
post stays status='awaiting_approval' until the owner approves the first post and
a publish step (not built) is added behind AUTOPOST_LIVE=1.
"""
import json
import os
import time

import core

SCHEMA = """
CREATE TABLE IF NOT EXISTS autopost_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id TEXT NOT NULL, source_order_id TEXT, file_rel TEXT,
  caption TEXT, platforms TEXT NOT NULL, upload_profile TEXT, scheduled_at REAL NOT NULL, status TEXT NOT NULL,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(subscription_id, source_order_id, file_rel));
"""


def live():
    return core.secret('AUTOPOST_LIVE', '0') == '1'  # publishing is not implemented regardless


def ensure_schema(conn):
    conn.executescript(SCHEMA)


def _latest_content(conn, account_id):
    for o in conn.execute("""SELECT o.id FROM orders o JOIN customers c ON c.id=o.customer_id
            WHERE c.account_id=? AND o.status='done' ORDER BY o.gen_finished_at DESC LIMIT 10""", (account_id,)):
        base = os.path.join(core.FILES_DIR, 'orders', o['id'])
        for sub in ('v0',):
            p = os.path.join(base, sub, 'motion_result.json')
            if os.path.isfile(p):
                m = json.load(open(p, encoding='utf-8'))
                files = m.get('files') or []
                if files:
                    cap = (m.get('caption') or '').strip()
                    if m.get('hashtags'):
                        cap += '\n\n' + m['hashtags']
                    return o['id'], files[0], cap
    return None


def on_activated(conn, subscription_id, now=None, platforms=('instagram',), upload_profile='default'):
    """Called when a subscription becomes active (trial or paid). Plans the first post; never publishes."""
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    sub = conn.execute('SELECT * FROM subscriptions WHERE id=?', (subscription_id,)).fetchone()
    if not sub or sub['status'] != 'active':
        return None
    c = _latest_content(conn, sub['account_id'])
    if not c:
        core.log(subscription_id, 'autopost: no finished content for account yet')
        return None
    oid, rel, cap = c
    conn.execute('''INSERT OR IGNORE INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,
        scheduled_at,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                 (subscription_id, oid, rel, cap, json.dumps(list(platforms)), upload_profile, now + 3600, 'awaiting_approval', now, now))
    core.log(subscription_id, 'autopost planned (dry-run) %s %s' % (oid, rel))
    return dict(conn.execute('SELECT * FROM autopost_queue WHERE subscription_id=? AND source_order_id=? AND file_rel=?',
                             (subscription_id, oid, rel)).fetchone())


def queue(conn, subscription_id=None):
    ensure_schema(conn)
    q = 'SELECT * FROM autopost_queue' + (' WHERE subscription_id=?' if subscription_id else '') + ' ORDER BY scheduled_at'
    return [dict(x) for x in conn.execute(q, (subscription_id,) if subscription_id else ())]
