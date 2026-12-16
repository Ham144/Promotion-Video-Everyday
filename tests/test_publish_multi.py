import os, tempfile, sys, json, unittest
os.environ.setdefault("SHOP_DATA_DIR", tempfile.mkdtemp(prefix="rachel-test-"))
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import core, publish, daily_post
from test_publish import conn, video
assert 'rachel-test-' in core.DB_PATH

ALL = ['instagram', 'linkedin', 'x', 'facebook', 'youtube']


class Multi:
    def __init__(self, res=None):
        self.calls = []
        self.res = res or {'success': True, 'results': {p: {'success': True, 'url': 'https://%s/p' % p} for p in ALL}}
    def upload_reel(self, user, path, caption, key=None, platforms=('instagram',), extra=None):
        self.calls.append(('reel', list(platforms), extra, key)); return self.res
    def upload_carousel(self, user, paths, caption, key=None, platforms=('instagram',), extra=None):
        self.calls.append(('carousel', list(platforms), extra, key)); return self.res


def item(c, platforms=ALL, caption=None, rel='video/video01_bofu.mp4'):
    c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                 VALUES('s','RCH-M',?,?,?,'default',0,'approved',0,0)''', (rel, caption or publish.daily_caption_en('Promo videos from one link'), json.dumps(platforms)))
    return c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]


class T(unittest.TestCase):
    def setUp(self):
        os.environ['AUTOPOST_LIVE'] = '1'; video('RCH-M')

    def tearDown(self):
        os.environ.pop('AUTOPOST_LIVE', None)

    def test_en_caption_english_usd_honest(self):
        cap = publish.daily_caption_en('Promo videos from one link')
        self.assertTrue(publish.honest_caption(cap)[0]); self.assertIn('$4.99', cap)
        for bad in ('Rp', 'QRIS', 'gratis'):
            self.assertNotIn(bad, cap)
        self.assertLessEqual(len(publish.x_text(cap, 'x' * 400)), 280)

    def test_one_call_all_platforms_with_page_and_titles(self):
        c = conn(); i = item(c); f = Multi()
        r = publish.publish(c, i, client=f)
        self.assertEqual(len(f.calls), 1); kind, plats, extra, key = f.calls[0]
        self.assertEqual(plats, ALL); self.assertEqual(extra['facebook_page_id'], '1229109773621459')
        self.assertLessEqual(len(extra['x_title']), 280); self.assertLessEqual(len(extra['youtube_title']), 100)
        self.assertEqual(r['status'], 'published'); self.assertEqual(json.loads(r['post_urls'])['linkedin'], 'https://linkedin/p')
        publish.publish(c, i, client=f); self.assertEqual(len(f.calls), 1)

    def test_partial_failure_recorded_not_retried(self):
        c = conn(); i = item(c)
        res = {'success': True, 'results': {'instagram': {'success': True, 'url': 'u'}, 'x': {'success': False, 'error': 'boom'}}}
        r = publish.publish(c, i, client=Multi(res))
        self.assertEqual(r['status'], 'published'); self.assertIn('x', json.loads(r['error']))

    def test_carousel_drops_youtube_and_x_over_4(self):
        c = conn(); d = os.path.join(core.FILES_DIR, 'orders', 'RCH-M', 'pack', 'car'); os.makedirs(d, exist_ok=True)
        for k in range(5):
            open(os.path.join(d, 'slide%02d.jpg' % k), 'wb').write(b'0' * 6000)
        i = item(c, rel='car'); f = Multi(); publish.publish(c, i, client=f)
        self.assertEqual(f.calls[0][0], 'carousel'); self.assertEqual(f.calls[0][1], ['instagram', 'linkedin', 'facebook'])

    def test_unsupported_platform_blocked(self):
        c = conn(); i = item(c, platforms=['pinterest']); f = Multi()
        with self.assertRaises(publish.PublishError): publish.publish(c, i, client=f)
        self.assertEqual(f.calls, [])

    def test_daily_en_variant(self):
        self.assertEqual(daily_post.PLATFORMS['en'], ALL + ['tiktok'])
        self.assertEqual(daily_post.SNAPSHOT_EN['output_language'], 'en')
        self.assertEqual(daily_post.SNAPSHOT['output_language'], 'id')


if __name__ == '__main__':
    unittest.main()
