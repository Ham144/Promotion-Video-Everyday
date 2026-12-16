"""Rachel credit packs (27 Nov 2026, owner-approved).

One-time Dodo packs (USD): Starter $9 = 120, Growth $19 = 300, Agency $49 = 1000 credits. Credits never expire.
Costs: poster 10, carousel 20, video 50 credits. Identity is the email (no passwords): a signed wallet link shown
after purchase (and the existing email-OTP login) both resolve to that email.

Ledger rules (table credit_ledger, append-only):
  purchase  +N  ref=<purchase id>          (UNIQUE(kind, ref): a replayed webhook can never grant twice)
  spend     -N  ref=<order id>[:retryK]    (balance check + insert in ONE 'BEGIN IMMEDIATE' transaction)
  refund    +N  ref=<order id>:rK          (failed generation: unfinished items are refunded automatically, never more than spent)
  adjust    ±N  ref=<free text>            (manual owner corrections)
Balance = SUM(delta) per email; it can never go negative through spend().
"""
import hashlib, hmac, json, re, time
import core

SCHEMA = """
CREATE TABLE IF NOT EXISTS credit_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, delta INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('purchase','spend','refund','adjust')), ref TEXT NOT NULL,
  order_id TEXT, purchase_id TEXT, note TEXT, created_at REAL NOT NULL, UNIQUE(kind, ref));
CREATE INDEX IF NOT EXISTS ix_credit_ledger_email ON credit_ledger(email, created_at);
CREATE INDEX IF NOT EXISTS ix_credit_ledger_order ON credit_ledger(order_id);
CREATE TABLE IF NOT EXISTS credit_purchases (
  id TEXT PRIMARY KEY, email TEXT NOT NULL, pack_id TEXT NOT NULL, credits INTEGER NOT NULL, usd_cents INTEGER NOT NULL,
  status TEXT NOT NULL, pay_provider TEXT NOT NULL, pay_ref TEXT, checkout_url TEXT, payment_id TEXT, lang TEXT,
  is_test INTEGER NOT NULL DEFAULT 0, utm TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, paid_at REAL);
CREATE INDEX IF NOT EXISTS ix_credit_purchases_email ON credit_purchases(email, created_at);
"""

DEFAULT_COSTS = {'poster': 10, 'carousel': 20, 'short': 50}
DEFAULT_PACKS = [
    {'id': 'starter', 'name': 'Starter', 'usd_cents': 900, 'credits': 120},
    {'id': 'growth', 'name': 'Growth', 'usd_cents': 1900, 'credits': 300, 'popular': True},
    {'id': 'agency', 'name': 'Agency', 'usd_cents': 4900, 'credits': 1000},
]
PURCHASE_RE = re.compile(r'^CRD-\d{6}-[A-Z0-9]{6,12}$')


class CreditError(Exception):
    pass


def ensure_schema(conn=None):
    (conn or core.db()).executescript(SCHEMA)


def conf():
    return (core.cfg().get('credits') or {})


def enabled():
    return bool(conf().get('enabled', False))


def costs():
    c = dict(DEFAULT_COSTS)
    c.update({k: int(v) for k, v in (conf().get('costs') or {}).items() if k in c})
    return c


def packs():
    return conf().get('packs') or DEFAULT_PACKS


def pack(pack_id):
    return next((p for p in packs() if p['id'] == pack_id), None)


def norm_email(email):
    return str(email or '').strip().lower()[:200]


def selection_cost(snap):
    """Credits for a priced selection (core.price_selection snapshot): posters x10 + carousels x20 + videos x50."""
    c = costs()
    return int(snap.get('poster') or 0) * c['poster'] + int(snap.get('carousel') or 0) * c['carousel'] + len(snap.get('shorts') or []) * c['short']


def balance(email, conn=None):
    r = (conn or core.db()).execute('SELECT COALESCE(SUM(delta),0) FROM credit_ledger WHERE email=?', (norm_email(email),)).fetchone()
    return int(r[0])


def history(email, limit=50):
    rows = core.db().execute('SELECT delta,kind,ref,order_id,purchase_id,note,created_at FROM credit_ledger WHERE email=? ORDER BY id DESC LIMIT ?',
                             (norm_email(email), int(limit))).fetchall()
    return [dict(r) for r in rows]


def _tx(fn):
    db = core.db()
    db.execute('BEGIN IMMEDIATE')
    try:
        out = fn(db)
        db.execute('COMMIT')
        return out
    except Exception:
        db.execute('ROLLBACK')
        raise


# ---------------- purchases ----------------
def new_purchase_id():
    return 'CRD-' + time.strftime('%y%m%d') + '-' + core.new_id(6).upper()[:8]


def create_purchase(email, pack_id, lang='en', is_test=0, utm=None, provider=None):
    """Create a pending purchase row + a Dodo checkout session for the pack. -> purchase dict (with checkout_url)."""
    import payments
    p = pack(pack_id)
    if not p:
        raise CreditError('unknown pack')
    email = norm_email(email)
    pid = new_purchase_id()
    prov = provider or payments.provider('dodo')
    now = core.now()
    core.db().execute('''INSERT INTO credit_purchases(id,email,pack_id,credits,usd_cents,status,pay_provider,lang,is_test,utm,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (pid, email, p['id'], int(p['credits']), int(p['usd_cents']), 'pending', prov.name, lang, int(is_test),
                       json.dumps(utm, ensure_ascii=False) if utm else None, now, now))
    try:
        q = prov.create_pack_checkout(pid, p, email, lang=lang)
    except Exception as e:
        core.db().execute("UPDATE credit_purchases SET status='error', updated_at=? WHERE id=?", (core.now(), pid))
        core.log(pid, 'credit checkout create failed: %s' % str(e)[:160], 'error')
        raise
    core.db().execute('UPDATE credit_purchases SET pay_ref=?, checkout_url=?, updated_at=? WHERE id=?', (q['pay_ref'], q['checkout_url'], core.now(), pid))
    core.log(pid, 'credit purchase created pack=%s credits=%d usd=%.2f test=%d' % (p['id'], p['credits'], p['usd_cents'] / 100, int(is_test)))
    return get_purchase(pid)


def get_purchase(pid):
    if not PURCHASE_RE.match(str(pid or '')):
        return None
    r = core.db().execute('SELECT * FROM credit_purchases WHERE id=?', (pid,)).fetchone()
    return dict(r) if r else None


def grant_owner_pack(email, pack_id, utm=None):
    """Zero-revenue pack for a verified owner checkout password. Credits are real; the row is not a paid sale."""
    p = pack(pack_id)
    if not p:
        raise CreditError('unknown pack')
    email = norm_email(email)
    pid = new_purchase_id()
    now = core.now()
    core.db().execute('''INSERT INTO credit_purchases(id,email,pack_id,credits,usd_cents,status,pay_provider,pay_ref,lang,is_test,utm,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (pid, email, p['id'], int(p['credits']), 0, 'pending', 'internal', 'owner-password:' + pid, 'en', 1,
                       json.dumps(utm, ensure_ascii=False) if utm else None, now, now))
    grant_purchase(pid, 'owner-password')
    core.log(pid, 'OWNER PASSWORD credit pack %s credits=%d amount=0' % (p['id'], int(p['credits'])))
    return get_purchase(pid)


def grant_purchase(pid, payment_id=None):
    """Mark the purchase paid and add its credits exactly once. -> True when this call granted."""
    def run(db):
        cur = db.execute("UPDATE credit_purchases SET status='paid', paid_at=?, payment_id=COALESCE(?,payment_id), updated_at=? "
                         "WHERE id=? AND status IN ('pending','expired','error')", (core.now(), payment_id, core.now(), pid))
        if not cur.rowcount:
            return False
        p = db.execute('SELECT * FROM credit_purchases WHERE id=?', (pid,)).fetchone()
        db.execute('INSERT OR IGNORE INTO credit_ledger(email,delta,kind,ref,purchase_id,note,created_at) VALUES(?,?,?,?,?,?,?)',
                   (p['email'], int(p['credits']), 'purchase', pid, pid, '%s pack' % p['pack_id'], core.now()))
        return True
    granted = _tx(run)
    if granted:
        core.log(pid, 'CREDITS GRANTED (purchase paid)')
    return granted


def handle_dodo_notification(prov, body):
    """Dodo webhook for a CRD- purchase (signature already verified by the caller). Re-checks the payment with the Dodo API:
    succeeded, USD, amount >= pack price, metadata.purchase id matches. Idempotent. -> (http code, json)."""
    pid = str(prov.notification_order_id(body) or '')
    p = get_purchase(pid)
    if not p or p['pay_provider'] != prov.name:
        return 404, {'ok': False}
    core.db().execute('INSERT OR IGNORE INTO payment_events(order_id,provider,event_id,status,amount,raw,created_at) VALUES(?,?,?,?,?,?,?)',
                      (pid, prov.name, prov.notification_event_id(body), prov.notification_status(body), int(float(prov.notification_amount(body) or 0)),
                       json.dumps(body)[:4000], core.now()))
    try:
        st = prov.fetch_pack_payment(body)
    except Exception as e:
        core.log(pid, 'credit status re-check failed: %s' % str(e)[:160], 'error')
        return 502, {'ok': False}
    import payments
    state = payments.classify(st.get('status'))
    meta_ok = (st.get('metadata') or {}).get('purchase_id') == pid
    amount_ok = str(st.get('currency') or '').upper() == 'USD' and int(st.get('total_amount') or -1) >= int(p['usd_cents'])
    if state == 'paid' and meta_ok and amount_ok:
        grant_purchase(pid, st.get('payment_id'))
    elif state == 'paid':
        core.log(pid, 'credit payment mismatch: meta_ok=%s amount=%s %s expected %s' % (meta_ok, st.get('total_amount'), st.get('currency'), p['usd_cents']), 'error')
    elif state == 'failed' and p['status'] == 'pending':
        core.db().execute("UPDATE credit_purchases SET status='expired', updated_at=? WHERE id=? AND status='pending'", (core.now(), pid))
    return 200, {'ok': True}


# ---------------- spending / refunds ----------------
def spend_for_order(email, order_id, amount, insert_order=None):
    """Atomically: check balance >= amount, write the spend row, and (optionally) insert the order rows via insert_order(db)
    in the SAME transaction. Raises CreditError('insufficient') without writing anything when the balance is too low."""
    email = norm_email(email)
    amount = int(amount)
    if amount <= 0:
        raise CreditError('invalid amount')

    def run(db):
        bal = balance(email, db)
        if bal < amount:
            raise CreditError('insufficient:%d' % bal)
        n = db.execute("SELECT COUNT(*) FROM credit_ledger WHERE kind='spend' AND order_id=?", (order_id,)).fetchone()[0]
        db.execute('INSERT INTO credit_ledger(email,delta,kind,ref,order_id,note,created_at) VALUES(?,?,?,?,?,?,?)',
                   (email, -amount, 'spend', order_id if not n else '%s:retry%d' % (order_id, n), order_id, None, core.now()))
        if insert_order:
            insert_order(db)
        return bal - amount
    left = _tx(run)
    core.log(order_id, 'CREDITS SPENT %d by %s (balance left %d)' % (amount, email, left))
    return left


def order_net_spent(order_id, conn=None):
    """Credits currently held by an order = spends - refunds (>= 0)."""
    r = (conn or core.db()).execute('SELECT COALESCE(SUM(delta),0) FROM credit_ledger WHERE order_id=?', (order_id,)).fetchone()
    return max(0, -int(r[0]))


def unfinished_cost(order):
    """Credits for the items of an order that were NOT delivered (status != done)."""
    c = costs()
    snap = json.loads(order['package_snapshot'] or '{}')
    rows = core.db().execute('SELECT kind, status FROM order_items WHERE order_id=? AND idx>=0', (order['id'],)).fetchall()
    if not rows:
        return int(snap.get('credits') or selection_cost(snap))
    return sum(c.get(r['kind'], 0) for r in rows if r['status'] != 'done') + max(0, _missing_items_cost(snap, rows, c))


def _missing_items_cost(snap, rows, c):
    """Items in the snapshot that never got an order_items row (layout not reached) are unfinished too."""
    want = {'poster': int(snap.get('poster') or 0), 'carousel': int(snap.get('carousel') or 0), 'short': len(snap.get('shorts') or [])}
    have = {}
    for r in rows:
        have[r['kind']] = have.get(r['kind'], 0) + 1
    return sum(max(0, want[k] - have.get(k, 0)) * c[k] for k in want)


def refund_order(order, reason='generation failed'):
    """Refund the unfinished part of a failed credits order: the order keeps only the credits of delivered items. Idempotent.
    -> credits refunded (0 when nothing to refund / not a credits order)."""
    if order['pay_provider'] != 'credits':
        return 0
    keep = _keep(order)

    def run(db):
        held = order_net_spent(order['id'], db)
        amt = held - keep
        if amt <= 0:
            return 0, None
        email = db.execute("SELECT email FROM credit_ledger WHERE order_id=? AND kind='spend' ORDER BY id LIMIT 1", (order['id'],)).fetchone()['email']
        n = db.execute("SELECT COUNT(*) FROM credit_ledger WHERE kind='refund' AND order_id=?", (order['id'],)).fetchone()[0]
        db.execute('INSERT INTO credit_ledger(email,delta,kind,ref,order_id,note,created_at) VALUES(?,?,?,?,?,?,?)',
                   (email, amt, 'refund', '%s:r%d' % (order['id'], n), order['id'], str(reason)[:200], core.now()))
        return amt, email
    amt, email = _tx(run)
    if amt:
        core.log(order['id'], 'CREDITS REFUNDED %d to %s (%s)' % (amt, email, str(reason)[:120]))
    return amt


def _keep(order):
    """Credits an order may keep = credits of its delivered items."""
    snap = json.loads(order['package_snapshot'] or '{}')
    return max(0, int(snap.get('credits') or selection_cost(snap)) - unfinished_cost(order))


def refund_due(order):
    """Credits a failed credits order still owes back (0 when fully refunded). Read-only."""
    return max(0, order_net_spent(order['id']) - _keep(order))


def unrefunded_failed_orders():
    """Daily-check alarm: failed credits orders that still hold credits for undelivered items (must be empty)."""
    rows = core.db().execute("SELECT * FROM orders WHERE pay_provider='credits' AND status='failed'").fetchall()
    return [r['id'] for r in rows if refund_due(r) > 0]


def order_refunded(order_id):
    r = core.db().execute("SELECT COALESCE(SUM(delta),0) FROM credit_ledger WHERE order_id=? AND kind='refund'", (order_id,)).fetchone()
    return int(r[0])


def adjust(email, delta, ref, note=''):
    core.db().execute('INSERT INTO credit_ledger(email,delta,kind,ref,note,created_at) VALUES(?,?,?,?,?,?)',
                      (norm_email(email), int(delta), 'adjust', ref, note, core.now()))


# ---------------- wallet link (signed, no password) ----------------
def _sig(secret, pid, email):
    return hmac.new(secret, ('wallet:%s:%s' % (pid, norm_email(email))).encode(), hashlib.sha256).hexdigest()[:32]


def wallet_token(secret, purchase):
    return '%s.%s' % (purchase['id'], _sig(secret, purchase['id'], purchase['email']))


def email_for_wallet_token(secret, token):
    """Valid only for a PAID purchase; revocable by setting that purchase's status to 'revoked'."""
    try:
        pid, sig = str(token or '').split('.', 1)
    except ValueError:
        return None
    p = get_purchase(pid)
    if not p or p['status'] != 'paid':
        return None
    return p['email'] if hmac.compare_digest(_sig(secret, pid, p['email']), sig) else None
