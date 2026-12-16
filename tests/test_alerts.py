import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json, os, sqlite3, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import alerts, core

class Row(dict):
    def keys(self): return super().keys()

class Alerts(unittest.TestCase):
    def setUp(self):
        for p in [mock.patch.object(core, 'log', lambda *a, **k: None)]:
            p.start(); self.addCleanup(p.stop)

    def test_failed_text_has_refund_and_details(self):
        o = Row(id='RCH-261031-ABC123', package='video1', package_snapshot=json.dumps({'name': '1 Video'}), amount_idr=49000)
        t = alerts.order_failed_text(o, 'video_render_failed: timeout', {'business_name': 'Toko A'}, 'https://toko.example')
        for s in ('RCH-261031-ABC123', 'Toko A', 'https://toko.example', '1 Video', 'Rp49', 'perlu refund', 'timeout'):
            self.assertIn(s, t)

    def test_send_posts_to_owner_chat_without_leaking_token(self):
        sent = {}
        class R:
            def __enter__(s): return s
            def __exit__(s, *a): pass
            def read(s): return b'{"ok":true}'
        def fake(req, timeout=0):
            sent['url'], sent['data'] = req.full_url, req.data.decode()
            return R()
        with mock.patch.object(core, 'secret', lambda k, d='': 'TOK' if k == 'TELEGRAM_BOT_TOKEN' else d), \
             mock.patch.object(core, 'cfg', lambda: {'alerts': {'telegram_chat_id': '123'}}), \
             mock.patch('urllib.request.urlopen', fake), mock.patch('json.load', lambda r: {'ok': True}):
            self.assertTrue(alerts.send('hello'))
        self.assertIn('/botTOK/sendMessage', sent['url'])
        self.assertIn('chat_id=123', sent['data'])

    def test_send_never_raises(self):
        with mock.patch.object(core, 'secret', lambda k, d='': 'TOK'), \
             mock.patch.object(core, 'cfg', lambda: {'alerts': {'telegram_chat_id': '123'}}), \
             mock.patch('urllib.request.urlopen', side_effect=OSError('net down')):
            self.assertFalse(alerts.send('x'))

    def test_unconfigured_skips(self):
        with mock.patch.object(core, 'secret', lambda k, d='': ''), mock.patch.object(core, 'cfg', lambda: {}):
            self.assertFalse(alerts.send('x'))

    def test_live_config_points_to_owner_chat(self):
        real = json.load(open(os.path.join(core.HERE, 'config.json')))
        self.assertEqual(real['alerts']['telegram_chat_id'], '8293931847')

if __name__ == '__main__':
    unittest.main()
