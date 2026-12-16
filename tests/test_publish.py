import os, tempfile, sys, json, unittest
os.environ.setdefault("SHOP_DATA_DIR", tempfile.mkdtemp(prefix="rachel-test-"))
os.environ.setdefault("RACHEL_PUBLIC_MEDIA_DIR", tempfile.mkdtemp(prefix="rachel-test-public-"))
os.environ.setdefault("PUBLISH_BACKEND", "upload_post")  # these tests cover the legacy Upload-Post backend
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import sqlite3, core, publish, daily_post
assert 'rachel-test-' in core.DB_PATH


class FakeClient:
    def __init__(self, res=None, exc=None):
        self.calls, self.res, self.exc = [], res or {'success': True, 'results': {'instagram': {'success': True, 'url': 'https://instagram.com/reel/x'}}}, exc
    def upload_carousel(self, user, paths, caption, key=None):
        self.calls.append((user, list(paths), caption, key))
        return self.res
    def upload_reel(self, user, path, caption, key=None):
        self.calls.append((user, path, caption, key))
        if self.exc:
            raise self.exc
        return self.res


def conn():
    c = sqlite3.connect(':memory:', isolation_level=None); c.row_factory = sqlite3.Row; c.executescript(core.SCHEMA)
    c.execute('ALTER TABLE orders ADD COLUMN utm TEXT'); publish.ensure_schema(c); return c


def video(oid):
    d = os.path.join(core.FILES_DIR, 'orders', oid, 'pack', 'video'); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'video01_bofu.mp4'), 'wb').write(b'0' * 20000)
    v0 = os.path.join(core.FILES_DIR, 'orders', oid, 'v0'); os.makedirs(v0, exist_ok=True)
    json.dump({'files': ['video/video01_bofu.mp4'], 'title': 'Konten tanpa ribet'}, open(os.path.join(v0, 'motion_result.json'), 'w'))


def item(c, oid='RCH-X', status='approved', caption=None):
    c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                 VALUES('s',?,?,?,'["instagram"]','default',0,?,0,0)''', (oid, 'video/video01_bofu.mp4', caption or publish.daily_caption('Rachel'), status))
    return c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]


class T(unittest.TestCase):
    def setUp(self):
        os.environ['AUTOPOST_LIVE'] = '1'; video('RCH-X')

    def tearDown(self):
        os.environ.pop('AUTOPOST_LIVE', None)

    def test_caption_honest_and_linked(self):
        cap = publish.daily_caption('Approva', 'Judul')
        self.assertIn('https://rachel.pethalvoid.com/', cap); self.assertTrue(publish.honest_caption(cap)[0])
        self.assertFalse(publish.honest_caption(cap + ' preview gratis')[0])
        self.assertIn('https://rachel.pethalvoid.com/', publish.with_link('Coba: rachel.pethalvoid.com/mulai') + ' ' + publish.with_link('x'))

    def test_caption_no_double_punct(self):
        self.assertTrue(publish.daily_caption('Rachel', 'Mudah!').startswith('Mudah!\n'))
        self.assertTrue(publish.daily_caption('Rachel', 'Judul').startswith('Judul.\n'))
        self.assertIn('Video ini dibuat otomatis oleh Rachel sendiri, dari satu link.', publish.daily_caption('Rachel'))
        self.assertNotIn('untuk Rachel', publish.daily_caption('Rachel'))

    def test_daily_subject_always_rachel(self):
        self.assertEqual(daily_post.settings()['businesses'], ['aDMgKaxBUQvr3Q'])

    def test_publish_happy_path_idempotency_key(self):
        c = conn(); i = item(c); f = FakeClient()
        r = publish.publish(c, i, client=f)
        self.assertEqual(r['status'], 'published'); self.assertEqual(r['post_url'], 'https://instagram.com/reel/x')
        self.assertEqual(f.calls[0][3], 'rachel-autopost-%d' % i)
        publish.publish(c, i, client=f); self.assertEqual(len(f.calls), 1)  # already published: no second upload

    def test_blocked_without_live_or_approval(self):
        c = conn(); i = item(c, status='awaiting_approval'); f = FakeClient()
        with self.assertRaises(publish.PublishError): publish.publish(c, i, client=f)
        os.environ['AUTOPOST_LIVE'] = '0'; j = item(c, oid='RCH-X2')
        with self.assertRaises(publish.PublishError): publish.publish(c, j, client=f)
        self.assertEqual(f.calls, [])

    def test_provider_failure_marks_failed(self):
        c = conn(); i = item(c)
        with self.assertRaises(publish.PublishError):
            publish.publish(c, i, client=FakeClient(res={'success': True, 'results': {'instagram': {'success': False, 'error': 'token'}}}))
        self.assertEqual(c.execute('SELECT status FROM autopost_queue WHERE id=?', (i,)).fetchone()[0], 'publish_failed')


    def test_carousel_folder_publishes_as_carousel(self):
        c = conn(); d = os.path.join(core.FILES_DIR, 'orders', 'RCH-C', 'pack', 'carousel_ig'); os.makedirs(d, exist_ok=True)
        for k in range(3):
            open(os.path.join(d, 'slide%02d.jpg' % k), 'wb').write(b'0' * 9000)
        c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                     VALUES('s','RCH-C','carousel_ig',?,'["instagram"]','default',0,'approved',0,0)''', (publish.daily_caption('Rachel'),))
        i = c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]; f = FakeClient()
        r = publish.publish(c, i, client=f)
        self.assertEqual(r['status'], 'published'); self.assertEqual(len(f.calls[0][1]), 3)
        self.assertTrue(f.calls[0][1][0].endswith('slide00.jpg'))

    def test_carousel_too_few_slides_blocked(self):
        c = conn(); d = os.path.join(core.FILES_DIR, 'orders', 'RCH-C1', 'pack', 'carousel_ig'); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'slide01.jpg'), 'wb').write(b'0' * 9000)
        c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                     VALUES('s','RCH-C1','carousel_ig',?,'["instagram"]','default',0,'approved',0,0)''', (publish.daily_caption('Rachel'),))
        i = c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]; f = FakeClient()
        with self.assertRaises(publish.PublishError): publish.publish(c, i, client=f)
        self.assertEqual(f.calls, [])


class Daily(unittest.TestCase):
    def setUp(self):
        self.c = conn()
        self.c.execute("INSERT INTO customers(id,email,created_at) VALUES('c1','o@example.com',0)")
        for b in daily_post.DEFAULT_BUSINESSES:
            self.c.execute("INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,0,0)",
                           (b, 'c1', 'https://x', 'x', json.dumps({'profile': {'business_name': 'Biz ' + b}}), '[]'))
        self.alerts = []

    def alert(self, text, ref=None):
        self.alerts.append(text)

    def finish(self, status='done', **_):
        o = self.c.execute("SELECT id FROM orders WHERE pay_ref LIKE 'daily-autopost:%'").fetchone()
        video(o['id']); self.c.execute('UPDATE orders SET status=?, error=? WHERE id=?', (status, 'boom' if status == 'failed' else None, o['id']))

    def test_dry_run_internal_order_and_queue_no_publish(self):
        f = FakeClient()
        r = daily_post.run(self.c, do_publish=False, day='2026-11-02', sleep=lambda s: self.finish(), client=f, alert=self.alert)
        self.assertTrue(r['ok']); self.assertFalse(r['published']); self.assertEqual(f.calls, [])
        o = self.c.execute('SELECT * FROM orders WHERE id=?', (r['order_id'],)).fetchone()
        self.assertEqual((o['kind'], o['amount_idr'], o['pay_provider']), ('internal_demo', 0, 'internal'))
        q = self.c.execute('SELECT * FROM autopost_queue WHERE id=?', (r['item_id'],)).fetchone()
        self.assertEqual(q['status'], 'awaiting_approval'); self.assertIn('https://rachel.pethalvoid.com/', q['caption'])
        r2 = daily_post.run(self.c, day='2026-11-02', sleep=lambda s: None, client=f, alert=self.alert)
        self.assertEqual(r2['order_id'], r['order_id'])  # idempotent per day
        self.assertEqual(self.alerts, [])

    def test_publish_cycle_alerts_ok(self):
        os.environ['AUTOPOST_LIVE'] = '1'
        try:
            r = daily_post.run(self.c, do_publish=True, day='2026-11-03', sleep=lambda s: self.finish(), client=FakeClient(), alert=self.alert)
        finally:
            os.environ.pop('AUTOPOST_LIVE', None)
        self.assertTrue(r['published']); self.assertIn('OK', self.alerts[0])

    def test_failed_order_alerts_owner(self):
        r = daily_post.run(self.c, do_publish=True, day='2026-11-04', sleep=lambda s: self.finish('failed'), client=FakeClient(), alert=self.alert)
        self.assertFalse(r['ok']); self.assertEqual(r['stage'], 'render'); self.assertIn('GAGAL', self.alerts[0])

    def test_publish_without_live_alerts(self):
        r = daily_post.run(self.c, do_publish=True, day='2026-11-05', sleep=lambda s: self.finish(), client=FakeClient(), alert=self.alert)
        self.assertFalse(r['ok']); self.assertEqual(r['stage'], 'publish')

    def test_not_in_owner_bypass_cap(self):
        daily_post.ensure_order(self.c, '2026-11-06', self.c.execute('SELECT * FROM businesses').fetchone())
        n = self.c.execute("SELECT COUNT(*) FROM orders WHERE kind='internal_demo' AND pay_ref LIKE 'owner-bypass:%'").fetchone()[0]
        self.assertEqual(n, 0)


if __name__ == '__main__':
    unittest.main()
