import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""27 Nov 2026 (owner): the free preview is ONE video storyboard (Rachel is video-first), and the paid video follows it."""
import asyncio, json, os, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import core, app, gen, design, script_mode, payments
assert 'rachel-test-' in core.DB_PATH, core.DB_PATH
from PIL import Image

SB = {'scenes': [{'role': 'hook', 'text': 'Promo videos without *filming*', 'vo': 'Need a promo video but no time to film?', 'visual': 'phone showing a video'},
                  {'role': 'problem', 'text': 'No time to *film*', 'vo': 'Filming and editing eat your whole weekend.', 'visual': 'clock spinning'},
                  {'role': 'solution', 'text': 'One link, one *video*', 'vo': 'Rachel turns your website into a promo video, UMKM style.', 'visual': 'link becomes video'},
                  {'role': 'proof', 'text': 'From *$4.99*', 'vo': 'One clean motion-graphics video from 4.99 dollars.', 'visual': 'price tag'},
                  {'role': 'cta', 'text': 'Try it *free*', 'vo': 'Start at rachel.pethalvoid.com today.', 'visual': 'end card'}]}


class Storyboard(unittest.TestCase):
    def test_storyboard_frames_and_script(self):
        seen = []
        orig = core.llm
        def fake(model, msgs, kind, ref, **kw):
            seen.append(msgs); return SB, {'cost': 0.001}
        core.llm = fake
        d = _tf.mkdtemp(prefix='rachel-test-sb-')
        ph = os.path.join(d, 'p.jpg'); Image.new('RGB', (800, 800), (120, 160, 90)).save(ph)
        orig_w = gen.bg_text_words; gen.bg_text_words = lambda p: 0
        try:
            items, sb, cost = gen.make_storyboard('sbtest', {'profile': {'business_name': 'Rachel', 'content_language': 'id', 'cta_contact': 'Order via WhatsApp 083189414317'}, 'images': [ph], 'source_url': 'https://rachel.pethalvoid.com/'}, os.path.join(d, 'out'))
        finally:
            core.llm = orig; gen.bg_text_words = orig_w
        sysm = seen[0][0]['content']
        self.assertIn('storyboard', sysm); self.assertIn('ENGLISH ONLY', sysm); self.assertIn('MAIN offer', sysm); self.assertIn('2 problem', sysm)
        self.assertIn('rachel.pethalvoid.com', sysm); self.assertIn('rachel.pethalvoid.com (website)', seen[0][1]['content'])
        self.assertNotIn('0831', seen[0][1]['content'])
        self.assertEqual(len(items), 5); self.assertEqual([x['role'] for x in items], ['hook', 'problem', 'solution', 'proof', 'cta'])
        self.assertEqual([x['scene'] for x in items], [1, 2, 3, 4, 5])
        self.assertNotIn('UMKM', json.dumps(items))
        for x in items:
            im = Image.open(os.path.join(d, 'out', x['image'])); self.assertEqual(im.size, (720, 1280))
            self.assertRegex(x['image'], r'^preview-\d\.jpg$')
        self.assertEqual(sb['mode'], 'storyboard'); self.assertEqual(len(sb['scenes']), 5)
        self.assertEqual(sb['scenes'][0]['text'], 'Promo videos without filming')
        self.assertTrue(script_mode.verbatim_ok(sb)); self.assertIsNotNone(script_mode.loads(script_mode.dumps(sb)))
        self.assertAlmostEqual(cost, 0.001)

    def test_text_heavy_photos_never_used(self):
        used = []
        orig = (core.llm, gen.bg_text_words, design.storyboard_frame)
        core.llm = lambda *a, **k: (SB, {'cost': 0})
        gen.bg_text_words = lambda p: 40
        design.storyboard_frame = lambda bg, *a, **k: used.append(bg)
        d = _tf.mkdtemp(prefix='rachel-test-sb-')
        ph = os.path.join(d, 'p.jpg'); Image.new('RGB', (800, 800), (200, 200, 200)).save(ph)
        try:
            gen.make_storyboard('sbtxt', {'profile': {'business_name': 'X'}, 'images': [ph]}, os.path.join(d, 'o'))
        finally:
            core.llm, gen.bg_text_words, design.storyboard_frame = orig
        self.assertEqual(used, [None] * 5)

    def test_profile_grounding_drops_stale_phone_and_rp(self):
        import autofill
        ex = {'url': 'https://shop.example.com/', 'alltext': 'Videos from $4.99. Contact us online.', 'anchors': []}
        p = autofill.ground_profile({'cta_contact': 'Order via WhatsApp 083189414317', 'products_services': 'Video Rp4.99; Poster Rp0.99'}, ex)
        self.assertEqual(p['cta_contact'], 'shop.example.com')
        self.assertEqual(p['products_services'], 'Video $4.99; Poster $0.99')
        ex2 = {'url': 'https://warung.example', 'alltext': 'Nasi Rp25.000. WA 0812-3456-7890', 'anchors': []}
        p2 = autofill.ground_profile({'cta_contact': 'WhatsApp 0812-3456-7890', 'products_services': 'Nasi Rp25.000'}, ex2)
        self.assertEqual(p2['cta_contact'], 'warung.example'); self.assertEqual(p2['contact_other'], 'WhatsApp 0812-3456-7890'); self.assertEqual(p2['products_services'], 'Nasi Rp25.000')
        p3 = autofill.ground_profile({'products_services': 'Oak Latte Rp...; Butter Croissant Rp...'}, ex)
        self.assertEqual(p3['products_services'], 'Oak Latte; Butter Croissant')
        self.assertGreaterEqual(autofill.AF_VERSION, 5)

    def test_too_few_scenes_fails_honestly(self):
        orig = core.llm; core.llm = lambda *a, **k: ({'hook': {'text': 'x'}}, {'cost': 0})
        try:
            with self.assertRaises(RuntimeError):
                gen.make_storyboard('sbbad', {'profile': {'business_name': 'X'}, 'images': []}, _tf.mkdtemp(prefix='rachel-test-sb-'))
        finally:
            core.llm = orig


class Req:
    def __init__(self, body):
        self._b = body; self.cookies = {}; self.headers = {}; self.content_length = 10; self.remote = '127.0.0.1'
    async def json(self):
        return self._b


class OrderFollowsStoryboard(unittest.TestCase):
    def setUp(self):
        core.init_db()
        self.orig = (app.captcha_ok, core.checkout_available, payments.Dodo._req, app.autofill._bot)
        app.captcha_ok = lambda *a: (True, ''); core.checkout_available = lambda: True
        self.env = {k: os.environ.get(k) for k in ('PAYMENT_MODE', 'DODO_ENABLED', 'DODO_PAYMENTS_API_KEY', 'DODO_PRODUCT_ID', 'DODO_LIVE')}
        os.environ.update({'PAYMENT_MODE': 'mock', 'DODO_ENABLED': '1', 'DODO_PAYMENTS_API_KEY': 'x', 'DODO_PRODUCT_ID': 'pdt_test', 'DODO_LIVE': '0'})
        payments.Dodo._req = lambda slf, m, p, body=None: {'session_id': 'cks', 'checkout_url': 'https://test.checkout.dodopayments.com/x'}
        class Bot:
            _AFError = Exception
            def _af_is_ig_input(self, u): return False
            def _af_check_url(self, u): return True
        app.autofill._bot = lambda: Bot()

    def tearDown(self):
        app.captcha_ok, core.checkout_available, payments.Dodo._req, app.autofill._bot = self.orig
        for k, v in self.env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def test_link_order_with_storyboard_ref_carries_storyboard(self):
        sb = {'v': 1, 'mode': 'storyboard', 'lang': 'en', 'script_lang': 'en', 'photos': [], 'text': 'Scene 1: a. Text: Hi. VO: Hello.',
              'scenes': [{'visual': 'a', 'text': 'Hi', 'vo': 'Hello'}, {'visual': 'b', 'text': 'Bye', 'vo': 'Bye now'}]}
        core.db().execute("INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at,script) VALUES('sbref01','a@b.co','h','d','https://x.com','done',1,1,?)", (json.dumps(sb),))
        body = {'url': 'https://x.com', 'email': 'pethalvoid+sbtest@gmail.com', 'captcha_id': 'x', 'captcha_answer': '1', 'selection': {'poster': 0, 'carousel': 0, 'shorts': ['tofu']},
                'pay_method': 'card', 'script_ref': 'sbref01', 'input_mode': 'link', 'script': ''}
        d = json.loads(asyncio.run(app.api_order_create(Req(body))).text)
        self.assertTrue(d['ok'], d)
        o = core.db().execute('SELECT script, package_snapshot FROM orders WHERE id=?', (d['order_id'],)).fetchone()
        self.assertEqual(script_mode.loads(o['script'])['mode'], 'storyboard')
        self.assertEqual(json.loads(o['package_snapshot'])['usd_cents'], 499)

    def test_preview_get_reports_storyboard_not_script(self):
        sb = {'v': 1, 'mode': 'storyboard', 'text': 'Scene 1: a', 'scenes': [{'visual': 'a', 'text': 'Hi', 'vo': 'Hello'}], 'photos': []}
        items = {'items': [{'scene': 1, 'role': 'hook', 'headline': 'Hi', 'vo': 'Hello', 'image': 'preview-1.jpg'}], 'profile': {'business_name': 'X'}}
        core.db().execute("INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at,script,items) VALUES('sbget01','a@b.co','h','d','https://x.com','done',1,1,?,?)", (json.dumps(sb), json.dumps(items)))
        r = type('R', (), {'match_info': {'id': 'sbget01'}})()
        d = json.loads(asyncio.run(app.api_preview_get(r)).text)
        self.assertEqual(d['storyboard']['scenes'], 1); self.assertNotIn('script', d)


if __name__ == '__main__':
    unittest.main()
