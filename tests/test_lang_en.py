import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""27 Nov 2026 (owner, 'fatal'): English page produced Indonesian previews ('TIPS PROMOSI / Bikin Video Promosi tanpa ribet') over
screenshot backgrounds with big site text. The shop is now English-only: every output is English and text-heavy photos never sit
raw behind the overlay headline. Old Indonesian URLs 301 to the English pages."""
import asyncio, json, os, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import core, app, gen, motion, design, script_mode, autofill, accounts
assert 'rachel-test-' in core.DB_PATH, core.DB_PATH
from PIL import Image, ImageDraw, ImageFont, ImageStat


def run(c):
    return asyncio.run(c)


def text_photo(path, words='CHASING INVOICES? SENSITIVE SKIN'):
    im = Image.new('RGB', (1200, 1200), (245, 240, 230)); d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype(str(ROOT / 'fonts' / 'Bricolage.ttf'), 110)
    except Exception:
        f = ImageFont.load_default()
    y = 80
    for w in words.split():
        d.text((60, y), w, font=f, fill=(10, 10, 10)); y += 140
    im.save(path, 'JPEG', quality=92); return path


def clean_photo(path, color=(180, 90, 60)):
    im = Image.new('RGB', (1200, 1200), color)
    d = ImageDraw.Draw(im)
    for i in range(0, 1200, 60):
        d.ellipse((i, i // 2, i + 300, i // 2 + 300), fill=(color[0] - 40, color[1] + 30, color[2] + 40))
    im.save(path, 'JPEG', quality=92); return path


class Language(unittest.TestCase):
    def test_language_rule_always_english(self):
        for prof in ({}, {'content_language': 'id'}, {'content_language': 'en'}, None):
            r = gen.language_rule(prof)
            self.assertIn('ENGLISH ONLY', r); self.assertNotIn('Bahasa Indonesia', r)
        self.assertNotIn('Bahasa Indonesia', gen.RULES); self.assertNotIn('UMKM Indonesia', gen.RULES)

    def test_force_english_overrides_indonesian_profile(self):
        self.assertEqual(gen.force_english({'content_language': 'id'})['content_language'], 'en')
        self.assertEqual(gen.force_english({})['content_language'], 'en')

    def test_preview_prompt_english_even_for_indonesian_profile(self):
        seen = []
        orig = core.llm
        def fake_llm(model, msgs, kind, ref, **kw):
            seen.append(msgs)
            return {'items': [{'pillar': 'education', 'kicker': 'PRO TIP', 'headline': 'Promo videos without the *hassle*', 'caption': 'x', 'hashtags': '#a'} for _ in range(3)]}, {'cost': 0}
        core.llm = fake_llm
        try:
            af = {'profile': {'business_name': 'Rachel', 'content_language': 'id', 'industry': 'Jasa video promosi'}, 'images': [],
                  'sample_captions': ['Bikin video promosi tanpa ribet']}
            items, _ = gen.make_preview('pvlang', af, _tf.mkdtemp(prefix='rachel-test-pv-'))
        finally:
            core.llm = orig
        sys_, user = seen[0][0]['content'], seen[0][1]['content']
        self.assertIn('ENGLISH ONLY', sys_); self.assertNotIn('Kamu copywriter', sys_); self.assertNotIn('UMKM Indonesia', sys_)
        self.assertNotIn('Bahasa output', user); self.assertIn('Output language: en', user)
        self.assertEqual(af['profile']['content_language'], 'en')
        self.assertEqual(len(items), 3)

    def test_paid_prompts_have_no_indonesian_instructions(self):
        src = open(ROOT / 'gen.py', encoding='utf-8').read()
        for bad in ('Kamu copywriter', 'Kamu content strategist', 'Balas HANYA', 'UMKM Indonesia', 'Contoh caption pemilik', 'e.g. hijab'):
            self.assertNotIn(bad, src)
        msrc = open(ROOT / 'motion.py', encoding='utf-8').read()
        for bad in ('for Indonesian SMEs', 'real Indonesian setting', "'Kunjungi website'", "'Siap mulai sekarang?'", 'Indonesian food stall'):
            self.assertNotIn(bad, msrc)

    def test_script_mode_is_english(self):
        sc = script_mode.build('Adegan 1: kopi dituang. Teks: Segar tiap pagi. Narasi: Mulai harimu dengan kopi kami.\nAdegan 2: toko. Teks: Mampir ya hari ini')
        self.assertEqual(sc['lang'], 'en'); self.assertEqual(sc['script_lang'], 'id')
        self.assertFalse(script_mode.verbatim_ok(sc))  # Indonesian on-screen text is translated, never pasted
        self.assertTrue(script_mode.verbatim_ok(script_mode.build('Scene 1: cup. Text: Fresh every morning. VO: Start your day with us.')))
        prof = script_mode.profile_from_script(sc, lambda m, t: {'business_name': 'Kopi Pagi'})
        self.assertEqual(prof['content_language'], 'en')

    def test_indonesian_script_headlines_not_pasted_into_preview(self):
        orig = core.llm
        core.llm = lambda *a, **k: ({'items': [{'pillar': 'product', 'kicker': 'FRESH', 'headline': 'Fresh every *morning*', 'caption': 'x', 'hashtags': '#a', 'scene': i + 1} for i in range(3)]}, {'cost': 0})
        try:
            sc = script_mode.build('Adegan 1: kopi. Teks: Segar tiap pagi. Narasi: Mulai harimu.\nAdegan 2: roti. Teks: Dipanggang jam enam. Narasi: Roti hangat untuk kamu.\nAdegan 3: toko. Teks: Mampir hari ini. Narasi: Ayo mampir.')
            items, _ = gen.make_preview('pvid', {'profile': {'business_name': 'Kopi Pagi'}, 'images': []}, _tf.mkdtemp(prefix='rachel-test-pv-'), sc)
        finally:
            core.llm = orig
        self.assertEqual([x['headline'] for x in items], ['Fresh every morning'] * 3)

    def test_autofill_marks_english(self):
        self.assertIn("fields['content_language'] = 'en'", open(ROOT / 'autofill.py', encoding='utf-8').read())


class Backgrounds(unittest.TestCase):
    def test_text_photos_ranked_last_and_softened(self):
        d = _tf.mkdtemp(prefix='rachel-test-bg-')
        heavy = text_photo(os.path.join(d, 'heavy.jpg')); clean = clean_photo(os.path.join(d, 'clean.jpg'))
        counts = {heavy: 6, clean: 0}
        orig_w, orig_llm = gen.bg_text_words, core.llm
        gen.bg_text_words = lambda p: counts.get(p, 0)
        soft = []
        orig_soft = design.soften_bg
        def spy(src, out, *a, **k):
            soft.append(src); return orig_soft(src, out, *a, **k)
        design.soften_bg = spy
        core.llm = lambda *a, **k: ({'items': [{'pillar': 'product', 'kicker': 'NEW', 'headline': 'Hello *there*', 'caption': 'x', 'hashtags': '#a'} for _ in range(3)]}, {'cost': 0})
        try:
            self.assertEqual(gen.clean_first([heavy, clean]), [clean, heavy])
            gen.make_preview('pvbg', {'profile': {'business_name': 'X'}, 'images': [heavy, clean]}, os.path.join(d, 'out'))
        finally:
            gen.bg_text_words, core.llm, design.soften_bg = orig_w, orig_llm, orig_soft
        self.assertEqual(soft, [heavy])  # only the text photo is blurred; the clean photo leads (item 1)

    def test_soften_bg_destroys_text_detail(self):
        d = _tf.mkdtemp(prefix='rachel-test-bg-')
        src = text_photo(os.path.join(d, 't.jpg')); out = design.soften_bg(src, os.path.join(d, 's.jpg'))
        a = Image.open(src).convert('L').resize((1080, 1080)); b = Image.open(out).convert('L')
        self.assertEqual(b.size, (1080, 1350))
        self.assertLess(ImageStat.Stat(b).stddev[0], ImageStat.Stat(a).stddev[0] * 0.5)  # high-contrast letters gone

    def test_ocr_detects_burned_in_text_when_available(self):
        import shutil
        if not shutil.which('tesseract'):
            self.skipTest('tesseract not installed')
        d = _tf.mkdtemp(prefix='rachel-test-bg-')
        self.assertGreater(gen.bg_text_words(text_photo(os.path.join(d, 't.jpg'))), 0)
        self.assertEqual(gen.bg_text_words(clean_photo(os.path.join(d, 'c.jpg'))), 0)


class R:
    def __init__(self, path, qs=''):
        self.path = path; self.query_string = qs; self.query = {}; self.match_info = {}; self.cookies = {}; self.headers = {}


class Pages(unittest.TestCase):
    def test_id_urls_redirect_301(self):
        from aiohttp import web
        for path, dest in (('/mulai/id', '/'), ('/mulai/id/', '/'), ('/mulai/id/home', '/'), ('/mulai/id/kredit', '/mulai/credits')):
            with self.assertRaises(web.HTTPMovedPermanently) as cm:
                run(app.p_id_redirect(R(path)))
            self.assertEqual(cm.exception.location, dest)
        with self.assertRaises(web.HTTPMovedPermanently) as cm:
            run(app.p_id_redirect(R('/mulai/id', 'utm_source=ig')))
        self.assertEqual(cm.exception.location, '/?utm_source=ig')

    def test_routes_registered(self):
        a = app.make_app()
        paths = {getattr(r.resource, 'canonical', '') for r in a.router.routes()}
        for p in ('/mulai/id', '/mulai/id/kredit', '/mulai/id/home', '/mulai/credits'):
            self.assertIn(p, paths)
        self.assertNotIn('mulai/id<', run(app.p_sitemap(None)).text)
        self.assertNotIn('/mulai/id', run(app.p_sitemap(None)).text)

    def test_order_page_english_without_qris(self):
        html = app.page('order.html')
        self.assertIn('<html lang="en">', html)
        for bad in ('QRIS', 'alt="QRIS"', 'Selesaikan pembayaran', 'Rupiah', 'GoPay', 'Pesanan tidak ditemukan', 'Memuat'):
            self.assertNotIn(bad, html)
        self.assertIn('Pay with card', html); self.assertIn("'Purchase'", html)

    def test_account_and_login_pages_english(self):
        for name, bad in (('login.html', ('Masuk dengan', 'Kirim kode', '/mulai/id')), ('akun.html', ('Pesananmu', 'Rp', '/mulai/id', 'kredit'))):
            html = app.page(name)
            self.assertIn('<html lang="en">', html)
            for b in bad:
                self.assertNotIn(b, html, name)

    def test_customer_errors_english(self):
        self.assertIn('Free sample limit', "Free sample limit reached for your network today (%d/day). Try again tomorrow, or order directly.")
        src = open(ROOT / 'app.py', encoding='utf-8').read()
        for bad in ('Batas preview gratis', 'Tempel link Instagram', 'Email belum benar', 'Preview gagal dibuat', 'dibayar via kartu', 'Pesanan tidak ditemukan'):
            self.assertNotIn(bad, src)
        self.assertEqual(app._id_min_error('Minimal pesanan Rp19.000 (sekarang Rp4.900)'), 'Minimum order is $2.99, e.g. 1 carousel or 1 video.')

    def test_carousel_post_has_no_qris(self):
        src = open(ROOT / 'carousel_post.py', encoding='utf-8').read()
        self.assertNotIn('QRIS', src)


class Accounts(unittest.TestCase):
    def test_amount_label_usd_and_credits(self):
        import sqlite3
        c = sqlite3.connect(':memory:'); c.row_factory = sqlite3.Row
        c.executescript('''CREATE TABLE accounts(id,email,created_at); CREATE TABLE customers(id,account_id);
            CREATE TABLE orders(id,kind,package,package_snapshot,pay_provider,amount_idr,status,created_at,updated_at,gen_finished_at,customer_id);
            CREATE TABLE downloads(order_id,token,path,expires_at); CREATE TABLE subscriptions(id,plan_id,status,current_period_start,current_period_end,cancel_at_period_end,account_id,created_at);''')
        c.execute("INSERT INTO accounts VALUES('a1','x@y.z',1)"); c.execute("INSERT INTO customers VALUES('c1','a1')")
        c.execute("INSERT INTO orders VALUES('RCH-1','one_time','custom',?,'dodo',19000,'done',2,2,2,'c1')", (json.dumps({'usd_cents': 299, 'name': '1 carousel'}),))
        c.execute("INSERT INTO orders VALUES('RCH-2','one_time','custom',?,'credits',0,'done',1,1,1,'c1')", (json.dumps({'credits': 20}),))
        o = {x['id']: x for x in accounts.snapshot(c, 'a1', 10)['orders']}
        self.assertEqual(o['RCH-1']['amount_label'], '$2.99'); self.assertEqual(o['RCH-1']['package_name'], '1 carousel')
        self.assertEqual(o['RCH-2']['amount_label'], '20 credits'); self.assertNotIn('package_snapshot', o['RCH-1'])


if __name__ == '__main__':
    unittest.main()
