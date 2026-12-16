import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db (incident 31 Okt 2026)
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import asyncio, datetime, json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import brandbrief as bb

def post(cap, likes=10, comments=1, pinned=False, typ='Image', imgs=None, date='2026-10-20'):
    return {'caption': cap, 'hashtags': [], 'type': typ, 'likes': likes, 'comments': comments, 'views': 0, 'date': date, 'pinned': pinned,
            'url': '', 'alt': '', 'images': imgs or ['https://x/%d.jpg' % likes], 'w': 1080, 'h': 1350}

TODAY = datetime.date(2026, 10, 31)

class Prices(unittest.TestCase):
    def test_price_forms(self):
        ps = [post('Pempek kapal selam Rp 25.000\nPaket hemat isi 10 cuma 99rb\nKeriting jumbo 15k')]
        vals = sorted(o['value'] for o in bb.extract_offers(ps, TODAY))
        self.assertEqual(vals, [15000, 25000, 99000])

    def test_bank_promo_flagged_and_expiry(self):
        ps = [post('Cashback Rp15 Ribu pakai QRIS BCA berlaku hingga 28 November 2026'),
              post('Diskon Rp10.000 pakai kartu kredit Mandiri hingga 30 Sep 2026')]
        o = bb.extract_offers(ps, TODAY)
        self.assertTrue(all(x['third_party'] for x in o))
        self.assertEqual([x['expired'] for x in o], [False, True])

    def test_tiny_numbers_ignored(self):
        self.assertEqual(bb.extract_offers([post('Makan Rp1 pakai kartu kredit')], TODAY), [])

class Channels(unittest.TestCase):
    def test_wa_marketplace_link(self):
        ps = [post('FOR ORDER\nWhatsapp: 0811-788-9919\nShopee: tokoku.id\nTokopedia: tokoku') for _ in range(3)]
        ch = bb.cta_channels('Order ⬇️', ps, ['https://linktr.ee/tokoku'])
        names = [c['channel'] for c in ch]
        self.assertIn('whatsapp', names)
        self.assertIn('shopee', names)
        self.assertEqual(next(c for c in ch if c['channel'] == 'whatsapp')['value'], '08117889919')
        self.assertIn('link di bio', names)

class Tone(unittest.TestCase):
    def test_address_term_and_regional(self):
        ps = [post('Kawan Candy, pempek ini enak nian! #pempek'), post('Kawan Candy wajib coba cuko kito'), post('Halo Kawan Candy, wong Palembang pasti tau')]
        t = bb.tone_profile(ps, {'pempek', 'candy'})
        self.assertEqual(t['address_terms'][0], 'kawan candy')
        self.assertIn('palembang', t['regional'])

class Validate(unittest.TestCase):
    SRC = 'Pempek Candy. Pempek kapal selam Rp25.000. Keriting jumbo. Order WA 0811-788-9919. Kirim ke seluruh Indonesia. Kawan Candy'

    def test_drops_invented_facts(self):
        offers = bb.extract_offers([post('Pempek kapal selam Rp25.000')], TODAY)
        llm = {'products': [{'name': 'Pempek kapal selam', 'price': 'Rp25.000'}, {'name': 'Pempek lenjer', 'price': 'Rp9.000'},
                            {'name': 'Keriting jumbo', 'price': 'Rp30.000'}],
               'offers': [{'text': 'Diskon 50% semua produk'}],
               'cta': {'primary': 'Order via WhatsApp 0812-0000-0000'},
               'proof_points': ['Kirim ke seluruh Indonesia', 'Berdiri sejak 1990'],
               'tone': {'address_term': 'Kawan Candy', 'signature_phrases': ['enak pol']}}
        ch = [{'channel': 'whatsapp', 'value': '08117889919', 'mentions': 3}]
        b = bb.validate_brief(llm, self.SRC, offers, ch)
        self.assertEqual([(p['name'], p['price']) for p in b['products']], [('Pempek kapal selam', 'Rp25.000'), ('Keriting jumbo', None)])
        self.assertEqual(b['offers'], [])
        self.assertEqual(b['cta']['primary'], 'Order via WhatsApp 08117889919')   # invented number replaced by detected channel
        self.assertEqual(b['proof_points'], ['Kirim ke seluruh Indonesia'])
        self.assertEqual(b['tone']['address_term'], 'Kawan Candy')
        self.assertEqual(b['tone']['signature_phrases'], [])

    def test_brief_text_compact(self):
        b = {'one_liner': 'Pempek khas Palembang', 'products': [{'name': 'Pempek kapal selam', 'price': 'Rp25.000', 'note': None}],
             'offers': [{'text': 'Cashback Rp15 Ribu pakai QRIS BCA', 'third_party': True, 'until': '2026-11-28'}],
             'cta': {'primary': 'Order via WhatsApp 08117889919', 'secondary': []}, 'tone': {'address_term': 'Kawan Candy'}}
        t = bb.brief_text(b, '@pempekcandy', 12)
        self.assertIn('Pempek kapal selam Rp25.000', t)
        self.assertIn('promo mitra', t)
        self.assertIn('Kawan Candy', t)
        self.assertLessEqual(len(t), 1800)

class Photos(unittest.TestCase):
    def test_text_heavy_and_meme_ranked_last(self):
        c = {'label': 'pempek kapal selam', 'eng': 0.5, 'child': 0}
        clean = {'tech': 0.7, 'text_words': 0, 'long_words': 0, 'meme': False}
        texty = dict(clean, text_words=3, long_words=1)
        meme = dict(clean, text_words=8, long_words=2, meme=True)
        s = [bb.photo_score(c, q, ['kapal']) for q in (clean, texty, meme)]
        self.assertTrue(s[0] > s[1] > s[2])

    def test_quality_runs_on_image(self):
        from PIL import Image, ImageDraw
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'a.jpg')
        im = Image.new('RGB', (600, 600), (200, 80, 40))
        ImageDraw.Draw(im).ellipse((100, 100, 500, 500), fill=(30, 160, 90))
        im.save(p)
        q = bb.image_quality(p, [])
        self.assertGreater(q['tech'], 0.2)
        self.assertFalse(q['meme'])

    def test_carousel_children_round_robin(self):
        ps = [post('a', likes=50, imgs=['u1', 'u2', 'u3']), post('b', likes=5, imgs=['v1'])]
        c = bb.photo_candidates(ps)
        self.assertEqual([x['url'] for x in c][:2], ['u1', 'v1'])

class Integration(unittest.TestCase):
    def test_gen_brief_includes_brand_brief(self):
        import gen
        t = gen.brief({'business_name': 'X', 'brand_brief_text': 'BRAND BRIEF ... Pempek kapal selam Rp25.000'})
        self.assertIn('Pempek kapal selam Rp25.000', t)

    def test_facts_text_includes_brief(self):
        import motion
        self.assertIn('Rp25.000', motion.facts_text({'brand_brief_text': 'Pempek Rp25.000'}))

    def test_build_brand_brief_with_fake_llm(self):
        import autofill
        item = {'username': 'pempekcandy', 'fullName': 'Pempek Candy', 'biography': 'Khas Palembang. ORDER ⬇️', 'externalUrl': 'http://linktr.ee/pempekcandy',
                'followersCount': 63912, 'latestPosts': [{'caption': 'Kapal selam Rp25.000 FOR ORDER Whatsapp: 0811-788-9919', 'likesCount': 30, 'commentsCount': 2,
                                                          'type': 'Image', 'displayUrl': 'https://x/1.jpg', 'timestamp': '2026-10-30T10:00:00Z'}]}
        async def fake(system, user):
            self.assertIn('Kapal selam Rp25.000', user)
            return {'products': [{'name': 'Kapal selam', 'price': 'Rp25.000'}], 'cta': {'primary': 'Order via WhatsApp 0811-788-9919'}}, {'cost_usd': 0.001}
        b, posts, usage = asyncio.run(autofill.build_brand_brief(item, {'subtexts': []}, 'ig:pempekcandy', llm=fake))
        self.assertEqual(b['products'][0]['price'], 'Rp25.000')
        self.assertEqual(b['cta']['primary'], 'Order via WhatsApp 0811-788-9919')
        self.assertEqual(len(posts), 1)

if __name__ == '__main__':
    unittest.main()
