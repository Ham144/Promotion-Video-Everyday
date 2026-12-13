import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""Regression (31 Okt 2026): the worker passes sqlite3.Row orders (no .get) into gen/motion/alerts code paths."""
import json, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, gen, motion, alerts, worker

def make_order_row():
    core.init_db()
    db = core.db()
    assert "rachel-test-" in core.DB_PATH or "-test-" in core.DB_PATH
    prof = {'profile': {'business_name': 'Approva AI', 'handle': '@approva'}, 'images': []}
    db.execute('INSERT OR REPLACE INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
               ('BROW1', 'CROW1', 'https://approva-ai.example/', 'web:approva-ai.example', json.dumps(prof), '[]', core.now(), core.now()))
    db.execute('INSERT OR REPLACE INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,tts_provider,pay_provider,is_test,created_at,updated_at) '
               'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', ('RCH-261031-ROWTEST1', 'CROW1', 'BROW1', 'internal_demo', 'custom', json.dumps({'name': '1 Video'}),
                                                    0, 'generating', 'elevenlabs', 'internal', 0, core.now(), core.now()))
    row = db.execute('SELECT * FROM orders WHERE id=?', ('RCH-261031-ROWTEST1',)).fetchone()
    assert not hasattr(row, 'get')  # a real sqlite3.Row, like the worker passes
    return row

class RowOrders(unittest.TestCase):
    def setUp(self):
        self.row = make_order_row()
        for p in [mock.patch.object(core, 'log', lambda *a, **k: None)]:
            p.start(); self.addCleanup(p.stop)

    def test_do_short_with_row_fails_honestly(self):
        cfg = dict(core.cfg()); cfg['video'] = dict(cfg['video'], engine='remotion', ffmpeg_fallback=False)
        with mock.patch.object(core, 'cfg', lambda: cfg), \
             mock.patch.object(motion, 'render_short', side_effect=RuntimeError('renderer down')), \
             mock.patch.object(gen, 'wait_for_renderer', lambda *a, **k: True):
            with self.assertRaises(gen.VideoRenderFailed):
                gen.do_short(self.row, {'profile': {}}, {'wd': '/tmp', 'pack': '/tmp'}, 0, 1, 'bofu', {}, {})

    def test_motion_row_accessors(self):
        self.assertEqual(motion.brand_key(self.row, {'profile': {}}), 'web:approva-ai.example')
        self.assertIsInstance(gen.models_for(self.row), dict)

    def test_alert_text_and_worker_alert_with_row(self):
        sent = []
        with mock.patch.object(alerts, 'send', lambda text, ref=None: sent.append(text) or True):
            worker.alert_failed(self.row, gen.VideoRenderFailed('video_render_failed: renderer down'))
        self.assertEqual(len(sent), 1)
        self.assertIn('Brand: Approva AI', sent[0])
        self.assertIn('RCH-261031-ROWTEST1', sent[0])
        self.assertIn('perlu refund', sent[0])

    def test_alert_brand_falls_back_to_link_host(self):
        t = alerts.order_failed_text(self.row, 'x', {}, 'https://approva-ai.example/')
        self.assertIn('Brand: approva-ai.example', t)

if __name__ == '__main__':
    unittest.main()
