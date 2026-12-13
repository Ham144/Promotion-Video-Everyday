"""HTTP routes for Sahira automation (CSV exports, webhook settings, guide page, public media links)."""
import json, mimetypes, os, re, time, urllib.parse
from aiohttp import web
import automation, core

_test_hits = {}
FMTS = ('buffer.zip', 'buffer.csv', 'metricool.csv', 'generic.csv')

def register(app, page, J, current_account):
    base = core.cfg()['base_url'].rstrip('/')
    base_host = urllib.parse.urlsplit(base).netloc

    def origin_ok(r):
        o = r.headers.get('Origin')
        if not o:
            return True
        try:
            return urllib.parse.urlsplit(o).netloc in (r.host, base_host)
        except Exception:
            return False

    def own_done_orders(account_id, limit=20):
        rows = core.db().execute(
            """SELECT o.id FROM orders o JOIN customers c ON c.id=o.customer_id JOIN downloads d ON d.order_id=o.id
               WHERE c.account_id=? AND o.status='done' AND d.expires_at>? GROUP BY o.id ORDER BY o.created_at DESC LIMIT ?""",
            (account_id, core.now(), limit)).fetchall()
        return [x['id'] for x in rows]

    def file_response(fmt, posts, oid, query):
        h = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'}
        if fmt == 'buffer.zip':
            body, ct, name = automation.buffer_zip(posts), 'application/zip', 'sahira-buffer-%s.zip' % oid
        elif fmt == 'buffer.csv':
            pf = query.get('platform', '')
            if pf not in automation.buffer_platforms(posts):
                return J({'ok': False, 'error': 'Choose a platform: ' + ', '.join(automation.buffer_platforms(posts))}, 400)
            body, ct, name = automation.buffer_csv(posts, pf).encode('utf-8'), 'text/csv; charset=utf-8', 'sahira-buffer-%s-%s.csv' % (pf, oid)
        elif fmt == 'metricool.csv':
            body, ct, name = automation.metricool_csv(posts).encode('utf-8'), 'text/csv; charset=utf-8', 'sahira-metricool-%s.csv' % oid
        elif fmt == 'generic.csv':
            body, ct, name = automation.generic_csv(posts).encode('utf-8'), 'text/csv; charset=utf-8', 'sahira-generic-%s.csv' % oid
        else:
            return J({'ok': False, 'error': 'Unknown format'}, 404)
        h['Content-Disposition'] = 'attachment; filename="%s"' % name
        return web.Response(body=body, content_type=ct.split(';')[0], charset='utf-8' if 'csv' in ct else None, headers=h)

    def done_order(oid):
        o = core.db().execute('SELECT id,status FROM orders WHERE id=?', (oid,)).fetchone()
        if not o:
            return None, J({'ok': False, 'error': 'Order not found'}, 404)
        if o['status'] != 'done':
            return None, J({'ok': False, 'error': 'This order is not finished yet.'}, 409)
        if not automation.media_token(oid):
            return None, J({'ok': False, 'error': 'The media links for this order have expired (7 days).'}, 410)
        return o, None

    async def order_export_summary(r):
        oid = r.match_info['id']
        o, err = done_order(oid)
        if err:
            return err
        posts = automation.build_posts([oid], r.query.get('start'))
        s = automation.summary(posts)
        s['buffer_channels'] = automation.buffer_platforms(posts)
        return J({'ok': True, 'summary': s, 'media_valid_days': automation.MEDIA_DAYS})

    async def order_export_file(r):
        oid, fmt = r.match_info['id'], r.match_info['fmt']
        if fmt not in FMTS:
            return J({'ok': False, 'error': 'Unknown format'}, 404)
        o, err = done_order(oid)
        if err:
            return err
        posts = automation.build_posts([oid], r.query.get('start'))
        if not posts:
            return J({'ok': False, 'error': 'No postable content in this order.'}, 404)
        return file_response(fmt, posts, oid, r.query)

    async def account_export_summary(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        ids = own_done_orders(acc['id'])
        posts = automation.build_posts(ids, r.query.get('start'))
        s = automation.summary(posts); s['orders'] = len(ids); s['buffer_channels'] = automation.buffer_platforms(posts)
        return J({'ok': True, 'summary': s, 'media_valid_days': automation.MEDIA_DAYS})

    async def account_export_file(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        fmt = r.match_info['fmt']
        if fmt not in FMTS:
            return J({'ok': False, 'error': 'Unknown format'}, 404)
        ids = own_done_orders(acc['id'])
        posts = automation.build_posts(ids, r.query.get('start'))
        if not posts:
            return J({'ok': False, 'error': 'No postable content yet (media links last 7 days after an order).'}, 404)
        return file_response(fmt, posts, 'all-orders', r.query)

    def wh_view(acc):
        w = automation.get_webhook(acc['id'])
        return {'ok': True, 'webhook': ({'url': w['url'], 'enabled': bool(w['enabled']), 'secret': w['secret']} if w else None),
                'deliveries': automation.recent_deliveries(acc['id'])}

    async def wh_get(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        d = wh_view(acc)
        return web.json_response(d, headers={'Cache-Control': 'no-store'})

    async def body_json(r):
        try:
            b = await r.json()
            return b if isinstance(b, dict) else {}
        except Exception:
            return {}

    async def wh_set(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        if not origin_ok(r):
            return J({'ok': False, 'error': 'Bad origin.'}, 403)
        b = await body_json(r)
        url = str(b.get('url') or '').strip()
        if not url:
            automation.delete_webhook(acc['id'])
            return web.json_response(wh_view(acc), headers={'Cache-Control': 'no-store'})
        w, err = automation.set_webhook(acc['id'], url, bool(b.get('enabled', True)))
        if err:
            return J({'ok': False, 'error': err}, 400)
        return web.json_response(wh_view(acc), headers={'Cache-Control': 'no-store'})

    async def wh_secret(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        if not origin_ok(r):
            return J({'ok': False, 'error': 'Bad origin.'}, 403)
        if not automation.get_webhook(acc['id']):
            return J({'ok': False, 'error': 'Save a webhook URL first.'}, 400)
        automation.regen_secret(acc['id'])
        return web.json_response(wh_view(acc), headers={'Cache-Control': 'no-store'})

    async def wh_test(r):
        acc = current_account(r)
        if not acc:
            return J({'ok': False, 'error': 'Please sign in.'}, 401)
        if not origin_ok(r):
            return J({'ok': False, 'error': 'Bad origin.'}, 403)
        hits = [t for t in _test_hits.get(acc['id'], []) if time.time() - t < 60]
        if len(hits) >= 5:
            return J({'ok': False, 'error': 'Too many tests. Wait a minute and try again.'}, 429)
        hits.append(time.time()); _test_hits[acc['id']] = hits
        import asyncio
        res, err = await asyncio.get_event_loop().run_in_executor(None, automation.send_test, acc['id'])
        if err:
            return J({'ok': False, 'error': err}, 400)
        d = wh_view(acc); d['test'] = res
        return web.json_response(d, headers={'Cache-Control': 'no-store'})

    async def p_media(r):
        tok, rel = r.match_info['token'], r.match_info['rel']
        if not re.fullmatch(r'[\w]{20,64}', tok) or not re.fullmatch(r'(poster|carousel|video)/[\w./-]{3,80}', rel) or '..' in rel:
            raise web.HTTPNotFound()
        dl = core.db().execute('SELECT * FROM downloads WHERE token=?', (tok,)).fetchone()
        if not dl:
            raise web.HTTPNotFound()
        if core.now() > dl['expires_at']:
            return web.Response(status=410, text='Link expired')
        ok = False
        for row in core.db().execute("SELECT data FROM order_items WHERE order_id=? AND status='done' AND idx>=0", (dl['order_id'],)):
            if rel in json.loads(row['data'] or '{}').get('files', []):
                ok = True; break
        path = os.path.join(core.FILES_DIR, 'orders', dl['order_id'], 'pack', rel)
        if not ok or not os.path.isfile(path):
            raise web.HTTPNotFound()
        ct = mimetypes.guess_type(path)[0] or 'application/octet-stream'
        return web.FileResponse(path, headers={'Content-Type': ct, 'Content-Disposition': 'inline; filename="%s"' % os.path.basename(path),
                                               'Cache-Control': 'public, max-age=3600', 'X-Robots-Tag': 'noindex'})

    async def p_automation(r):
        return web.Response(text=page('automation.html'), content_type='text/html', headers={'Cache-Control': 'no-store'})

    app.router.add_get('/api/shop/order/{id}/export', order_export_summary)
    app.router.add_get('/api/shop/order/{id}/export/{fmt}', order_export_file)
    app.router.add_get('/api/shop/account/export', account_export_summary)
    app.router.add_get('/api/shop/account/export/{fmt}', account_export_file)
    app.router.add_get('/api/shop/automation/webhook', wh_get)
    app.router.add_post('/api/shop/automation/webhook', wh_set)
    app.router.add_post('/api/shop/automation/webhook/secret', wh_secret)
    app.router.add_post('/api/shop/automation/webhook/test', wh_test)
    app.router.add_get('/mulai/m/{token}/{rel:.+}', p_media)
    app.router.add_get('/automation', p_automation)
    app.router.add_get('/mulai/automation', p_automation)
