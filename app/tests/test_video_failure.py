import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""Paid video must never silently become an ffmpeg slideshow: retry Remotion once, then fail honestly."""
import json, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, gen, app

ORDER = {'id': 'RCH-261031-TESTVID1', 'is_test': 1}

class VideoFailure(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(json.dumps(core.cfg()))
        self.cfg['video']['engine'] = 'remotion'
        self.cfg['video'].pop('ffmpeg_fallback', None)
        p = [mock.patch.object(core, 'cfg', lambda: self.cfg), mock.patch.object(core, 'log', lambda *a, **k: None),
             mock.patch.object(gen, '_sleep', lambda s: None), mock.patch.object(gen, 'renderer_healthy', lambda timeout=5: True)]
        for x in p:
            x.start(); self.addCleanup(x.stop)

    def run_short(self):
        return gen.do_short(ORDER, {}, {}, 0, 1, 'bofu', {}, {})

    def test_retry_once_then_success(self):
        calls = []
        def flaky(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError('renderer timeout')
            return {'engine': 'remotion', 'files': ['video/v.mp4']}
        with mock.patch.object(gen.motion, 'render_short', flaky), mock.patch.object(gen, 'do_short_legacy') as legacy:
            self.assertEqual(self.run_short()['engine'], 'remotion')
            legacy.assert_not_called()
        self.assertEqual(len(calls), 2)

    def test_two_failures_raise_and_never_slideshow(self):
        with mock.patch.object(gen.motion, 'render_short', side_effect=RuntimeError('boom')) as rs, \
             mock.patch.object(gen, 'do_short_legacy') as legacy:
            with self.assertRaises(gen.VideoRenderFailed) as cm:
                self.run_short()
            legacy.assert_not_called()
        self.assertEqual(rs.call_count, 2)
        self.assertTrue(str(cm.exception).startswith('video_render_failed'))

    def test_flag_on_allows_legacy(self):
        self.cfg['video']['ffmpeg_fallback'] = True
        with mock.patch.object(gen.motion, 'render_short', side_effect=RuntimeError('boom')), \
             mock.patch.object(gen, 'do_short_legacy', return_value={'files': ['x.mp4']}) as legacy:
            self.assertEqual(self.run_short()['engine'], 'ffmpeg')
            legacy.assert_called_once()

    def test_budget_wait_not_retried(self):
        with mock.patch.object(gen.motion, 'render_short', side_effect=gen.BudgetWait('saldo')) as rs:
            with self.assertRaises(gen.BudgetWait):
                self.run_short()
        self.assertEqual(rs.call_count, 1)

    def test_default_config_flag_is_off(self):
        real = json.load(open(os.path.join(core.HERE, 'config.json')))
        self.assertIs(real['video'].get('ffmpeg_fallback'), False)

    def test_customer_message(self):
        o = {'id': 'RCH-261031-TESTVID1', 'error': 'video_render_failed: boom'}
        msg = app.failed_message(o, False)
        self.assertIn('the video could not be created and your payment will be refunded', msg)
        self.assertIn('wa.me/6200000000000', msg)
        self.assertIn(o['id'], msg)
        self.assertNotIn('boom', msg)
        self.assertEqual(app.failed_message({'id': 'x', 'error': 'other'}, False), 'Your content could not be created. Check the order status in your account.')

if __name__ == '__main__':
    unittest.main()
