import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""Motion shorts v2: spec validation, repair/fallback, anti-duplicate, palette contrast, timing, audio tail, gen fallback."""
import json, os, random, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['SHOP_DATA_DIR'] = tempfile.mkdtemp(prefix='motion-test-')
import core, gen, motion

_TMP_DB = os.path.join(tempfile.mkdtemp(prefix='motion-test-db-'), 'shop.db')


def isolated_db(test):
    """Point core at a throwaway DB even when another test module imported core first with the live data dir."""
    old = core.DB_PATH
    core.DB_PATH = _TMP_DB
    core._local.c = None
    core.init_db()

    def restore():
        c = getattr(core._local, 'c', None)
        if c is not None:
            c.close()
        core._local.c = None
        core.DB_PATH = old
    test.addCleanup(restore)

RACHEL = {'business_name': 'Rachel', 'industry': 'Layanan Pembuatan Konten Bisnis', 'products_services': 'Poster Rp9.900; Carousel Rp29rb; Video pendek Rp49rb',
          'cta_contact': 'Order via WhatsApp 083189414317', 'usp': 'Buat konten bisnis dari satu link tanpa langganan, bayar per pesanan',
          'brand_colors': '#ff2e88, #c9186a', 'content_language': 'id', 'website': 'https://rachel.pethalvoid.com'}
KULNING = {'business_name': 'Kulning Beauty', 'industry': 'Skincare & Bodycare Alami', 'products_services': 'Bedak Sarerang Kawung Rp32.000; Sabun Hijau Sarerang Kawung Rp23.000',
           'cta_contact': 'Order via WhatsApp 081220000915', 'usp': 'Pelopor perawatan kulit alami Sarerang Kawung', 'brand_colors': 'Pink (#f78da7), Orange (#ff6900)'}
MINIMAL = {'business_name': 'Toko X'}


def good_spec():
    return {'hook_style': 'question', 'palette_style': 'midnight', 'background': 'grid', 'pace': 'snappy', 'beats': [
        {'type': 'hook', 'variant': 'stack', 'transition': 'scale', 'text': 'Video promo cuma Rp49rb?', 'highlight': 'Rp49rb?', 'vo': 'Mau video promo bisnis cuma empat puluh sembilan ribu?'},
        {'type': 'problem', 'variant': 'chips', 'transition': 'slide', 'text': 'Bikin konten itu capek', 'items': ['Edit sampai malam', 'Bingung caption'], 'vo': 'Bikin konten sendiri itu makan waktu dan bikin pusing.'},
        {'type': 'ui_demo', 'variant': 'phone_form', 'transition': 'slide_up', 'text': 'Tempel link, beres', 'steps': ['Tempel link', 'Bayar QRIS', 'Video jadi'],
         'input': 'instagram.com/tokokamu', 'button': 'Buat video', 'vo': 'Cukup tempel link Instagram atau website, bayar QRIS, video jadi.'},
        {'type': 'stat', 'variant': 'big', 'transition': 'zoom', 'value': 49, 'prefix': 'Rp', 'suffix': 'rb', 'label': 'per video', 'vo': 'Harganya cuma empat puluh sembilan ribu per video.'},
        {'type': 'cta', 'variant': 'card', 'transition': 'wipe', 'headline': 'Coba sekarang', 'action': 'Buat video', 'price': 'Rp49rb', 'url': 'rachel.pethalvoid.com',
         'vo': 'Buka rachel.pethalvoid.com dan tempel link bisnismu sekarang.'}]}


def ctx_for(profile, photo_ids=(), clip=False):
    return {'facts': motion.facts_text(profile), 'photo_ids': set(photo_ids), 'clip_allowed': clip, 'testimonials': '',
            'links': [profile.get('website', '')], 'health': 'skin' in str(profile.get('industry', '')).lower()}


class SpecValidation(unittest.TestCase):
    def test_good_spec_valid(self):
        self.assertEqual(motion.validate_spec(motion.normalize_spec(good_spec()), ctx_for(RACHEL)), [])

    def test_unverified_claims_rejected(self):
        spec = good_spec()
        spec['beats'][2] = {'type': 'chat', 'variant': 'whatsapp', 'transition': 'slide', 'text': 'Tanya dulu',
                            'messages': [{'from': 'customer', 'text': 'Aman buat kulit kering?'}, {'from': 'brand', 'text': 'Sudah teruji klinis, Kak.'}],
                            'vo': 'Tanya dulu juga boleh, admin siap jawab.'}
        errs = motion.validate_spec(motion.normalize_spec(spec), ctx_for(RACHEL))
        self.assertTrue(any('unverified claim' in e and 'klinis' in e for e in errs), errs)
        prof = dict(RACHEL, usp='Sabun teruji klinis')
        self.assertFalse(any('unverified claim' in e for e in motion.validate_spec(motion.normalize_spec(spec), ctx_for(prof))))

    def test_statement_vo_short(self):
        spec = good_spec()
        spec['beats'][3] = {'type': 'statement', 'variant': 'center', 'transition': 'zoom', 'text': 'Pesan super cepat',
                            'vo': 'Cukup buka website, tempel link akun bisnismu, pilih video pendek, bayar pakai QRIS, dan video langsung selesai dikerjakan!'}
        errs = motion.validate_spec(motion.normalize_spec(spec), ctx_for(RACHEL))
        self.assertTrue(any('statement vo' in e for e in errs), errs)

    def test_structure_errors(self):
        s = good_spec()
        s['beats'] = s['beats'][1:]
        errs = motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))
        self.assertTrue(any('hook' in e for e in errs))
        s = good_spec(); s['beats'][1]['type'] = 'dance'
        self.assertTrue(any('unknown type' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))
        s = good_spec(); s['beats'][2]['variant'] = 'hologram'
        self.assertTrue(any('variant' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))
        s = good_spec(); s['beats'][2]['type'] = 'problem'; s['beats'][2]['variant'] = 'chips'; s['beats'][2]['items'] = ['a', 'b']
        self.assertTrue(any('same type' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))

    def test_invented_numbers_and_links_rejected(self):
        s = good_spec(); s['beats'][3]['value'] = 97
        self.assertTrue(any('not in the business profile' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))
        s = good_spec(); s['beats'][-1]['price'] = 'Rp19rb'
        self.assertTrue(any('price' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))
        s = good_spec(); s['beats'][-1]['url'] = 'fake-shop.com'
        self.assertTrue(any('verified' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))
        s = good_spec(); s['beats'][-1].pop('url'); s['beats'][-1]['contact'] = 'WA 0831-8941-4317'
        self.assertEqual(motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL)), [])

    def test_photos_footage_quote_rules(self):
        s = good_spec(); s['beats'][1] = {'type': 'showcase', 'variant': 'full', 'transition': 'blur', 'photos': ['p9'], 'vo': 'Ini hasil kerja kami yang terbaru.'}
        self.assertTrue(any('not in catalog' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL, ['p1']))))
        self.assertEqual(motion.validate_spec(motion.normalize_spec(dict(s, beats=[dict(b, photos=['p1']) if b['type'] == 'showcase' else b for b in s['beats']])), ctx_for(RACHEL, ['p1'])), [])
        s = good_spec(); s['beats'][1] = {'type': 'footage', 'variant': 'full', 'transition': 'blur', 'vo': 'Bahan alami diolah dengan teliti setiap hari.'}
        self.assertTrue(any('footage' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL, clip=False))))
        self.assertEqual(motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL, clip=True)), [])
        s = good_spec(); s['beats'][1] = {'type': 'quote', 'variant': 'card', 'transition': 'blur', 'quote': 'Mantap banget hasilnya', 'author': 'Budi', 'vo': 'Kata pelanggan kami hasilnya mantap sekali.'}
        self.assertTrue(any('testimonial' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))

    def test_before_after_blocked_for_skincare(self):
        s = good_spec(); s['beats'][1] = {'type': 'before_after', 'variant': 'split', 'transition': 'blur', 'before': {'title': 'Dulu', 'points': ['Kusam']},
                                          'after': {'title': 'Kini', 'points': ['Cerah']}, 'vo': 'Dulu kusam sekarang cerah setiap hari.'}
        errs = motion.validate_spec(motion.normalize_spec(s), ctx_for(dict(KULNING, website='kulning.id'), clip=False))
        self.assertTrue(any('health' in e for e in errs))

    def test_vo_limits(self):
        s = good_spec(); s['beats'][1]['vo'] = ' '.join(['kata'] * 40)
        self.assertTrue(any('vo must be' in e for e in motion.validate_spec(motion.normalize_spec(s), ctx_for(RACHEL))))


class RepairAndFallback(unittest.TestCase):
    style = {'palette_style': 'paper', 'background': 'dots', 'hook_style': 'pain', 'pace': 'calm'}
    biz = {'profile': RACHEL}
    topic = {'topic': 'Video promo murah', 'angle': 'Rp49rb'}

    def run_build(self, llm):
        return motion.build_spec({'id': 'T'}, self.biz, 'bofu', self.topic, {}, [], False, self.style, [], llm, random.Random(1))

    def test_first_try_valid(self):
        spec, src, errs = self.run_build(lambda msgs, mt: good_spec())
        self.assertEqual(src, "llm"); self.assertEqual(errs, []); self.assertEqual(spec["palette_style"], "paper")

    def test_repair_once(self):
        calls = []
        def llm(msgs, mt):
            calls.append(msgs)
            if len(calls) == 1:
                bad = good_spec(); bad['beats'][3]['value'] = 1234
                return bad
            return good_spec()
        spec, src, errs = self.run_build(llm)
        self.assertEqual(src, 'repair'); self.assertEqual(len(calls), 2)
        self.assertIn('invalid', calls[1][-1]['content'])

    def test_repeated_sequence_triggers_repair(self):
        recent = [motion.signature(motion.normalize_spec(good_spec()))]
        calls = []
        def llm(msgs, mt):
            calls.append(msgs)
            if len(calls) == 1:
                return good_spec()
            alt = good_spec(); alt['beats'][2], alt['beats'][3] = alt['beats'][3], alt['beats'][2]
            return alt
        spec, src, errs = motion.build_spec({'id': 'T'}, self.biz, 'bofu', self.topic, {}, [], False, self.style, recent, llm, random.Random(1))
        self.assertEqual(src, 'repair'); self.assertIn('identical to a recent video', calls[1][-1]['content'])
        self.assertNotEqual([b['type'] for b in spec['beats']], recent[0]['types'])

    def test_real_photos_require_showcase(self):
        errs = motion.validate_spec(motion.normalize_spec(good_spec()), ctx_for(RACHEL, ['p1']))
        self.assertTrue(any('showcase' in e for e in errs), errs)

    def test_fallback_phrase_not_cut_mid_clause(self):
        prof = dict(RACHEL, usp='Buat konten bisnis dari satu link tanpa langganan, bayar per pesanan')
        spec = motion.fallback_spec(prof, 'tofu', self.topic, [], self.style, random.Random(2))
        st = [b for b in spec['beats'] if b['type'] == 'statement'][0]
        self.assertFalse(st['text'].split()[-1].lower() in motion._DANGLING, st['text'])

    def test_browser_needs_link(self):
        spec = good_spec(); spec['beats'][2]['variant'] = 'browser'; spec['beats'][2]['input'] = 'Saya mau Sabun Pink'
        self.assertTrue(any('browser variant' in e for e in motion.validate_spec(motion.normalize_spec(spec), ctx_for(RACHEL))))

    def test_fallback_after_two_invalid(self):
        spec, src, errs = self.run_build(lambda msgs, mt: {'beats': [{'type': 'nope'}]})
        self.assertEqual(src, 'fallback'); self.assertTrue(errs)
        self.assertEqual(motion.validate_spec(spec, ctx_for(RACHEL)), [])

    def test_fallback_on_llm_error(self):
        def boom(msgs, mt):
            raise RuntimeError('proxy down')
        spec, src, errs = self.run_build(boom)
        self.assertEqual(src, 'fallback')

    def test_budget_wait_propagates(self):
        def wait(msgs, mt):
            raise gen.BudgetWait('no budget')
        with self.assertRaises(gen.BudgetWait):
            self.run_build(wait)

    def test_native_fallback_paths_differ(self):
        saas = dict(RACHEL, content_language='en', icp_context={'icp': 'saas', 'objective': 'explain'})
        local = dict(KULNING, content_language='en', icp_context={'icp': 'local_ecom', 'objective': 'promote'})
        photos = [{'id': 'p1', 'path': '/x', 'orient': 'landscape', 'label': 'tin'}]
        style = motion.pick_style([], random.Random(1))
        a = motion.fallback_spec(saas, 'mofu', self.topic, [], style, random.Random(1), site_screens=True)
        b = motion.fallback_spec(local, 'mofu', self.topic, photos, style, random.Random(1), site_screens=True)
        self.assertEqual(a['beats'][1]['type'], 'website')
        self.assertEqual(b['beats'][1]['type'], 'showcase')
        self.assertEqual(motion.visual_path(saas), 'saas')
        self.assertEqual(motion.visual_path(local), 'local')

    def test_fallback_spec_valid_for_various_profiles(self):
        for prof in (RACHEL, KULNING, MINIMAL, dict(RACHEL, content_language='en')):
            for seed in range(6):
                photos = [{'id': 'p1', 'path': '/x', 'orient': 'portrait', 'label': ''}] if seed % 2 else []
                spec = motion.fallback_spec(prof, 'tofu', self.topic, photos, self.style, random.Random(seed))
                self.assertEqual(motion.validate_spec(motion.normalize_spec(spec), ctx_for(prof, ['p1'] if photos else [])), [], (prof['business_name'], seed))


class AntiDuplicate(unittest.TestCase):
    def setUp(self):
        isolated_db(self)
        self.assertEqual(core.DB_PATH, _TMP_DB)
        motion._ensure_table()
        core.db().execute('DELETE FROM motion_specs')

    def test_identical_spec_is_changed(self):
        s = motion.normalize_spec(good_spec())
        motion.remember('web:rachel', 'r1', s)
        recent = motion.recent_signatures('web:rachel')
        self.assertEqual(len(recent), 1)
        self.assertTrue(set(motion.dup_issues(s, recent)) >= {'types', 'variants', 'palette', 'transitions'})
        fixed, issues = motion.enforce_variety(s, recent, random.Random(3))
        self.assertEqual(motion.dup_issues(fixed, recent), [])
        self.assertNotEqual(fixed['palette_style'], s['palette_style'])
        self.assertEqual(motion.validate_spec(fixed, ctx_for(RACHEL)), [])
        # content-preserving: every beat keeps its own narration and fields; only order/variants/styling change
        self.assertEqual(sorted((b['type'], b['vo']) for b in fixed['beats']), sorted((b['type'], b['vo']) for b in s['beats']))
        self.assertEqual(fixed['beats'][0]['type'], 'hook'); self.assertEqual(fixed['beats'][-1]['type'], 'cta')

    def test_other_brand_not_affected(self):
        motion.remember('web:a', 'r1', motion.normalize_spec(good_spec()))
        self.assertEqual(motion.recent_signatures('web:b'), [])

    def test_pick_style_avoids_last(self):
        recent = [{'palette': 'midnight', 'hook_style': 'question', 'background': 'grid'}]
        for seed in range(20):
            st = motion.pick_style(recent, random.Random(seed))
            self.assertNotEqual(st['palette_style'], 'midnight'); self.assertNotEqual(st['hook_style'], 'question')
            self.assertNotEqual(st['background'], 'grid')


    def test_look_varies_and_is_enforced(self):
        recent = [{'look': 'bold', 'palette': 'midnight', 'hook_style': 'question', 'background': 'grid'}]
        for seed in range(20):
            self.assertNotEqual(motion.pick_style(recent, random.Random(seed))['look'], 'bold')
        s = motion.normalize_spec(good_spec()); s['look'] = 'bold'
        self.assertIn('look', motion.dup_issues(s, recent))
        fixed, issues = motion.enforce_variety(s, recent, random.Random(1))
        self.assertIn(fixed['look'], motion.LOOKS); self.assertNotEqual(fixed['look'], 'bold')
        self.assertNotIn('look', motion.dup_issues(fixed, recent))

    def test_look_for_cached_spec_deterministic(self):
        s = motion.normalize_spec(good_spec()); s.pop('look', None)
        a = motion.look_for(s, [{'look': 'device'}], 12345)
        self.assertEqual(a, motion.look_for(s, [{'look': 'device'}], 12345))
        self.assertIn(a, motion.LOOKS); self.assertNotEqual(a, 'device')
        s['look'] = 'editorial'
        self.assertEqual(motion.look_for(s, [{'look': 'editorial'}], 1), 'editorial')  # explicit look is kept


class PaletteTimingCaptions(unittest.TestCase):
    def test_palette_contrast(self):
        for cols in ([], ['#ff2e88', '#c9186a'], ['#f78da7', '#ff6900'], ['#7a4a2d'], ['#fcb900'], ['#ffffff', '#000000']):
            for style in motion.PALETTE_STYLES:
                p = motion.palette_for(style, cols, 3)
                self.assertGreaterEqual(motion.contrast(p['text'], p['bg']), 4.5, (cols, style))
                self.assertGreaterEqual(motion.contrast(p['onAccent'], p['accent']), 4.5, (cols, style))
                self.assertGreaterEqual(motion.contrast(p['surfaceText'], p['surface']), 4.5)
                self.assertGreaterEqual(motion.contrast(p['accent'], p['bg']), 2.4, (cols, style, p['accent'], p['bg']))

    def test_timeline_from_audio(self):
        spec = motion.normalize_spec(good_spec())
        beats, offs, total = motion.timeline(spec, [2.0, 3.0, 3.5, 2.5, 3.0], 'snappy')
        self.assertEqual(total, sum(b['frames'] for b in beats))
        self.assertEqual(offs[0], 2)
        for b, d in zip(beats, [2.0, 3.0, 3.5, 2.5, 3.0]):
            self.assertGreaterEqual(b['frames'], int(d * 30))
        self.assertGreaterEqual(beats[-1]['frames'] - (offs[-1] - sum(b['frames'] for b in beats[:-1])) - 90, 0)  # CTA holds after VO
        with self.assertRaises(RuntimeError):
            motion.timeline(spec, [12.0] * 5, 'calm')

    def test_word_times_and_phrases(self):
        al = {'characters': list('Halo kak ini'), 'character_start_times_seconds': [i * 0.1 for i in range(12)],
              'character_end_times_seconds': [i * 0.1 + 0.1 for i in range(12)]}
        w = motion.word_times('Halo kak ini', al, 1.2)
        self.assertEqual([x[0] for x in w], ['Halo', 'kak', 'ini'])
        self.assertAlmostEqual(w[1][1], 0.5)
        ph = motion.phrases_for(w, 100, 150)
        self.assertEqual(ph[0]['start'], 100); self.assertEqual(ph[-1]['end'], 150)
        est = motion.word_times('satu dua tiga empat', None, 2.0)
        self.assertEqual(len(est), 4); self.assertLess(est[-1][2], 2.0)


    def test_annotate_vo_beat_local(self):
        words = motion.word_times('Satu dua tiga empat lima enam tujuh delapan.', None, 3.0)
        phr = motion.phrases_for(words, 104, 200)
        b = motion.annotate_vo({'type': 'statement'}, words, phr, 104, 100)
        self.assertEqual(len(b['words']), 8)
        self.assertEqual(b['words'][0][1], 4 + int(round(words[0][1] * 30)))
        self.assertTrue(all(b['words'][i][1] <= b['words'][i + 1][1] for i in range(7)))
        self.assertEqual(b['cuts'], [p['start'] - 100 for p in phr[1:]])
        self.assertTrue(all(c > 0 for c in b['cuts']))


class PhotoFilter(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def img(self, name, size=(1080, 1350), text=None):
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new('RGB', size, (120, 140, 160))
        if text:
            dr = ImageDraw.Draw(im)
            try:
                font = ImageFont.truetype(str(ROOT / 'fonts' / os.listdir(ROOT / 'fonts')[0]), 90)
            except Exception:
                font = ImageFont.load_default()
            dr.text((60, 400), text, fill=(255, 255, 255), font=font)
        p = os.path.join(self.d, name); im.save(p); return p

    def test_label_size_aspect(self):
        self.assertFalse(motion.photo_check(self.img('a.jpg'), 'Video poster')['ok'])
        self.assertFalse(motion.photo_check(self.img('b.jpg', (300, 300)))['ok'])
        self.assertFalse(motion.photo_check(self.img('c.jpg', (1600, 650)))['ok'])
        self.assertTrue(motion.photo_check(self.img('d.jpg'))['ok'])
        self.assertTrue(motion.photo_check(self.img('wide.jpg', (1600, 900)), mode='native')['ok'])
        self.assertFalse(motion.photo_check(self.img('wide.jpg', (1600, 900)))['ok'])

    @unittest.skipUnless(shutil.which('tesseract'), 'tesseract not installed')
    def test_burned_in_text_rejected(self):
        fonts = [f for f in os.listdir(ROOT / 'fonts') if f.lower().endswith('.ttf')] if (ROOT / 'fonts').is_dir() else []
        if not fonts:
            self.skipTest('no ttf font')
        r = motion.photo_check(self.img('t.jpg', text='Promo Spesial Hari Ini'))
        self.assertFalse(r['ok']); self.assertIn('text', r['reason'])

    def test_catalog_dedupes(self):
        a = self.img('x1.jpg'); b = self.img('x2.jpg')
        cat = motion.photo_catalog({'images': [a, b, '/nope.jpg'], 'image_sources': []})
        self.assertEqual(len(cat), 1); self.assertEqual(cat[0]['id'], 'p1')


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg missing')
class AudioMix(unittest.TestCase):
    def test_no_dead_silence_at_end(self):
        d = tempfile.mkdtemp()
        v = os.path.join(d, 'v.mp4'); vo = os.path.join(d, 'vo.mp3'); mu = os.path.join(d, 'm.mp3'); out = os.path.join(d, 'o.mp4')
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=320x568:d=4', '-r', '30', '-c:v', 'libx264', v], check=True)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=f=300:d=1', vo], check=True)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=f=500:d=2', mu], check=True)
        sfx = motion.ensure_sfx()
        motion.mix_audio(v, out, [vo], [10], 120, mu, 0.0, [(sfx['whoosh'], 30, 0.3)])
        self.assertAlmostEqual(motion.probe_duration(out), 4.0, delta=0.15)
        self.assertGreater(motion.audio_tail_level(out, 1.0), -45)


class GenFallback(unittest.TestCase):
    def setUp(self):
        isolated_db(self)
        self.orig = (motion.render_short, gen.do_short_legacy, core.cfg)

    def tearDown(self):
        motion.render_short, gen.do_short_legacy, core.cfg = self.orig

    def cfg(self, engine):
        base = self.orig[2]()
        base['video'] = dict(base['video'], engine=engine)
        return lambda: base

    def test_render_error_fails_honestly_without_slideshow(self):
        # v6 policy: no silent ffmpeg slideshow for paid videos (fallback only behind video.ffmpeg_fallback=true)
        core.cfg = self.cfg('remotion')
        def boom(*a, **k):
            raise RuntimeError('renderer timeout')
        motion.render_short = boom
        gen.do_short_legacy = lambda *a, **k: {'engine': 'ffmpeg'}
        orig_health = gen.renderer_healthy
        gen.renderer_healthy = lambda timeout=5: True
        try:
            with self.assertRaises(gen.VideoRenderFailed):
                gen.do_short({'id': 'O1'}, {}, {}, 0, 1, 'tofu', {}, {})
        finally:
            gen.renderer_healthy = orig_health

    def test_budget_wait_not_swallowed(self):
        core.cfg = self.cfg('remotion')
        def wait(*a, **k):
            raise gen.BudgetWait('x')
        motion.render_short = wait
        gen.do_short_legacy = lambda *a, **k: {'engine': 'ffmpeg'}
        with self.assertRaises(gen.BudgetWait):
            gen.do_short({'id': 'O1'}, {}, {}, 0, 1, 'tofu', {}, {})

    def test_engine_ffmpeg_skips_motion(self):
        core.cfg = self.cfg('ffmpeg')
        motion.render_short = lambda *a, **k: self.fail('motion should not run')
        gen.do_short_legacy = lambda *a, **k: {'engine': 'ffmpeg'}
        self.assertEqual(gen.do_short({'id': 'O1'}, {}, {}, 0, 1, 'tofu', {}, {})['engine'], 'ffmpeg')

    def test_motion_used_when_enabled(self):
        core.cfg = self.cfg('remotion')
        motion.render_short = lambda *a, **k: {'engine': 'remotion'}
        gen.do_short_legacy = lambda *a, **k: self.fail('legacy should not run')
        self.assertEqual(gen.do_short({'id': 'O1'}, {}, {}, 0, 1, 'tofu', {}, {})['engine'], 'remotion')


if __name__ == '__main__':
    unittest.main()
