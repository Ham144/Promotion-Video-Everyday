"""Rachel Auto-Post monthly subscription via one-off Ashari QRIS charges (~80% build, NOT live).

Indonesia has no workable auto-debit, so every cycle is a fresh QRIS charge.
Everything here is inert unless SUBSCRIPTIONS_ENABLED=1.  Charges use the
reference prefix 'SUB-' so the one-time order path ('RCH-...') never sees them.
Left deliberately undone: customer UI, emails/WA reminders, scheduler, pricing page.
"""
import time

import billing
import core
import payments

REF_PREFIX = 'SUB-'
CYCLE_DAYS = 30
DEFAULT_RENEW_DAYS_BEFORE = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscription_charges (
  reference TEXT PRIMARY KEY, subscription_id TEXT NOT NULL, cycle_start REAL NOT NULL, cycle_end REAL NOT NULL,
  amount_idr INTEGER NOT NULL, provider TEXT NOT NULL, pay_ref TEXT, qr_string TEXT, qr_url TEXT, expires_at REAL,
  status TEXT NOT NULL, paid_at REAL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
  UNIQUE(subscription_id, cycle_start));
"""


def enabled():
    return core.secret('SUBSCRIPTIONS_ENABLED', '0').lower() in ('1', 'true', 'yes')


def ensure_schema(conn):
    conn.executescript(SCHEMA)


def plan(plan_id='autopost'):
    p = (core.cfg().get('upsell', {}).get(plan_id) or {})
    return {'id': plan_id, 'price_idr': int(p.get('price_idr') or 999000), 'quotas': dict(p.get('quotas') or {}),
            'name': p.get('name') or 'Rachel Auto-Post'}


def make_reference(sub_id, cycle_start):
    # Deterministic: same sub+cycle -> same reference -> Ashari Idempotency-Key dedupes double clicks/retries.
    return '%s%s-%d' % (REF_PREFIX, sub_id.replace('sub-', '')[:24], int(cycle_start))


def is_subscription_ref(ref):
    return str(ref or '').startswith(REF_PREFIX)


def _next_window(sub, now):
    start = now
    if sub['status'] in ('active', 'grace') and sub['current_period_end'] > now:
        start = sub['current_period_end']
    return start, start + CYCLE_DAYS * 86400


def start_subscription(conn, *, account_id, prov, plan_id='autopost', email='', now=None):
    """Create a (suspended) subscription and its first cycle charge. Activation happens on webhook."""
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    sub = billing.create_subscription(conn, account_id=account_id, plan_id=plan_id, provider=prov.name,
                                      provider_subscription_id=core.new_id(12).lower(), starts_at=now, ends_at=now + 1,
                                      metadata={'billing': 'qris_per_cycle'}, at=now)
    return sub, create_cycle_charge(conn, sub_id=sub['id'], prov=prov, email=email, now=now)


def create_cycle_charge(conn, *, sub_id, prov, email='', now=None):
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    sub = conn.execute('SELECT * FROM subscriptions WHERE id=?', (sub_id,)).fetchone()
    if not sub:
        raise ValueError('unknown subscription')
    if sub['status'] == 'cancelled':
        raise ValueError('subscription cancelled')
    start, end = _next_window(sub, now)
    existing = conn.execute('SELECT * FROM subscription_charges WHERE subscription_id=? AND cycle_start=?', (sub_id, start)).fetchone()
    if existing and existing['status'] in ('pending', 'paid'):
        return dict(existing)
    p = plan(sub['plan_id'])
    ref = make_reference(sub_id, start)
    q = prov.create_qr(ref, p['price_idr'], 24 * 60, customer_email=email,
                       product_details='RACHEL langganan %s' % p['name'])
    conn.execute('''INSERT OR REPLACE INTO subscription_charges(reference,subscription_id,cycle_start,cycle_end,amount_idr,provider,
        pay_ref,qr_string,qr_url,expires_at,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                 (ref, sub_id, start, end, p['price_idr'], prov.name, q.get('pay_ref'), q.get('qr_string'), q.get('qr_url'),
                  q.get('expires_at'), 'pending', now, now))
    return dict(conn.execute('SELECT * FROM subscription_charges WHERE reference=?', (ref,)).fetchone())


def handle_notification(conn, prov, body, now=None):
    """Webhook branch for SUB- references. Signature is already verified by the caller."""
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    ref = str(prov.notification_order_id(body) or '')
    ch = conn.execute('SELECT * FROM subscription_charges WHERE reference=?', (ref,)).fetchone()
    if not ch or ch['provider'] != prov.name:
        return 404, {'ok': False}
    st = prov.fetch_status(ref, body)  # never trust the webhook body alone
    state = payments.classify(st.get('transaction_status'), st.get('fraud_status'))
    amount_ok = st.get('gross_amount') is not None and int(float(st['gross_amount'])) == int(ch['amount_idr'])
    if state == 'paid' and amount_ok:
        sub = conn.execute('SELECT * FROM subscriptions WHERE id=?', (ch['subscription_id'],)).fetchone()
        res = billing.apply_paid_cycle(conn, provider=prov.name, event_id='charge:' + str(st.get('transaction_id') or ch['pay_ref'] or ref),
                                       provider_subscription_id=sub['provider_subscription_id'], starts_at=ch['cycle_start'],
                                       ends_at=ch['cycle_end'], quotas=plan(sub['plan_id'])['quotas'], raw={'reference': ref}, at=now)
        conn.execute("UPDATE subscription_charges SET status='paid', paid_at=COALESCE(paid_at,?), updated_at=? WHERE reference=?", (now, now, ref))
        core.log(ref, 'SUB cycle paid applied=%s' % res.get('applied'))
        if res.get('applied'):
            try:
                import autopost; autopost.on_activated(conn, ch['subscription_id'], now=now)
            except Exception as e:
                core.log(ref, 'autopost hook error: %s' % str(e)[:120], 'error')
        return 200, {'ok': True, 'applied': res.get('applied')}
    if state == 'paid':
        core.log(ref, 'SUB amount mismatch got %s expected %s' % (st.get('gross_amount'), ch['amount_idr']), 'error')
    elif state == 'failed' and ch['status'] == 'pending':
        conn.execute("UPDATE subscription_charges SET status='expired', updated_at=? WHERE reference=?", (now, ref))
    return 200, {'ok': True}


def renew_due(conn, prov, *, days_before=DEFAULT_RENEW_DAYS_BEFORE, now=None, dry_run=True):
    """Create next-cycle charges for active subs expiring within N days. NOT scheduled anywhere yet."""
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    rows = conn.execute("""SELECT s.* FROM subscriptions s WHERE s.status IN ('active','grace') AND s.cancel_at_period_end=0
        AND s.current_period_end > ? AND s.current_period_end - ? <= ?
        AND NOT EXISTS (SELECT 1 FROM subscription_charges c WHERE c.subscription_id=s.id AND c.cycle_start=s.current_period_end
                        AND c.status IN ('pending','paid'))""", (now, now, days_before * 86400)).fetchall()
    out = []
    for s in rows:
        if dry_run:
            out.append({'subscription_id': s['id'], 'would_charge_ref': make_reference(s['id'], s['current_period_end'])})
        else:
            out.append(create_cycle_charge(conn, sub_id=s['id'], prov=prov, now=now))
    return out


def start_owner_trial(conn, *, account_id, plan_id='autopost', days=None, now=None):
    """Free owner trial: active immediately, amount 0, NO payment provider call."""
    ensure_schema(conn)
    now = time.time() if now is None else float(now)
    if days is None:
        days = int((core.cfg().get('upsell', {}).get(plan_id) or {}).get('trial_days') or 14)
    ex = conn.execute("SELECT * FROM subscriptions WHERE account_id=? AND plan_id=? AND provider='trial'", (account_id, plan_id)).fetchone()
    if ex:
        return dict(ex), None
    sub = billing.create_subscription(conn, account_id=account_id, plan_id=plan_id, provider='trial',
                                      provider_subscription_id='trial-' + account_id, starts_at=now, ends_at=now + days * 86400,
                                      metadata={'trial': True, 'amount_idr': 0}, at=now)
    billing.apply_paid_cycle(conn, provider='trial', event_id='trial-start-' + sub['id'], provider_subscription_id=sub['provider_subscription_id'],
                             starts_at=now, ends_at=now + days * 86400, quotas=plan(plan_id)['quotas'], raw={'trial': True, 'amount_idr': 0}, at=now)
    import autopost
    planned = autopost.on_activated(conn, sub['id'], now=now)
    return dict(conn.execute('SELECT * FROM subscriptions WHERE id=?', (sub['id'],)).fetchone()), planned


def expire_lapsed(conn, now=None):
    now = time.time() if now is None else float(now)
    return conn.execute("UPDATE subscriptions SET status='suspended', updated_at=? WHERE status IN ('active','grace') AND current_period_end < ?",
                        (now, now)).rowcount
