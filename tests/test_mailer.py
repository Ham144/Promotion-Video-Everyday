import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json
import sys
from pathlib import Path
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mailer


class _Response:
    def __init__(self, payload): self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *_): return None
    def read(self): return json.dumps(self.payload).encode()


class MailerTests(TestCase):
    def test_login_webhook_is_ready_without_smtp(self):
        with mock.patch('mailer.core.secret', side_effect=lambda key, default='': 'https://internal.example/otp' if key == 'RACHEL_OTP_WEBHOOK_URL' else ''):
            self.assertTrue(mailer.login_configured())
            self.assertFalse(mailer.smtp_configured())

    def test_login_webhook_sends_only_email_and_code(self):
        captured = {}
        def send(req, timeout):
            captured['url'], captured['body'], captured['timeout'] = req.full_url, json.loads(req.data), timeout
            return _Response({'ok': True})
        with mock.patch('mailer.core.secret', side_effect=lambda key, default='': 'https://internal.example/otp' if key == 'RACHEL_OTP_WEBHOOK_URL' else ''), \
             mock.patch('mailer.urllib.request.urlopen', side_effect=send):
            self.assertTrue(mailer.send_login_otp('owner@example.com', '123456'))
        self.assertEqual(captured['url'], 'https://internal.example/otp')
        self.assertEqual(captured['body'], {'to': 'owner@example.com', 'code': '123456'})
        self.assertEqual(captured['timeout'], 25)
