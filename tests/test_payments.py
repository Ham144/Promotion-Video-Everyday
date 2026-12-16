import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import hashlib
import hmac
import json
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import payments


class PaymentReadinessTests(unittest.TestCase):
    def setUp(self):
        self.original = payments.core.secret
    def tearDown(self):
        payments.core.secret = self.original
    def test_ashari_requires_key_and_webhook_secret(self):
        values = {'PAYMENT_MODE': 'ashari', 'ASHARI_API_KEY': 'paysk_test', 'ASHARI_WEBHOOK_SECRET': 'whsec_test'}
        payments.core.secret = lambda name, default='': values.get(name, default)
        state = payments.readiness()
        self.assertTrue(state['live_checkout_ready'])
        self.assertNotIn('paysk_test', str(state))
    def test_midtrans_fallback_requires_production(self):
        values = {'PAYMENT_MODE': 'midtrans', 'MIDTRANS_SERVER_KEY': 'server-key', 'MIDTRANS_IS_PRODUCTION': 'true'}
        payments.core.secret = lambda name, default='': values.get(name, default)
        self.assertTrue(payments.readiness()['live_checkout_ready'])


class AshariTests(unittest.TestCase):
    def setUp(self):
        self.original = payments.core.secret
        values = {'ASHARI_API_KEY': 'paysk_test', 'ASHARI_WEBHOOK_SECRET': 'whsec_test'}
        payments.core.secret = lambda name, default='': values.get(name, default)
    def tearDown(self):
        payments.core.secret = self.original
    def test_webhook_signature_and_fields(self):
        body = {'id': 'evt_1', 'type': 'charge.succeeded', 'data': {
            'id': '0123456789abcdef01234567', 'reference': 'RCH-261025-ABC123',
            'status': 'succeeded', 'amount': 49000}}
        raw = json.dumps(body, separators=(',', ':')).encode()
        signature = 'sha256=' + hmac.new(b'whsec_test', raw, hashlib.sha256).hexdigest()
        provider = payments.Ashari()
        self.assertEqual(provider.verify_notification(body, {'X-Payments-Signature': signature}, raw), (True, 'signature'))
        self.assertEqual(provider.notification_order_id(body), 'RCH-261025-ABC123')
        self.assertEqual(provider.notification_status(body), 'succeeded')
        self.assertEqual(payments.classify('succeeded'), 'paid')


if __name__ == '__main__':
    unittest.main()
