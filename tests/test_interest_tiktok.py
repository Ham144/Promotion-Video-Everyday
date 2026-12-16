import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import publish

class TikTokZernioTest(unittest.TestCase):
    def test_zernio_video_copies_and_posts_once(self):
        calls = []
        d = tempfile.mkdtemp(); src = os.path.join(d, 'v.mp4'); open(src, 'wb').write(b'x' * 20000)
        old = publish.PUBLIC_MEDIA_DIR; publish.PUBLIC_MEDIA_DIR = os.path.join(d, 'pub')
        try:
            r = publish.zernio_video(99, src, 'cap', 'tiktok', poster=lambda k, u, c, platforms: calls.append((k, u, platforms)) or {'id': 'z1', 'status': 'published'})
        finally:
            publish.PUBLIC_MEDIA_DIR = old
        self.assertEqual(r, 'zernio:z1:published')
        self.assertEqual(calls, [('video', [publish.PUBLIC_MEDIA_URL + 'item99.mp4'], ('tiktok',))])

    def test_zernio_failure_never_raises(self):
        def boom(*a, **k): raise RuntimeError('nope')
        self.assertTrue(publish.zernio_video(1, '/nonexistent.mp4', 'c', 'tiktok', poster=boom).startswith('error:'))

    def test_tiktok_supported(self):
        self.assertIn('tiktok', publish.SUPPORTED)
        self.assertIn('tiktok', publish.ZERNIO_ONLY)
