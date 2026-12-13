"""Read-only customer account view for Rachel's self-serve product."""
import json


def snapshot(conn, account_id, now):
    account = conn.execute('SELECT id,email,created_at FROM accounts WHERE id=?', (account_id,)).fetchone()
    if not account:
        return None
    orders = conn.execute(
        '''SELECT o.id,o.kind,o.package,o.package_snapshot,o.pay_provider,o.amount_idr,o.status,o.created_at,o.updated_at,o.gen_finished_at,
                  d.token,d.path,d.expires_at
           FROM orders o JOIN customers c ON c.id=o.customer_id
           LEFT JOIN downloads d ON d.order_id=o.id
           WHERE c.account_id=? ORDER BY o.created_at DESC''',
        (account_id,),
    ).fetchall()
    items = []
    for row in orders:
        item = dict(row)
        item['download_url'] = ('/dl/' + item['token']) if item['token'] and item['path'] and item['expires_at'] > now else None
        try:
            snap = json.loads(item.get('package_snapshot') or '{}')
        except ValueError:
            snap = {}
        if item.get('pay_provider') == 'credits':  # English-only labels (27 Nov 2026)
            item['amount_label'] = '%d credits' % int(snap.get('credits') or 0)
        elif snap.get('usd_cents'):
            item['amount_label'] = '$%.2f' % (int(snap['usd_cents']) / 100)
        elif not int(item.get('amount_idr') or 0):
            item['amount_label'] = 'free'
        else:
            item['amount_label'] = ''
        item['package_name'] = snap.get('name') or item.get('package')
        for key in ('token', 'path', 'package_snapshot'):
            item.pop(key, None)
        items.append(item)
    subscriptions = [dict(x) for x in conn.execute(
        '''SELECT id,plan_id,status,current_period_start,current_period_end,cancel_at_period_end
           FROM subscriptions WHERE account_id=? ORDER BY created_at DESC''',
        (account_id,),
    ).fetchall()]
    return {'account': dict(account), 'orders': items, 'subscriptions': subscriptions}
