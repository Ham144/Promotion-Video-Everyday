import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
"""v7: an invalid LLM scene is repaired or dropped; the LLM's specific script survives; generic template only as last resort."""
import copy, os, random, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, motion

PROFILE = {'business_name': 'Approva AI', 'usp': 'Otomatisasi persetujuan dokumen bisnis dengan AI',
           'products_services': 'Approva workflow persetujuan Rp99.000/bulan; Approva Enterprise',
           'cta_contact': 'Coba gratis di approva-ai.hexadim.com', 'website': 'https://approva-ai.hexadim.com/'}

def ctx(photo_ids=()):
    return {'facts': motion.facts_text(PROFILE), 'photo_ids': set(photo_ids), 'clip_allowed': False, 'testimonials': '',
            'links': [PROFILE['website']], 'health': False}

def llm_spec():
    """A specific LLM-style script with ONE invented stat (24 -> the live incident) and one invented % in a statement."""
    return {'hook_style': 'question', 'beats': [
        {'type': 'hook', 'variant': motion.SCENES['hook']['variants'][0], 'transition': 'scale', 'text': 'Persetujuan dokumen masih manual?', 'vo': 'Persetujuan dokumen di kantormu masih manual dan lambat?'},
        {'type': 'problem', 'variant': motion.SCENES['problem']['variants'][0], 'transition': 'slide', 'text': 'Masalahnya', 'items': ['Email bolak-balik', 'Atasan lupa approve'], 'vo': 'Email bolak-balik, atasan lupa approve, dokumen tertahan.'},
        {'type': 'stat', 'variant': motion.SCENES['stat']['variants'][0], 'transition': 'zoom', 'value': 24, 'suffix': 'jam', 'label': 'Approve otomatis kapan saja', 'vo': 'Approva bekerja kapan saja untuk timmu.'},
        {'type': 'ui_demo', 'variant': 'steps', 'transition': 'slide_up', 'text': 'Cara kerja Approva', 'steps': ['Unggah dokumen', 'Atur alur approve', 'AI kirim pengingat'], 'vo': 'Unggah dokumen, atur alur approve, lalu AI Approva kirim pengingat.'},
        {'type': 'statement', 'variant': 'center', 'transition': 'blur', 'text': 'Hemat waktu 80%', 'vo': 'Tim kamu hemat waktu sampai delapan puluh persen.'},
        {'type': 'cta', 'variant': motion.SCENES['cta']['variants'][0], 'transition': 'wipe', 'headline': 'Coba Approva sekarang', 'action': 'Coba gratis', 'url': 'approva-ai.hexadim.com', 'vo': 'Coba gratis Approva di approva-ai.hexadim.com.'}]}

class Numbers(unittest.TestCase):
    def test_invented_numbers_flagged(self):
        errs = motion.validate_spec(motion.normalize_spec(llm_spec()), ctx())
        self.assertTrue(any('beat 3 (stat)' in e and '24' in e for e in errs))
        self.assertTrue(any('beat 5 (statement)' in e and '80%' in e for e in errs))

    def test_verified_price_ok(self):
        self.assertEqual(motion.unverified_numbers({'text': 'Mulai Rp99.000 per bulan', 'vo': 'cuma 99 ribu, 3 langkah'}, ctx()['facts']), [])

class Salvage(unittest.TestCase):
    def test_keeps_specific_script(self):
        spec = motion.normalize_spec(llm_spec())
        sv, notes = motion.salvage_spec(spec, [], ctx(), motion.verified_contact(PROFILE))
        self.assertIsNotNone(sv, notes)
        self.assertEqual(motion.validate_spec(sv, dict(ctx(), salvage=True)), [])
        types = [b['type'] for b in sv['beats']]
        self.assertEqual(types[0], 'hook'); self.assertEqual(types[-1], 'cta')
        self.assertNotIn('stat', types)
        self.assertIn('ui_demo', types)  # the LLM's real content stays
        self.assertTrue(any('Approva' in (b.get('vo') or '') for b in sv['beats'][1:-1]))
        self.assertFalse(any('80%' in str(b) for b in sv['beats']))

    def test_unfixable_hook_returns_none(self):
        spec = motion.normalize_spec(llm_spec())
        spec['beats'] = spec['beats'][:1] + spec['beats'][-1:]
        sv, _ = motion.salvage_spec(spec, [], ctx(), '')
        self.assertIsNone(sv)

    def test_build_spec_uses_salvage_not_template(self):
        bad = llm_spec()
        calls = []
        def llm(msgs, mt):
            calls.append(msgs)
            self.assertIn('never invent statistics', msgs[0]['content'])
            return copy.deepcopy(bad)
        rng = random.Random(1)
        style = motion.pick_style([], rng)
        with mock.patch.object(core, 'log', lambda *a, **k: None):
            spec, source, errs = motion.build_spec({'id': 'RCH-TEST'}, {'profile': PROFILE, 'source_url': PROFILE['website']}, 'tofu',
                                                   {'topic': 'Otomatisasi persetujuan', 'angle': 'x'}, {}, [], False, style, [], llm, rng)
        self.assertEqual(source, 'salvage')
        self.assertEqual(len(calls), 2)
        self.assertTrue(any('Approva' in (b.get('vo') or '') for b in spec['beats']))

class PhotoRank(unittest.TestCase):
    def test_small_text_allowed_and_never_zero(self):
        from PIL import Image
        d = _tf.mkdtemp()
        paths = []
        for i in range(3):
            p = os.path.join(d, 'p%d.jpg' % i); Image.new('RGB', (800, 1000), (40 * i, 90, 160)).save(p); paths.append(p)
        texts = {paths[0]: ['MENU', 'NASI', 'BOX', 'RISOL', 'KROKET', 'HARGA', 'MURAH'], paths[1]: ['Dapoer'], paths[2]: []}
        def fake_check(path, label=''):
            w = texts[path]
            return {'w': 800, 'h': 1000, 'text_words': w, 'ahash': hash(path) & 0xffffffffffff,
                    'ok': len(w) <= motion.SMALL_TEXT_WORDS, 'reason': '' if len(w) <= motion.SMALL_TEXT_WORDS else 'burned-in text: x'}
        with mock.patch.object(motion, 'photo_check', fake_check):
            cat = motion.photo_catalog({'images': paths})
            self.assertEqual([c['path'] for c in cat], [paths[2], paths[1]])  # clean first, small text next, menu flyer excluded
            only_heavy = motion.photo_catalog({'images': [paths[0]]})
            self.assertEqual(len(only_heavy), 1)  # last resort: best-ranked instead of zero

if __name__ == '__main__':
    unittest.main()
