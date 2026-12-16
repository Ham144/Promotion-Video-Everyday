import os as _os, tempfile as _tf  # test isolation: NEVER touch the live data/shop.db
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app, core, icp, strategy, carousel_v2


class Context(unittest.TestCase):
    def test_clean_rejects_unknown_icp_and_strips_formats(self):
        self.assertIsNone(icp.clean_context({'icp': 'agency'}))
        ctx = icp.clean_context({'icp': 'saas', 'objective': 'Launch!', 'output_formats': ['carousel', 'video', 'poster', 'video'],
                                 'target_audience': 'clinic operators', 'real_metrics': ''})
        self.assertEqual(ctx['objective'], 'launch')
        self.assertEqual(ctx['output_formats'], ['carousel', 'video'])
        self.assertNotIn('real_metrics', ctx)

    def test_profile_keeps_user_facts_and_does_not_invent_metrics(self):
        p = icp.apply_to_profile({'business_name': 'Ledgerly'}, {
            'icp': 'saas', 'business_name': 'Ledgerly', 'target_audience': 'bookkeepers',
            'main_problem': 'month-end takes a week', 'key_capabilities': 'bank feed'})
        self.assertEqual(p['target_audience'], 'bookkeepers')
        self.assertIn('month-end takes a week', p['usp'])
        self.assertNotIn('10x', p['usp'])
        self.assertEqual(p['icp_context']['icp'], 'saas')
        named = icp.apply_to_profile({'business_name': 'Ember & Oak Coffee'}, {'icp': 'local_ecom', 'business_name': 'Ember Oak'})
        self.assertEqual(named['business_name'], 'Ember Oak')

    def test_review_showcase_requires_real_reviews(self):
        ctx = icp.clean_context({'icp': 'local_ecom', 'output_formats': ['review'], 'business_name': 'Dew'})
        self.assertIn('real customer reviews', icp.order_problem(ctx))
        ctx['customer_reviews'] = 'The serum is gentle and arrived on time.'
        self.assertIsNone(icp.order_problem(ctx))


class Pricing(unittest.TestCase):
    def test_formats_map_to_existing_skus_including_saas_video(self):
        snap, err = core.price_selection({'output_formats': ['carousel', 'screenshot']})
        self.assertIsNone(err)
        self.assertEqual(snap['carousel'], 1)
        self.assertEqual(snap['shorts'], [])
        snap, err = core.price_selection({'output_formats': ['video']})
        self.assertIsNone(err)
        self.assertEqual(snap['shorts'], ['bofu'])
        self.assertEqual(snap['carousel'], 0)
        snap, err = core.price_selection({'carousel': 1, 'shorts': ['tofu'], 'output_formats': ['video']})
        self.assertIsNone(err)
        self.assertEqual(snap['carousel'], 1)
        self.assertEqual(snap['shorts'], ['tofu'])

    def test_objective_recommends_but_video_stays_selectable(self):
        self.assertEqual(icp.recommended_formats('saas', 'showcase'), ['carousel', 'screenshot'])
        self.assertIn('video', icp.SAAS_FORMATS)
        self.assertEqual(icp.recommended_formats('local_ecom', 'promote'), ['video', 'static'])


class Prompts(unittest.TestCase):
    def test_saas_prompt_follows_stated_customer_and_keeps_video(self):
        ctx = {'icp': 'saas', 'objective': 'launch', 'target_audience': 'independent clinic owners'}
        car = strategy.carousel_brief_sys(ctx)
        vid = strategy.short_brief_sys('bofu', ctx)
        self.assertIn('independent clinic owners', car)
        self.assertIn('Do not assume the reader is a founder', car)
        self.assertIn('Never invent metrics', car)
        self.assertIn('independent clinic owners', vid)
        self.assertIn('Product launch video', vid)
        self.assertNotIn('local-business retail ad template', vid)
        self.assertIn('Do not use a local-business retail ad template', strategy.short_brief_sys('tofu', {'icp': 'saas'}))

    def test_local_prompt_forbids_fabricated_reviews(self):
        empty = strategy.carousel_brief_sys({'icp': 'local_ecom'})
        filled = strategy.carousel_brief_sys({'icp': 'local_ecom', 'customer_reviews': 'Fast delivery, as described.'})
        self.assertIn('Do not invent reviews', empty)
        self.assertIn('Fast delivery, as described.', filled)
        vid = strategy.short_brief_sys('mofu', {'icp': 'local_ecom'})
        self.assertIn('Native 9:16', vid)
        self.assertIn('Do not fabricate reviews', vid)

    def test_copy_prompt_does_not_assume_founder_reader(self):
        sys = strategy.founder_copy_sys({'target_audience': 'operations managers'})
        self.assertIn('operations managers', sys)
        self.assertIn('Do not assume the reader is a founder', sys)


class Render(unittest.TestCase):
    def test_screenshot_and_review_render_without_crashing(self):
        from PIL import Image
        d = tempfile.mkdtemp(prefix='icp-car-')
        shot = os.path.join(d, 'ui.png')
        Image.new('RGB', (800, 500), (30, 40, 70)).save(shot)
        copy = {'hook': {'kicker': 'Product', 'text': 'Month end still takes a week', 'highlight': 'week', 'sub': 'For bookkeepers'},
                'fail': {'heading': 'The usual way', 'lines': ['Spreadsheets drift', 'Exports get lost']},
                'system': {'heading': 'How it works', 'lines': ['Connect the bank feed', 'Review the exceptions', 'Close the month']},
                'lesson': {'text': 'Close from the exceptions, not the inbox.', 'cta': 'See the workflow'}}
        pngs, pdf = carousel_v2.render(copy, '#3B82F6', 'Ledgerly', os.path.join(d, 'out'), shot, 'ledgerly.test',
                                       screenshot=True, review='Closed March without a weekend.')
        self.assertEqual(len(pngs), 4)
        self.assertTrue(os.path.isfile(pdf))
        self.assertTrue(all(os.path.getsize(p) > 1000 for p in pngs))


class Persistence(unittest.TestCase):
    def test_order_snapshot_keeps_icp_context(self):
        core.init_db()
        ctx = icp.clean_context({'icp': 'saas', 'objective': 'showcase', 'output_formats': ['carousel', 'video'],
                                 'business_name': 'Ledgerly', 'target_audience': 'bookkeepers'})
        snap, err = core.price_selection({'carousel': 1, 'shorts': ['bofu']})
        self.assertIsNone(err)
        snap['icp_context'] = ctx
        blob = json.loads(json.dumps(snap))
        self.assertEqual(blob['icp_context']['output_formats'], ['carousel', 'video'])
        self.assertEqual(blob['icp_context']['target_audience'], 'bookkeepers')

    def test_landing_has_both_workflows_and_citations(self):
        html = app.page('mulai_en.html')
        for needle in ('Create Marketing Content That Fits', 'Built for Founders Building Software.',
                       'Built for Businesses That Sell Products and Services.', 'Research Behind This Recommendation',
                       'localiq.com/blog/small-business-marketing-trends-report-2026', '67.55%',
                       'id="form-saas"', 'id="form-local"', '9:16 product demo or launch video',
                       'creditsRender', 'id="cr_packs"'):
            self.assertIn(needle, html)
        self.assertIn('/mulai/cdn/landing/demo/fishwife/poster.jpg', html)
        self.assertIn('/mulai/cdn/landing/demo/drybarshops/poster.jpg', html)
        self.assertIn('/mulai/cdn/landing/demo/buttondown/video.mp4', html)
        self.assertNotIn('/mulai/demo/dewleaf/', html)
        self.assertNotIn('Tallybird', html)
        self.assertNotIn('Scroll-stopping promo videos', html)
