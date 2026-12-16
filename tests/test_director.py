import os as _os, tempfile as _tf
_os.environ.setdefault("SHOP_DATA_DIR", _tf.mkdtemp(prefix="rachel-test-"))
import asyncio, json, os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app, core, credits, director, gen, icp, motion
assert 'rachel-test-' in core.DB_PATH, core.DB_PATH

FACTS = 'Ledgerly invoice reminder for bookkeepers. Bank feed import. Price $29 per month.'


def profile_llm(messages, max_tokens):
    system = messages[0]['content']
    if 'Business Intelligence Profile' in system:
        return {
            'business_description': 'Ledgerly helps bookkeepers chase invoices.',
            'offering': 'Invoice reminder software for bookkeepers',
            'features': [{'text': 'Bank feed import', 'status': 'verified'},
                         {'text': 'Closes the books 10x faster', 'status': 'verified'}],
            'usps': [{'text': 'Built for bookkeepers', 'status': 'hypothesis'}],
            'differentiators': [{'text': 'Reminder workflow', 'status': 'hypothesis'}],
            'positioning': 'A bookkeeping reminder tool',
            'segments': [{'text': 'Independent bookkeepers', 'status': 'hypothesis'}],
            'competitors': [],
            'benefits': [{'text': 'Fewer unpaid invoices', 'status': 'hypothesis'}],
            'missing': ['No customer reviews were supplied'],
            'assumptions': ['Bookkeepers are the first audience'],
        }
    if 'strategy board' in system:
        saas = 'SaaS customers' in system
        return {
            'icps': [
                {'name': 'Independent bookkeepers', 'characteristics': 'Small practices', 'context': 'Month-end close',
                 'needs': 'Fewer overdue invoices', 'pains': ['Chasing payment by email'], 'triggers': ['A client pays late'],
                 'objections': ['Another tool to learn'], 'awareness': 'problem-aware'},
                {'name': 'Clinic office managers' if saas else 'Weekend regulars', 'characteristics': 'Busy operators',
                 'context': 'They collect payments themselves', 'needs': 'A calmer collection routine',
                 'pains': ['Payment follow-up slips'], 'triggers': ['Month-end'], 'objections': ['No time'],
                 'awareness': 'problem-aware'},
                {'name': 'Founder-led finance teams' if saas else 'Gift buyers', 'characteristics': 'Small teams',
                 'context': 'They need a clear next step', 'needs': 'A repeatable routine',
                 'pains': ['Follow-up is inconsistent'], 'triggers': ['A missed invoice'], 'objections': ['Setup time'],
                 'awareness': 'solution-aware'},
            ],
            'pains': [{'text': 'Invoice follow-up eats the week', 'why': 'The source describes reminders'},
                      {'text': 'Late payment is noticed too late', 'why': 'A buying trigger'}],
            'desires': [{'text': 'A calmer month-end', 'why': 'Functional'},
                        {'text': 'Feeling in control of collections', 'why': 'Emotional'}],
            'angles': [{'text': 'Stop chasing the same invoice twice', 'why': 'Problem'},
                       {'text': 'Show the reminder workflow', 'why': 'Demonstration'}],
            'offers': [{'text': 'Start with the $29 monthly plan', 'why': 'The stated price'},
                       {'text': 'See the bank feed import', 'why': 'Real capability'}],
            'hooks': [{'text': 'The invoice is still unpaid on Friday', 'why': 'Specific'},
                      {'text': 'Bank feed in, reminder out', 'why': 'Demo'}],
            'tones': ['conversational', 'direct-response', 'premium'],
        }
    return {}


class Validation(unittest.TestCase):
    def test_profile_strips_unverified_numbers_and_marks_failed_site(self):
        raw = profile_llm([{'content': 'Business Intelligence Profile'}], 10)
        cleaned = director.clean_profile(raw, FACTS, False)
        blob = json.dumps(cleaned)
        self.assertNotIn('10x', blob)
        self.assertFalse(cleaned['source_analyzed'])
        self.assertEqual(cleaned['competitors'], [])
        self.assertTrue(any('not analyzed' in x.lower() for x in cleaned['missing']))
        self.assertIn('Bank feed import', json.dumps(cleaned['features']))

    def test_profile_needs_an_offering(self):
        self.assertTrue(director.profile_issues({'offering': '', 'business_description': '', 'source_analyzed': True}))

    def test_icp_and_strategy_boards_keep_distinct_segments(self):
        board = director.clean_strategy(profile_llm([{'content': 'strategy board SaaS customers'}], 10), FACTS, 'saas')
        self.assertGreaterEqual(len(board['icps']), 2)
        self.assertNotEqual(board['icps'][0]['name'], board['icps'][1]['name'])
        self.assertFalse(director.strategy_issues(board))
        self.assertIn('problem-aware', board['icps'][0]['awareness'])

    def test_saas_and_local_prompts_differ_without_assuming_developers(self):
        seen = []
        def llm(messages, max_tokens):
            seen.append(messages[0]['content'])
            return profile_llm(messages, max_tokens)
        director.generate_strategy({'products_services': FACTS}, {}, 'saas', llm_fn=llm, facts=FACTS)
        director.generate_strategy({'products_services': 'House coffee and pastries'}, {}, 'local_ecom', llm_fn=llm, facts='House coffee')
        self.assertIn('Do not default to founders', seen[0])
        profile_prompts = []
        def pllm(messages, max_tokens):
            profile_prompts.append(messages[0]['content'])
            return profile_llm(messages, max_tokens)
        director.analyze_profile({'products_services': FACTS}, FACTS, 'saas', llm_fn=pllm)
        director.analyze_profile({'products_services': 'House coffee'}, 'House coffee roasted weekly', 'local_ecom', llm_fn=pllm)
        self.assertIn('developer or founder', profile_prompts[0])
        self.assertIn('local or ecommerce', profile_prompts[1])
        self.assertNotIn('developer or founder', profile_prompts[1])


class Exploration(unittest.TestCase):
    def campaign(self):
        board = director.clean_strategy(profile_llm([{'content': 'strategy board SaaS customers'}], 10), FACTS, 'saas')
        return {
            'id': 'camp1', 'icp': 'saas', 'facts': FACTS, 'profile': {'offering': 'Invoice reminders'},
            'board': board, 'locks': ['hook'],
            'selected': {'icp': 'Independent bookkeepers', 'pain': 'Invoice follow-up eats the week',
                         'desire': 'A calmer month-end', 'angle': 'Stop chasing the same invoice twice',
                         'offer': 'See the bank feed import', 'tone': 'conversational',
                         'hook': 'The invoice is still unpaid on Friday'},
            'history': [], 'formats': ['video'],
        }

    def test_randomize_one_field_keeps_the_rest(self):
        camp = self.campaign()
        def llm(messages, max_tokens):
            return {'options': [{'text': 'Payment reminders slip after lunch', 'why': 'Same audience'}],
                    'pick': 'Payment reminders slip after lunch'}
        before = dict(camp['selected'])
        options, pick = director.regenerate_field(camp, 'pain', llm_fn=llm)
        camp['selected']['pain'] = pick
        self.assertEqual(pick, 'Payment reminders slip after lunch')
        self.assertEqual(camp['selected']['hook'], before['hook'])
        self.assertEqual(camp['selected']['angle'], before['angle'])
        self.assertEqual(camp['selected']['icp'], before['icp'])
        self.assertTrue(options)

    def test_locked_field_is_preserved(self):
        camp = self.campaign()
        with self.assertRaises(ValueError):
            director.regenerate_field(camp, 'hook', llm_fn=lambda *a: {'pick': 'A new hook'})
        def llm(messages, max_tokens):
            return {'icp': 'Clinic office managers', 'pain': 'Payment follow-up slips', 'desire': 'A calmer month-end',
                    'angle': 'Show the reminder workflow', 'offer': 'See the bank feed import',
                    'tone': 'premium', 'hook': 'A replaced hook'}
        out = director.surprise_strategy(camp, llm_fn=llm)
        self.assertEqual(out['hook'], 'The invoice is still unpaid on Friday')
        self.assertEqual(out['tone'], 'premium')
        self.assertEqual(out['icp'], 'Clinic office managers')

    def test_undo_restores_the_previous_selection(self):
        camp = self.campaign()
        director.push_history(camp)
        camp['selected']['angle'] = 'Show the reminder workflow'
        restored = director.undo(camp)
        self.assertEqual(restored['selected']['angle'], 'Stop chasing the same invoice twice')


class ConceptsAndStoryboard(unittest.TestCase):
    def test_three_concepts_must_differ(self):
        concepts = [
            director.clean_concept({'kind': 'problem', 'name': 'Friday unpaid', 'core_idea': 'Show the unpaid invoice on Friday',
                                    'hook': 'Still unpaid', 'cta': 'See the reminder', 'why': 'Names the pain'}, FACTS),
            director.clean_concept({'kind': 'demo', 'name': 'Bank feed', 'core_idea': 'Walk through the bank feed import',
                                    'hook': 'Import the feed', 'cta': 'Watch the import', 'why': 'Shows the product'}, FACTS),
            director.clean_concept({'kind': 'unexpected', 'name': 'Quiet close', 'core_idea': 'A silent month-end with no chase emails',
                                    'hook': 'No chase email', 'cta': 'Try the quiet close', 'why': 'Unexpected frame'}, FACTS),
        ]
        self.assertTrue(director.concepts_differ(concepts))
        same = [dict(concepts[0], kind=k, id=k) for k in ('problem', 'demo', 'unexpected')]
        self.assertFalse(director.concepts_differ(same))

    def test_storyboard_is_cleaned_and_becomes_a_script(self):
        raw = {
            'video_scenes': [
                {'duration': '3s', 'purpose': 'Open on the pain', 'vo': 'The invoice is still unpaid.', 'text': 'Unpaid Friday',
                 'visual': 'A real invoice screen', 'animation': 'Hold', 'transition': 'cut', 'sfx': 'none', 'music': 'low bed'},
                {'duration': '5s', 'purpose': 'Show the product', 'vo': 'Bank feed import starts the reminder.', 'text': 'Bank feed',
                 'visual': 'The import screen', 'animation': 'Reveal', 'transition': 'cut', 'sfx': 'soft click', 'music': 'low bed'},
                {'duration': '4s', 'purpose': 'Close', 'vo': 'Start the monthly plan.', 'text': 'See Ledgerly',
                 'visual': 'Product name', 'animation': 'Hold', 'transition': 'cut', 'sfx': 'none', 'music': 'resolve'},
            ],
            'carousel_slides': [{'headline': 'Friday unpaid', 'copy': 'Reminders from the bank feed', 'visual': 'Product screen',
                                 'layout': 'Headline then screen', 'cta': 'See the plan'}],
            'static': {'headline': 'Unpaid Friday', 'message': 'Reminders from the bank feed', 'hierarchy': 'Headline, screen, CTA',
                       'composition': 'Product screen under the headline', 'cta': 'See the plan'},
        }
        board = director.clean_storyboard(raw, FACTS, ['video', 'carousel', 'static'])
        self.assertEqual(len(board['video']), 3)
        self.assertTrue(board['video'][0]['animation'])
        script = director.as_script(board)
        self.assertEqual(script['mode'], 'storyboard')
        self.assertIn('Scene 1', script['text'])
        self.assertTrue(board['carousel'][0]['headline'])
        self.assertEqual(board['static']['cta'], 'See the plan')

    def test_no_fabricated_discount_survives_when_number_is_absent(self):
        text = director.scrub_claims('Save 40% this week', FACTS)
        self.assertNotIn('40', text)
        self.assertTrue(director.claim_ok('The $29 monthly plan', FACTS))


class PersistenceAndCheckout(unittest.TestCase):
    def setUp(self):
        core.init_db()
        director.ensure_schema()

    def test_campaign_round_trip_and_public_payload_hides_source(self):
        camp = {'id': 'campSave1', 'email': 'a@b.co', 'ip_hash': 'h', 'day': core.today(), 'icp': 'saas',
                'source_url': 'https://ledgerly.example', 'facts': FACTS, 'source_text': 'secret source text',
                'profile': {'offering': 'Reminders'}, 'selected': {'icp': 'Bookkeepers'}, 'formats': ['carousel']}
        director.save(camp)
        loaded = director.load('campSave1')
        self.assertEqual(loaded['selected']['icp'], 'Bookkeepers')
        public = director.public_campaign({'id': 'campSave1', 'data': json.dumps(loaded)})
        self.assertNotIn('facts', public)
        self.assertNotIn('source_text', public)
        snap = director.snapshot_for_order(loaded)
        self.assertEqual(snap['selected']['icp'], 'Bookkeepers')
        applied = director.apply_to_profile({'business_name': 'Ledgerly'}, loaded)
        self.assertIn('APPROVED CAMPAIGN STRATEGY', applied['campaign_note'])
        self.assertIn('APPROVED CAMPAIGN STRATEGY', gen.brief(applied))

    def test_preview_context_keeps_campaign_id(self):
        ctx = icp.clean_context({'icp': 'saas', 'output_formats': ['carousel'], 'business_name': 'Ledgerly',
                                 'campaign_id': 'campSave1'})
        self.assertEqual(ctx['campaign_id'], 'campSave1')

    def test_order_snapshot_keeps_campaign_and_existing_prices(self):
        camp = {'id': 'campOrd1', 'selected': {'angle': 'Show the reminder workflow'},
                'concept': {'name': 'Bank feed', 'core_idea': 'Walk through the import'},
                'storyboard': {'video': None}, 'formats': ['carousel'], 'creative_direction': {'palette_style': 'paper'}}
        director.save(dict(camp, day=core.today(), email='', ip_hash='h'))
        snap, err = core.price_selection({'carousel': 1, 'shorts': []})
        self.assertIsNone(err)
        snap['campaign'] = director.snapshot_for_order(director.load('campOrd1'))
        blob = json.loads(json.dumps(snap))
        self.assertEqual(blob['campaign']['concept']['name'], 'Bank feed')
        self.assertEqual(credits.costs()['carousel'], 20)
        self.assertEqual(credits.costs()['short'], 50)

    def test_creative_direction_uses_existing_renderer_styles(self):
        direction = director.creative_direction({'tone': 'premium'}, {'visual': 'Real product screen, large type'})
        self.assertIn(direction['palette_style'], motion.PALETTE_STYLES)
        self.assertIn(direction['pace'], motion.PACES)
        self.assertIn(direction['hook_style'], motion.HOOK_STYLES)

    def test_campaign_create_rejects_unreadable_site_without_description(self):
        core.init_db()
        token = app.form_token_new()
        time.sleep(3.1)

        class Req:
            headers = {}
            cookies = {}
            content_length = 200
            remote = '127.0.0.1'
            def clone(self, **kw):
                return self
            async def json(self):
                return {'icp': 'saas', 'url': 'https://example.invalid', 'form_token': token, 'website': ''}

        async def boom(url, sem=None):
            raise app.autofill.AutofillError('unreadable')

        with mock.patch('autofill.collect', boom):
            d = json.loads(asyncio.run(app.api_campaign_create(Req())).text)
        self.assertFalse(d['ok'])
        self.assertTrue(d.get('needs_info'))
        self.assertIn('could not be read', d['error'])

    def test_landing_exposes_the_director_without_dropping_citations(self):
        html = app.page('mulai_en.html')
        for needle in ('Read my site', "Who it's for", 'The idea', 'Free preview', 'Use this customer', 'See the free preview',
                       'id="dir"', 'Research Behind This Recommendation', 'localiq.com/blog/small-business-marketing-trends-report-2026',
                       'campaign_id:(window.SAHIRA_CAMPAIGN', 'image or copy pack $2.99'):
            self.assertIn(needle, html)
        self.assertIn('if(objs.some(x=>x[0]===keepObj)) o.value=keepObj', html)
        self.assertIn('[hidden]{display:none!important}', html)
        self.assertIn('id="dir_photos_label"', html)
        self.assertIn('Product or service photos', html)
        self.assertIn('Product screenshots', html)
        self.assertIn('This step is not charged.', html)
        self.assertIn('Sahira reads the name and the offer from this page.', html)
        self.assertIn('Where you will post it.', html)
        self.assertNotIn('Understand this business', html)
        self.assertNotIn('Randomize ICP', html)
        self.assertNotIn('Surprise me', html)
        self.assertIn('Add a name or description only if the website cannot supply them', html)
        self.assertIn('Product or business name <span class="muted">(optional)</span>', html)
        self.assertIn('Short description <span class="muted">(optional)</span>', html)
        self.assertIn('id="dir_optional"', html)
        self.assertIn('The SaaS and local workflows stay the main way to choose formats.', html)
        self.assertNotIn('The SaaS and local briefs above stay the main way to choose formats.', html)
        self.assertNotIn('Screenshots or product photos', html)
        self.assertNotIn('OPENROUTER', html)
        self.assertNotIn('api_key', html.lower())
