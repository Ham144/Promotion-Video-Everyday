"""n8n backend for publish.py: no network, no secrets (fake bridge)."""
import os, tempfile, sys, json, unittest
os.environ.setdefault("SHOP_DATA_DIR", tempfile.mkdtemp(prefix="rachel-test-"))
os.environ.setdefault("RACHEL_PUBLIC_MEDIA_DIR", tempfile.mkdtemp(prefix="rachel-test-public-"))
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import core, publish, n8n_publish
from test_publish import conn, video
assert 'rachel-test-' in core.DB_PATH and 'rachel-test-' in publish.PUBLIC_MEDIA_DIR

ALL = ['instagram', 'linkedin', 'x', 'facebook', 'youtube', 'tiktok']
CFG = {'security': {'webhook_api_key': 'k' * 64}, 'publishing': {'auto_post_enabled': True},
       'platforms': {'instagram': {'enabled': True, 'formats': ['reels']}, 'facebook': {'enabled': True, 'formats': ['reels']},
                     'linkedin': {'enabled': True, 'formats': ['video']}, 'youtube': {'enabled': True, 'formats': ['shorts']}},
       'instagram': {'ig_user_id': '1', 'token_expires_at': 'never'}, 'facebook': {'page_id': '1229109773621459'},
       'tts': {'provider': 'elevenlabs'}, 'content': {'short_video': {'music': True}}}
DONE = {'instagram': {'media_id': 'm1', 'permalink': 'https://www.instagram.com/reel/A/'}, 'facebook_reel': {'video_id': 'f1'},
        'linkedin': {'post_id': 'urn:li:share:1'}, 'youtube': {'video_id': 'y1', 'url': 'https://youtube.com/shorts/y1'}}


class Bridge:
    def __init__(self, cfg=CFG, state='published', approval=DONE, head=True):
        self.c, self.state, self.approval, self.head = json.loads(json.dumps(cfg)), state, approval, head
        self.pkgs, self.sent, self.x, self.tt = {}, [], [], []
    def cfg(self): return self.c
    def flags(self, d): return {'voiceover': True, 'music': True, 'seconds': 30}
    def public_video(self, item_id, path, copy=True): return publish.PUBLIC_MEDIA_URL + 'item%s.mp4' % item_id, None
    def head_ok(self, url, size): return self.head, 'HTTP 200 video/mp4'
    def find(self, item_id): return self.pkgs.get(item_id)
    def ensure(self, item_id, pkg):
        if item_id in self.pkgs: return self.pkgs[item_id], False
        self.pkgs[item_id] = {'id': 500 + item_id, 'status': 'approved', 'package': json.loads(json.dumps(pkg))}; return self.pkgs[item_id], True
    def mark(self, pid, patch):
        for p in self.pkgs.values():
            if p['id'] == pid: p['package']['approval'].update(patch)
    def dispatch(self, pid, key):
        assert key == 'k' * 64; self.sent.append(pid); self.mark(pid, {'dispatched_at': 'now'})
    def wait(self, pid, platforms):
        if self.state == 'blocked': return 'blocked', {}, ['auto_post=false']
        return self.state, n8n_publish.results({'approval': self.approval}, platforms), []
    def x_ready(self): return True
    def tiktok_ready(self): return True
    def post_x(self, item_id, url, text): self.x.append((url, text)); return 'buffer:x1'
    def post_tiktok(self, item_id, path, caption): self.tt.append(path); return 'zernio:t1:published'


def item(c, platforms=ALL, status='approved', caption=None):
    c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                 VALUES('owner-daily-ig','RCH-N','video/video01_bofu.mp4',?,?,'default',0,?,0,0)''',
              (caption or publish.daily_caption_en('Promo video in minutes, no filming!'), json.dumps(platforms), status))
    return c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]


class N8n(unittest.TestCase):
    def setUp(self):
        os.environ['AUTOPOST_LIVE'] = '1'; os.environ['PUBLISH_BACKEND'] = 'n8n'; video('RCH-N')
    def tearDown(self):
        os.environ.pop('AUTOPOST_LIVE', None); os.environ['PUBLISH_BACKEND'] = 'upload_post'

    def test_default_backend_is_n8n(self):
        os.environ.pop('PUBLISH_BACKEND'); self.assertEqual(publish.backend(), 'n8n')

    def test_happy_path_one_dispatch_all_platforms(self):
        c = conn(); i = item(c); b = Bridge()
        r = publish.publish(c, i, bridge=b)
        self.assertEqual(r['status'], 'published'); self.assertEqual(b.sent, [500 + i])
        pkg = b.pkgs[i]['package']
        self.assertEqual(pkg['enabled_formats'], ['ig_reels', 'li_video', 'fb_reels', 'yt_shorts'])
        self.assertEqual(pkg['content_format'], 'video'); self.assertTrue(pkg['media_outputs']['video_url'].startswith('https://rachel.pethalvoid.com/'))
        self.assertIn('https://rachel.pethalvoid.com/mulai', pkg['captions']['instagram']); self.assertIn('#Shorts', pkg['captions']['youtube_title'])
        urls = json.loads(r['post_urls'])
        self.assertEqual(urls['instagram'], 'https://www.instagram.com/reel/A/'); self.assertEqual(urls['x'], 'buffer:x1'); self.assertEqual(urls['tiktok'], 'zernio:t1:published')
        self.assertLessEqual(len(b.x[0][1]), 280); self.assertIsNone(r['error'])
        publish.publish(c, i, bridge=b); self.assertEqual(b.sent, [500 + i]); self.assertEqual(len(b.x), 1)  # published: nothing re-sent

    def test_retry_never_resends_dispatched_package_or_x(self):
        c = conn(); i = item(c); b = Bridge(state='timeout', approval={'instagram': DONE['instagram']})
        r = publish.publish(c, i, bridge=b)
        self.assertIn('linkedin', json.loads(r['error']))
        c.execute("UPDATE autopost_queue SET status='publish_failed' WHERE id=?", (i,))
        b.approval = DONE; b.state = 'published'
        r = publish.publish(c, i, bridge=b)
        self.assertEqual(b.sent, [500 + i]); self.assertEqual(len(b.x), 1); self.assertEqual(len(b.tt), 1)
        self.assertEqual(json.loads(r['post_urls'])['youtube'], 'https://youtube.com/shorts/y1')

    def test_gate_blocks_before_sending(self):
        for cfg_patch, word in ((('publishing', {'auto_post_enabled': False}), 'auto_post_enabled'),
                                (('instagram', {'ig_user_id': '1', 'token_expires_at': '2020-01-01'}), 'token expired'),
                                (('platforms', dict(CFG['platforms'], linkedin={'enabled': True, 'formats': ['single']})), 'format video')):
            c = conn(); i = item(c); cfg = dict(CFG); cfg[cfg_patch[0]] = cfg_patch[1]; b = Bridge(cfg=cfg)
            with self.assertRaises(publish.PublishError) as e: publish.publish(c, i, bridge=b)
            self.assertIn(word, str(e.exception)); self.assertEqual(b.sent, []); self.assertEqual(b.x, [])
            self.assertEqual(c.execute('SELECT status FROM autopost_queue WHERE id=?', (i,)).fetchone()[0], 'publish_failed')

    def test_public_url_must_be_fetchable(self):
        c = conn(); i = item(c); b = Bridge(head=False)
        with self.assertRaises(publish.PublishError): publish.publish(c, i, bridge=b)
        self.assertEqual(b.sent, [])

    def test_n8n_blocked_no_x_or_tiktok(self):
        c = conn(); i = item(c); b = Bridge(state='blocked')
        with self.assertRaises(publish.PublishError): publish.publish(c, i, bridge=b)
        self.assertEqual((b.x, b.tt), ([], []))

    def test_guards_kept(self):
        c = conn(); i = item(c, status='awaiting_approval'); b = Bridge()
        with self.assertRaises(publish.PublishError): publish.publish(c, i, bridge=b)
        c2 = conn(); j = item(c2, caption='Free preview! https://rachel.pethalvoid.com/mulai')
        with self.assertRaises(publish.PublishError): publish.publish(c2, j, bridge=b)
        os.environ['AUTOPOST_LIVE'] = '0'; c3 = conn(); k = item(c3)
        with self.assertRaises(publish.PublishError): publish.publish(c3, k, bridge=b)
        self.assertEqual(b.sent, [])

    def test_check_is_dry(self):
        c = conn(); i = item(c, status='awaiting_approval'); b = Bridge()
        r = publish.check(c, i, bridge=b)
        self.assertTrue(r['gate_pass']); self.assertEqual(b.sent, []); self.assertEqual(b.pkgs, {}); self.assertEqual(b.x, [])
        self.assertEqual(c.execute('SELECT status FROM autopost_queue WHERE id=?', (i,)).fetchone()[0], 'awaiting_approval')

    def test_carousel_not_sent_to_upload_post(self):
        c = conn(); d = os.path.join(core.FILES_DIR, 'orders', 'RCH-N', 'pack', 'car'); os.makedirs(d, exist_ok=True)
        for k in range(3): open(os.path.join(d, 'slide%02d.jpg' % k), 'wb').write(b'0' * 6000)
        c.execute('''INSERT INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,scheduled_at,status,created_at,updated_at)
                     VALUES('s','RCH-N','car',?,'["instagram"]','default',0,'approved',0,0)''', (publish.daily_caption_en('x'),))
        i = c.execute('SELECT max(id) FROM autopost_queue').fetchone()[0]; b = Bridge()
        with self.assertRaises(publish.PublishError): publish.publish(c, i, bridge=b)
        self.assertEqual(b.sent, [])

    def test_python_gate_matches_live_shape(self):
        pkg = n8n_publish.build_package(1, publish.daily_caption_en('T'), 'T', 'https://rachel.pethalvoid.com/mulai/demo/autopost/item1.mp4',
                                        ['instagram', 'facebook', 'linkedin', 'youtube'], {'voiceover': True, 'music': True})
        self.assertEqual(n8n_publish.blockers(CFG, pkg), [])
        self.assertIn('voiceover flag not true', n8n_publish.blockers(CFG, dict(pkg, media_outputs=dict(pkg['media_outputs'], voiceover=False))))


if __name__ == '__main__':
    unittest.main()
