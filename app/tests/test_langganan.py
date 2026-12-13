import os, tempfile, shutil, sys, asyncio, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
T = tempfile.mkdtemp(prefix="rachel-test-"); os.environ["SHOP_DATA_DIR"] = T  # temp DB copy only
if (ROOT/'data/shop.db').exists(): shutil.copy(ROOT/'data/shop.db', T + '/shop.db')
import core, payments
assert 'rachel-test-' in core.DB_PATH  # never the live DB
class Fake:
    name = 'ashari'
    def create_qr(self, ref, amt, exp, **k): return {'pay_ref': 'ch_' + ref, 'qr_string': '00020101021226QRTEST', 'qr_url': None}
import app
from aiohttp.test_utils import TestClient, TestServer
async def run(flag):
    os.environ['SUBSCRIPTIONS_ENABLED'] = flag
    orig = payments.provider; payments.provider = lambda n=None: Fake()
    try:
        return await _run(flag)
    finally:
        payments.provider = orig; os.environ.pop('SUBSCRIPTIONS_ENABLED', None)
async def _run(flag):
    async with TestClient(TestServer(app.make_app())) as c:
        out = {}
        for u in ('/', '/mulai', '/langganan', '/api/shop/langganan/plans'):
            out[u] = (await c.get(u)).status
        r = await c.post('/api/shop/langganan/start', json={'email': 'tester@example.com', 'business_url': 'https://example.com', 'plan_id': ''})
        out['start'] = r.status; d = await r.json() if r.status == 200 else {}
        if d.get('ok'):
            out['qr'] = (await c.get('/api/shop/langganan/qr/%s.svg' % d['reference'])).status
            out['status'] = await (await c.get('/api/shop/langganan/status/' + d['reference'])).json()
            out['bad_email'] = (await c.post('/api/shop/langganan/start', json={'email': 'x', 'business_url': 'https://a.co'})).status
        return out
class T_(unittest.TestCase):
    def test_off(self):
        o = asyncio.run(run('0')); self.assertEqual((o['/'], o['/mulai']), (200, 200))
        self.assertEqual((o['/langganan'], o['/api/shop/langganan/plans'], o['start']), (404, 404, 404))
    def test_on(self):
        o = asyncio.run(run('1')); print(o)
        self.assertEqual((o['/langganan'], o['start'], o['qr'], o['bad_email']), (200, 200, 200, 400))
        self.assertEqual(o['status']['charge_status'], 'pending')
        self.assertEqual(core.db().execute("SELECT COUNT(*) FROM orders WHERE id LIKE 'SUB-%'").fetchone()[0], 0)
if __name__ == '__main__': unittest.main()
