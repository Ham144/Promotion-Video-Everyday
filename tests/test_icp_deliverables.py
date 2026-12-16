import os as _os, tempfile as _tf
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app, carousel_v2, core, gen, icp


COPY = {
    'hook': {'kicker': 'Product', 'text': 'Month end still takes a week', 'highlight': 'week', 'sub': 'For bookkeepers'},
    'fail': {'heading': 'The usual way', 'lines': ['Spreadsheets drift', 'Exports get lost']},
    'system': {'heading': 'How it works', 'lines': ['Connect the bank feed', 'Review the exceptions', 'Close the month']},
    'lesson': {'text': 'Close from the exceptions, not the inbox.', 'cta': 'See the workflow'},
    'instagram': 'Month end still takes a week.',
    'linkedin': 'Month end still takes a week.',
    'x': 'Month end still takes a week.',
    'hashtags': ['#bookkeeping'],
}


class PackName(unittest.TestCase):
    def test_pack_name_follows_the_brief(self):
        self.assertEqual(icp.pack_name({'output_formats': ['static', 'video']}), 'Static ad · 9:16 video')
        self.assertEqual(icp.pack_name({'output_formats': ['carousel', 'screenshot']}), 'Carousel · Screenshot showcase')
        self.assertEqual(icp.pack_name(None, '1 carousel · 1 video'), '1 carousel · 1 video')


class PreviewKind(unittest.TestCase):
    def test_preview_follows_formats(self):
        self.assertEqual(icp.preview_kind(None), 'video')
        self.assertEqual(icp.preview_kind({'icp': 'saas', 'output_formats': ['carousel', 'screenshot']}), 'image')
        self.assertEqual(icp.preview_kind({'icp': 'saas', 'output_formats': ['video']}), 'video')
        self.assertEqual(icp.preview_kind({'icp': 'local_ecom', 'output_formats': ['video', 'static']}), 'both')


class Files(unittest.TestCase):
    def test_static_review_and_screenshot_are_separate_files(self):
        from PIL import Image
        d = tempfile.mkdtemp(prefix='icp-files-')
        wide = os.path.join(d, 'ui.png')
        tall = os.path.join(d, 'photo.png')
        Image.new('RGB', (900, 520), (20, 30, 50)).save(wide)
        Image.new('RGB', (520, 900), (80, 40, 30)).save(tall)
        static = carousel_v2.render_static('Month end still takes a week', 'For bookkeepers', 'Ledgerly', os.path.join(d, 'ad.png'), wide, '#3B82F6')
        reviews = carousel_v2.render_review(['Closed March without a weekend.', 'The bank feed matched the statement.'], 'Ledgerly', os.path.join(d, 'review'), '#3B82F6')
        shots = carousel_v2.render_screenshots([wide, tall], 'Ledgerly', os.path.join(d, 'shot'), '#3B82F6')
        self.assertTrue(os.path.isfile(static) and os.path.getsize(static) > 1000)
        self.assertEqual(len(reviews), 2)
        self.assertEqual(len(shots), 2)
        self.assertNotEqual(os.path.getsize(static), os.path.getsize(reviews[0]))

    def test_carousel_item_writes_only_selected_artifacts(self):
        core.init_db()
        d = tempfile.mkdtemp(prefix='icp-order-')
        pack = os.path.join(d, 'pack')
        os.makedirs(os.path.join(pack, 'carousel'))
        json.dump(COPY, open(os.path.join(d, 'copy_0.json'), 'w'))
        order = {'id': 'ordtest1'}
        biz = {'profile': {'business_name': 'Ledgerly', 'icp_context': {
            'icp': 'local_ecom', 'output_formats': ['static', 'review'],
            'customer_reviews': 'The serum arrived on time.\nThe scent is light.'}}, 'images': [], 'colors': []}
        ctx = {'wd': d, 'pack': pack, 'acc': '#3B82F6', 'cmap': {'cta': {'comment_keyword': 'INFO'}},
               'bkey': 'ledgerly-test', 'facts': '', 'hooks_this_order': []}
        res = gen.do_carousel_v2(order, biz, ctx, 0, 1, {'topic': 'Offer', 'funnel': 'bofu'}, {})
        names = res['files']
        self.assertTrue(any(x.startswith('static/') and x.endswith('.png') for x in names))
        self.assertTrue(any(x.startswith('review/') and x.endswith('.png') for x in names))
        self.assertFalse(any(x.endswith('.pdf') for x in names))
        self.assertTrue(os.path.isfile(os.path.join(pack, 'static', 'ad01.png')))
        self.assertTrue(os.path.isfile(os.path.join(pack, 'review', 'review1.png')))

    def test_screenshot_without_upload_does_not_invent_a_ui(self):
        core.init_db()
        d = tempfile.mkdtemp(prefix='icp-shot-')
        pack = os.path.join(d, 'pack')
        os.makedirs(os.path.join(pack, 'carousel'))
        json.dump(COPY, open(os.path.join(d, 'copy_0.json'), 'w'))
        biz = {'profile': {'business_name': 'Ledgerly', 'icp_context': {'icp': 'saas', 'output_formats': ['screenshot']}}, 'images': []}
        ctx = {'wd': d, 'pack': pack, 'acc': '#3B82F6', 'cmap': {}, 'bkey': 'ledgerly-shot', 'facts': '', 'hooks_this_order': []}
        res = gen.do_carousel_v2({'id': 'ordtest2'}, biz, ctx, 0, 1, {'topic': 'Product', 'funnel': 'mofu'}, {})
        self.assertIn('screenshot/NEEDS_SCREENSHOT.txt', res['files'])
        self.assertFalse(any(x.endswith('.pdf') for x in res['files']))

    def test_website_images_are_not_used_as_screenshots(self):
        from PIL import Image
        d = tempfile.mkdtemp(prefix='icp-webshot-')
        site = os.path.join(d, 'site.jpg')
        Image.new('RGB', (800, 500), (10, 20, 30)).save(site)
        self.assertEqual(gen.uploaded_photos({'images': [site], 'image_sources': [{'path': site, 'label': 'website'}]}), [])
        self.assertEqual(gen._screenshot_photos({'images': [site], 'script': {'photos': []}}), [])

    def test_image_preview_follows_static_review_and_copy(self):
        from unittest import mock
        from PIL import Image
        d = tempfile.mkdtemp(prefix='icp-preview-')
        af = {'profile': {'business_name': 'Harbor', 'icp_context': {
            'icp': 'local_ecom', 'output_formats': ['static', 'review', 'copy'],
            'main_offer': 'Weekend tasting', 'customer_reviews': 'The tasting was calm and clear.',
            'channel': 'instagram'}}, 'images': [], 'colors': []}
        with mock.patch('core.llm', side_effect=AssertionError('carousel brief should not run')):
            items, cost = gen.make_image_preview('prevfmt', af, d, 1)
        formats = [x['format'] for x in items]
        self.assertEqual(formats, ['static', 'review', 'copy'])
        self.assertTrue(all(os.path.isfile(os.path.join(d, x['image'])) for x in items))
        self.assertEqual(cost, 0)
        self.assertNotIn('carousel', formats)


class Landing(unittest.TestCase):
    def test_primary_path_replaces_old_builder_and_ranking(self):
        html = app.page('mulai_en.html')
        for needle in ('Your pack', 'Pay for this pack', 'Get my free preview', 'id="form-saas"', 'id="form-local"'):
            self.assertIn(needle, html)
        for gone in ('We ranked them', '1. Choose content', 'What are TOFU, MOFU, BOFU?', 'Make the full video',
                     'from one link', 'One link in', 'id="fexp"', 'id="shorts"', 'id="presets"'):
            self.assertNotIn(gone, html)
        self.assertIn('preview_kind', html)
        self.assertIn("syncDraft('saas')", html)
        self.assertIn("syncDraft('local_ecom')", html)
        self.assertIn("class=\"sbf'+(slide(x)?' slide':'')", html)
        self.assertIn('.sbf.slide img', html)
        self.assertIn('preview_id:(window.RACHEL_SREF||\'\')', html)
        self.assertIn('d.icp_context', html)
        self.assertIn('window.syncDraft=syncDraft', html)
        self.assertNotIn('data-m="link"', html)
        self.assertNotIn('class="ptab', html)
        self.assertIn('This path makes a 9:16 video preview from a script', html)
        self.assertIn('The SaaS and local workflows stay the main way to choose formats.', html)
        self.assertNotIn('briefs above', html)
        self.assertIn("ICP==='local_ecom'", html)
        self.assertIn('Product or service photos', html)
        self.assertIn('window.setScriptForm=function', html)
        self.assertIn('image or copy pack $2.99', html)
        self.assertNotIn('Short video $4.99 · Carousel $2.99', html)


class PreviewRestore(unittest.TestCase):
    def test_preview_get_returns_saved_icp_context(self):
        import asyncio
        core.init_db()
        ctx = {'icp': 'saas', 'output_formats': ['carousel', 'screenshot'], 'business_name': 'Buttondown'}
        items = {'items': [{'scene': 1, 'role': 'slide', 'format': 'carousel', 'headline': 'Hi', 'image': 'preview-1.jpg'}],
                 'profile': {'business_name': 'Buttondown', 'icp_context': ctx}, 'preview_kind': 'image'}
        core.db().execute("INSERT INTO previews(id,email,ip_hash,day,source_url,status,created_at,updated_at,script,items) VALUES('icpget01','a@b.co','h','d','https://buttondown.com','done',1,1,'',?)", (json.dumps(items),))
        r = type('R', (), {'match_info': {'id': 'icpget01'}})()
        d = json.loads(asyncio.run(app.api_preview_get(r)).text)
        self.assertEqual(d['preview_kind'], 'image')
        self.assertEqual(d['icp_context']['output_formats'], ['carousel', 'screenshot'])
        self.assertEqual(d['source_url'], 'https://buttondown.com')

    def test_order_without_brief_preview_or_script_is_rejected(self):
        import asyncio
        core.init_db()
        orig = core.checkout_available
        core.checkout_available = lambda: True
        body = {'url': 'https://example.com', 'email': 'buyer@example.com', 'selection': {'poster': 0, 'carousel': 1, 'shorts': []},
                'pay_method': 'card', 'page_lang': 'en'}

        class Req:
            headers = {}
            cookies = {}
            async def json(self):
                return body

        try:
            d = json.loads(asyncio.run(app.api_order_create(Req())).text)
        finally:
            core.checkout_available = orig
        self.assertFalse(d['ok'])
        self.assertIn('brief', d['error'].lower())

    def test_order_page_names_the_brief_formats_and_business(self):
        import asyncio
        core.init_db()
        ctx = icp.clean_context({'icp': 'local_ecom', 'objective': 'promote', 'output_formats': ['video', 'static'],
                                 'business_name': 'Ember Oak', 'description': 'House coffee'})
        snap = {'name': icp.pack_name(ctx), 'icp_context': ctx, 'usd_cents': 798, 'lines': [], 'total_idr': 48000}
        core.db().execute("INSERT OR IGNORE INTO customers(id,email,created_at) VALUES('cpack','buyer@example.com',1)")
        core.db().execute("INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES('bpack','cpack','https://example.com','example.com',?,'[]',1,1)",
                          (json.dumps({'profile': {'business_name': 'example.com', 'icp_context': ctx}}),))
        core.db().execute("""INSERT INTO orders(id,customer_id,business_id,kind,package,package_snapshot,amount_idr,status,pay_provider,pay_expires_at,created_at,updated_at)
                             VALUES('RCH-261216-PACK01','cpack','bpack','one_time','custom',?,48000,'pending_payment','dodo',?,1,1)""",
                          (json.dumps(snap), core.now() + 1800))
        r = type('R', (), {'match_info': {'id': 'RCH-261216-PACK01'}, 'cookies': {}, 'headers': {}})()
        d = json.loads(asyncio.run(app.api_order_get(r)).text)
        self.assertEqual(d['package']['name'], '9:16 video · Static ad')
        self.assertEqual(d['business_name'], 'Ember Oak')
        self.assertEqual(d['amount_label'], '$7.98')
