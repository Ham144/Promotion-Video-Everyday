import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""v8: website screenshots scene, funnel-matched CTA, concrete Veo prompts, pre-delivery QC gate."""
import copy, os, random, shutil, subprocess, sys, unittest
from unittest import mock
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core, motion, videoqc

SAAS = {'business_name': 'Approva AI', 'industry': 'Software / SaaS', 'usp': 'Otomatisasi persetujuan dokumen bisnis dengan AI',
        'products_services': 'Approva workflow persetujuan; formulir pengajuan', 'cta_contact': 'Hubungi kami di approva-ai.hexadim.com',
        'website': 'https://approva-ai.hexadim.com/'}
FOOD = {'business_name': 'Pempek Candy', 'industry': 'Kuliner', 'products_services': 'Pempek Keriting Jumbo; Cuka Kering',
        'cta_contact': 'WhatsApp 0811-788-9919'}


def ctx(**kw):
    c = {'facts': motion.facts_text(SAAS), 'photo_ids': set(), 'clip_allowed': True, 'testimonials': '', 'links': [SAAS['website']],
         'health': False, 'site': True, 'funnel': 'tofu'}
    c.update(kw)
    return c


def spec(cta_action='Coba demo', funnel_follow=False, website=True):
    beats = [{'type': 'hook', 'variant': 'stack', 'transition': 'scale', 'text': 'Persetujuan masih manual?', 'vo': 'Persetujuan dokumen di kantormu masih manual?'},
             {'type': 'problem', 'variant': 'chips', 'transition': 'slide', 'text': 'Masalahnya', 'items': ['Email bolak-balik', 'Dokumen tertahan'], 'vo': 'Email bolak-balik dan dokumen tertahan.'}]
    if website:
        beats.append({'type': 'website', 'variant': 'phone', 'transition': 'slide_up', 'text': 'Kenalan dengan Approva', 'vo': 'Kenalan dengan Approva, alur persetujuan dalam satu tempat.'})
    beats.append({'type': 'statement', 'variant': 'center', 'transition': 'blur', 'text': 'Semua status jelas', 'vo': 'Semua status pengajuan jadi jelas.'})
    beats.append({'type': 'cta', 'variant': 'card', 'transition': 'wipe', 'headline': 'Follow untuk tips bisnis' if funnel_follow else 'Coba Approva sekarang',
                  'action': 'Follow atau simpan' if funnel_follow else cta_action, 'url': 'approva-ai.hexadim.com',
                  'vo': 'Follow atau simpan video ini.' if funnel_follow else 'Coba demo Approva di approva-ai.hexadim.com.'})
    return {'beats': beats}


class WebsiteScene(unittest.TestCase):
    def test_valid_with_screens(self):
        self.assertEqual(motion.validate_spec(motion.normalize_spec(spec()), ctx()), [])

    def test_required_when_screens_exist(self):
        errs = motion.validate_spec(motion.normalize_spec(spec(website=False)), ctx())
        self.assertTrue(any('website beat' in e for e in errs))

    def test_not_allowed_without_screens_and_salvage_drops_it(self):
        sp = motion.normalize_spec(spec())
        c = ctx(site=False)
        self.assertTrue(any('no website screenshots' in e for e in motion.validate_spec(sp, c)))
        sv, _ = motion.salvage_spec(sp, [], c, motion.verified_contact(SAAS))
        self.assertIsNotNone(sv)
        self.assertNotIn('website', [b['type'] for b in sv['beats']])

    def test_site_url_only_for_websites(self):
        self.assertEqual(motion.site_url_for({'source_url': 'https://approva-ai.hexadim.com/'}), 'https://approva-ai.hexadim.com/')
        self.assertIsNone(motion.site_url_for({'source_url': 'https://www.instagram.com/pempekcandy/'}))
        self.assertIsNone(motion.site_url_for({'source_url': 'https://linktr.ee/maicih'}))

    def test_fallback_uses_website_beat(self):
        sp = motion.fallback_spec(SAAS, 'tofu', {}, [], motion.pick_style([], random.Random(2)), random.Random(2), site_screens=True)
        self.assertIn('website', [b['type'] for b in sp['beats']])
        self.assertEqual(motion.validate_spec(sp, ctx()), [])

    def test_prompt_mentions_site_screens(self):
        import gen
        s = motion.spec_system('tofu', SAAS, core.cfg(), motion.pick_style([], random.Random(1)), [], True, [], '', '', site=True)
        self.assertIn('SITE SCREENS (real website screenshots): yes', s)
        self.assertIn('never abstract shapes', s)
        self.assertIn('DEFAULT = an order/contact action', s)


class SiteCaptureLaunch(unittest.TestCase):
    def test_chromium_fits_worker_task_limit(self):
        # rachel-shop-worker runs with TasksMax=64: multi-process Chromium crashed there ("Target crashed")
        import sitecap
        self.assertIn('--single-process', sitecap.LAUNCH_ARGS)
        self.assertIn('--no-zygote', sitecap.LAUNCH_ARGS)
        self.assertEqual(sitecap.DESKTOP['device_scale_factor'], 2)
        self.assertEqual(sitecap.MOBILE['device_scale_factor'], 2)

    def test_capture_never_raises_on_bad_url(self):
        import sitecap, tempfile
        with tempfile.TemporaryDirectory() as d:
            res = sitecap.capture('http://127.0.0.1:9/', d)
        self.assertEqual(res['shots'], [])


class QCSummary(unittest.TestCase):
    def test_summary_beats_are_one_based(self):
        rep = {'ok': False, 'fail_beats': [0, 3], 'longest_hold': 3.1, 'holds': [(1.0, 3.1)], 'text': {}}
        self.assertIn('FAIL beats [1, 4]', videoqc.summary(rep))

    def test_rerender_budget_guard_present(self):
        src = Path(motion.__file__).read_text()
        self.assertIn("MC.get('time_budget_s', 290)", src)
        self.assertIn('re-render skipped', src)


class FunnelCTA(unittest.TestCase):
    def test_follow_cta_rejected_for_mofu_bofu_and_salvaged(self):
        sp = motion.normalize_spec(spec(funnel_follow=True))
        self.assertEqual(motion.validate_spec(sp, ctx(funnel='tofu')), [])
        errs = motion.validate_spec(sp, ctx(funnel='bofu'))
        self.assertTrue(any('order/contact action' in e for e in errs))
        sv, notes = motion.salvage_spec(sp, errs, ctx(funnel='bofu'), motion.verified_contact(SAAS))
        self.assertIsNotNone(sv, notes)
        cta = sv['beats'][-1]
        self.assertNotRegex(cta['action'] + cta['headline'], r'(?i)follow|simpan')
        self.assertTrue(cta.get('url') or cta.get('contact'))


class ClipPrompt(unittest.TestCase):
    def test_abstract_prompt_replaced_by_concrete(self):
        p = motion.clip_prompt_for({'clip_prompt': 'Minimalist abstract flows of approval documents, simple shapes, blue ribbons'}, SAAS, {'vo': 'x'})
        self.assertNotRegex(p.lower(), r'abstract|ribbon|shapes')
        self.assertIn('smartphone', p)
        self.assertNotIn('no people', p)

    def test_food_prompt_is_on_topic(self):
        p = motion.clip_prompt_for({'clip_prompt': ''}, FOOD, {'vo': 'x'})
        self.assertIn('Pempek Keriting Jumbo', p)

    def test_concrete_llm_prompt_kept(self):
        p = motion.clip_prompt_for({'clip_prompt': 'Hands pouring dark cuko over fresh pempek at a busy Palembang stall'}, FOOD, {'vo': 'x'})
        self.assertTrue(p.startswith('Hands pouring dark cuko'))

    def test_software_detection(self):
        self.assertTrue(motion.is_software(SAAS))
        self.assertFalse(motion.is_software(FOOD))


class QCGate(unittest.TestCase):
    def test_fix_props_targets_failing_beats_only(self):
        props = {'beats': [{'type': 'hook', 'frames': 90, 'cuts': []}, {'type': 'showcase', 'frames': 150, 'cuts': [40], 'vo': 'Lihat hasil kerja kami di sini'},
                           {'type': 'statement', 'frames': 120, 'cuts': [], 'text': 'x'}, {'type': 'cta', 'frames': 120, 'cuts': []}]}
        rep = {'fail_beats': [1, 2], 'holds': [(8.0, 3.2)], 'blank': [(3.5, 1.0)]}
        pr, notes = motion.qc_fix_props(props, rep)
        self.assertNotIn('safe', pr['beats'][0])
        self.assertTrue(pr['beats'][1]['safe'] and pr['beats'][2]['safe'])
        self.assertEqual(pr['beats'][1]['type'], 'statement')          # blank photo -> typographic
        self.assertIn(45, pr['beats'][2]['cuts'])                      # long hold -> extra cuts
        self.assertEqual(props['beats'][1]['type'], 'showcase')        # input untouched

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg missing')
    def test_blank_and_hold_detection(self):
        d = _tf.mkdtemp()
        v = os.path.join(d, 'v.mp4')
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=270x480:d=1.5:r=30', '-f', 'lavfi',
                        '-i', 'testsrc=s=270x480:d=4:r=30', '-filter_complex', '[1:v]trim=0:0.1,loop=119:1:0,setpts=N/30/TB[s];[0:v][s]concat=n=2:v=1[o]',
                        '-map', '[o]', '-pix_fmt', 'yuv420p', v], check=True)
        self.assertTrue(videoqc.blank_runs(v))
        longest, holds = videoqc.layout_holds(v)
        self.assertTrue(holds and longest > 2.8)

    @unittest.skipUnless(shutil.which('tesseract'), 'tesseract missing')
    def test_text_clip_and_overlap_detection(self):
        from PIL import Image, ImageDraw, ImageFont
        fonts = sorted(str(p) for p in (ROOT / 'fonts').glob('*.ttf'))
        if not fonts:
            self.skipTest('no font')
        f = ImageFont.truetype(fonts[0], 64)
        ok = Image.new('RGB', (540, 960), (20, 20, 30)); ImageDraw.Draw(ok).text((40, 400), 'PERSETUJUAN', font=f, fill='white')
        clip = Image.new('RGB', (540, 960), (20, 20, 30)); ImageDraw.Draw(clip).text((-120, 400), 'PERSETUJUAN', font=f, fill='white')
        r_ok = videoqc.beat_text_report([ok], ['PERSETUJUAN'])
        r_clip = videoqc.beat_text_report([clip], ['PERSETUJUAN'])
        self.assertTrue(r_ok['ok'], r_ok)
        self.assertIn('persetujuan', r_ok['read'])
        self.assertFalse(r_clip['ok'], r_clip)
        self.assertEqual(r_clip['missing'], ['PERSETUJUAN'])


if __name__ == '__main__':
    unittest.main()
