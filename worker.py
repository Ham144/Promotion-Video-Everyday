"""Single generation worker: ONE job at a time from the SQLite queue. Runs under its own systemd unit with
MemoryMax/CPUQuota/Nice limits, so ffmpeg/video renders can never starve n8n/Postgres/ACA."""
import asyncio, json, os, signal, threading, time, traceback
import alerts, autofill, automation, core, credits, gen, mailer

STOP = False
def _stop(*_):
    global STOP
    STOP = True
signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)

def claim():
    db = core.db()
    db.execute('BEGIN IMMEDIATE')
    try:
        j = db.execute("SELECT * FROM jobs WHERE status='queued' AND run_after<=? ORDER BY id LIMIT 1", (core.now(),)).fetchone()
        if j:
            db.execute("UPDATE jobs SET status='running', attempts=attempts+1, updated_at=? WHERE id=?", (core.now(), j['id']))
        db.execute('COMMIT')
        return j
    except Exception:
        db.execute('ROLLBACK')
        raise

def finish_order(order, zpath, summary):
    c = core.cfg()
    exp = core.now() + c['download_valid_days'] * 86400
    row = core.db().execute('SELECT token FROM downloads WHERE order_id=? ORDER BY created_at DESC LIMIT 1', (order['id'],)).fetchone()
    if row:
        tok = row['token']
        core.db().execute('UPDATE downloads SET path=?, expires_at=? WHERE token=?', (zpath, exp, tok))
    else:
        tok = core.new_id(24)
        core.db().execute('INSERT INTO downloads(token,order_id,path,expires_at,created_at) VALUES(?,?,?,?,?)', (tok, order['id'], zpath, exp, core.now()))
    cost = core.db().execute("SELECT COALESCE(SUM(usd),0) s FROM spend WHERE ref LIKE ? AND kind='paid'", (order['id'] + '#%',)).fetchone()['s']
    core.db().execute("UPDATE orders SET status='done', gen_finished_at=?, cost_usd=?, progress=?, updated_at=? WHERE id=?",
                      (core.now(), cost, json.dumps({'step': 'Selesai', 'done': 1, 'total': 1, 'summary': summary}, ensure_ascii=False, default=str), core.now(), order['id']))
    link = c['base_url'] + '/dl/' + tok
    # Internal demos are generated for the owner without checkout or customer email.
    sent = False if order['kind'] == 'internal_demo' else mailer.send_download(order, link, exp)
    if sent:
        core.db().execute('UPDATE downloads SET emailed_at=? WHERE token=?', (core.now(), tok))
    core.log(order['id'], 'done zip=%s cost=$%.4f emailed=%s' % (os.path.basename(zpath), cost, sent))
    try:  # per-customer webhook (never blocks or fails delivery of the order)
        automation.enqueue_for_order(order['id'])
    except Exception:
        pass

def process(job):
    o = core.db().execute('SELECT * FROM orders WHERE id=?', (job['order_id'],)).fetchone()
    if not o or o['status'] not in ('paid', 'generating', 'waiting_budget'):
        core.db().execute("UPDATE jobs SET status='skipped', updated_at=? WHERE id=?", (core.now(), job['id']))
        return
    if not o['gen_started_at']:
        core.db().execute('UPDATE orders SET gen_started_at=? WHERE id=?', (core.now(), o['id']))
    core.db().execute("UPDATE orders SET status='generating', updated_at=? WHERE id=?", (core.now(), o['id']))
    o = core.db().execute('SELECT * FROM orders WHERE id=?', (o['id'],)).fetchone()
    try:
        biz = core.db().execute('SELECT * FROM businesses WHERE id=?', (o['business_id'],)).fetchone()
        profile = json.loads(biz['profile'] or '{}')
        if profile.get('pending_autofill'):
            core.db().execute('UPDATE orders SET progress=?, updated_at=? WHERE id=?',
                              (json.dumps({'step': 'Membaca informasi bisnis', 'done': 0, 'total': 1}), core.now(), o['id']))
            af = asyncio.run(autofill.collect(biz['source_url']))
            snap = json.loads(o['package_snapshot'] or '{}')
            icp_ctx = snap.get('icp_context')
            if icp_ctx and isinstance(af.get('profile'), dict):
                import icp
                af['profile'] = icp.apply_to_profile(af['profile'], icp_ctx)
            core.db().execute('UPDATE businesses SET profile=?, assets=?, updated_at=? WHERE id=?',
                              (json.dumps(af, ensure_ascii=False), json.dumps(af.get('images', [])), core.now(), biz['id']))
        zpath, summary = gen.run_order(o)
        finish_order(o, zpath, summary)
        core.db().execute("UPDATE jobs SET status='done', updated_at=? WHERE id=?", (core.now(), job['id']))
    except gen.BudgetWait as e:
        if 'saldo openrouter tidak cukup' in str(e).lower():
            core.pause_checkout('OpenRouter insufficient credits')
        wait = core.cfg()['budget']['wait_minutes'] * 60
        core.log(o['id'], 'budget wait: %s' % e, 'warn')
        core.db().execute("UPDATE orders SET status='waiting_budget', updated_at=? WHERE id=?", (core.now(), o['id']))
        core.db().execute("UPDATE jobs SET status='queued', attempts=attempts-1, run_after=?, last_error=?, updated_at=? WHERE id=?",
                          (core.now() + wait, str(e)[:300], core.now(), job['id']))
    except gen.VideoRenderFailed as e:
        core.log(o['id'], 'VIDEO RENDER FAILED (order failed, refund needed): %s\n%s' % (e, traceback.format_exc()[-1500:]), 'error')
        core.db().execute("UPDATE jobs SET status='failed', last_error=?, updated_at=? WHERE id=?", (str(e)[:300], core.now(), job['id']))
        core.db().execute("UPDATE orders SET status='failed', error=?, updated_at=? WHERE id=?", (str(e)[:300], core.now(), o['id']))
        alert_failed(o, e)
    except Exception as e:
        core.log(o['id'], 'job error: %s\n%s' % (e, traceback.format_exc()[-1500:]), 'error')
        j = core.db().execute('SELECT attempts FROM jobs WHERE id=?', (job['id'],)).fetchone()
        if j['attempts'] >= 3:
            core.db().execute("UPDATE jobs SET status='failed', last_error=?, updated_at=? WHERE id=?", (str(e)[:300], core.now(), job['id']))
            core.db().execute("UPDATE orders SET status='failed', error=?, updated_at=? WHERE id=?", (str(e)[:300], core.now(), o['id']))
            alert_failed(o, e)
        else:
            core.db().execute("UPDATE jobs SET status='queued', run_after=?, last_error=?, updated_at=? WHERE id=?",
                              (core.now() + 60 * j['attempts'], str(e)[:300], core.now(), job['id']))

def refund_credits(o, err):
    """Credits orders: automatic, idempotent refund of the undelivered items (27 Nov 2026). Never raises."""
    try:
        return credits.refund_order(o, 'order failed: %s' % str(err)[:150])
    except Exception as e:
        core.log(o['id'], 'credit refund error: %s' % type(e).__name__, 'error')
        return None

def alert_failed(o, err):
    """Owner Telegram alert for a failed order (internal demos/test orders included, labelled by their id).
    Credits orders are refunded in credits first, and the alert says so (or says the refund FAILED)."""
    refunded = refund_credits(o, err) if o['pay_provider'] == 'credits' else None
    try:
        b = core.db().execute('SELECT profile, source_url FROM businesses WHERE id=?', (o['business_id'],)).fetchone()
        prof = json.loads(b['profile'] or '{}') if b else {}
        if isinstance(prof.get('profile'), dict):  # businesses.profile stores the autofill dict {profile: {...}, images: ...}
            prof = prof['profile']
        alerts.send(alerts.order_failed_text(o, err, prof, b['source_url'] if b else '', credits_refunded=refunded), o['id'])
    except Exception as e:
        core.log(o['id'], 'alert_failed error: %s' % type(e).__name__, 'warn')

STUCK_AFTER_S = 90 * 60
_stuck_alerted = set()

def check_stuck():
    """Alert once per job that has been 'running' with no update for STUCK_AFTER_S."""
    rows = core.db().execute("SELECT id, order_id, updated_at FROM jobs WHERE status='running' AND updated_at<?",
                             (core.now() - STUCK_AFTER_S,)).fetchall()
    for r in rows:
        if r['id'] in _stuck_alerted:
            continue
        _stuck_alerted.add(r['id'])
        alerts.send('⚠️ Rachel worker: job %s (order %s) running >%d menit tanpa update — mungkin macet. Cek: journalctl -u rachel-shop-worker'
                    % (r['id'], r['order_id'], STUCK_AFTER_S // 60), r['order_id'])
    return len(rows)

def _watchdog():
    while not STOP:
        try:
            check_stuck()
        except Exception:
            pass
        for _ in range(300):
            if STOP:
                return
            time.sleep(1)

def main():
    core.init_db()
    crashed = core.db().execute("SELECT id, order_id FROM jobs WHERE status='running'").fetchall()
    core.db().execute("UPDATE jobs SET status='queued', updated_at=? WHERE status='running'", (core.now(),))  # crash recovery
    if crashed:
        alerts.send('⚠️ Rachel worker restart saat job berjalan (crash/restart?). Job dikembalikan ke antrean: %s'
                    % ', '.join('%s/%s' % (r['id'], r['order_id']) for r in crashed))
    threading.Thread(target=_watchdog, daemon=True).start()
    threading.Thread(target=automation.delivery_loop, args=(lambda: STOP,), daemon=True).start()
    print('rachel-shop worker ready (single job at a time)', flush=True)
    while not STOP:
        j = claim()
        if not j:
            time.sleep(3)
            continue
        process(j)

if __name__ == '__main__':
    main()
