"""Sahira creative director: business intelligence, strategy exploration, concepts, and storyboards.

One engine for both Sahira ICPs. Facts stay labeled. Hypotheses stay labeled.
Campaigns are stored as JSON so preview and paid generation can reuse the approved decisions.
"""
import json, re, time
import core, strategy

FIELDS = ('icp', 'pain', 'desire', 'angle', 'offer', 'tone', 'hook')
TONES = ('bold', 'conversational', 'premium', 'educational', 'playful', 'emotional', 'direct-response', 'minimalist')
CONCEPT_KINDS = (
    ('problem', 'Problem-driven storytelling'),
    ('demo', 'Product demonstration'),
    ('unexpected', 'Unexpected creative approach'),
)
TONE_STYLE = {
    'premium': {'palette_style': 'midnight', 'pace': 'calm', 'hook_style': 'pov'},
    'minimalist': {'palette_style': 'paper', 'pace': 'calm', 'hook_style': 'pov'},
    'educational': {'palette_style': 'paper', 'pace': 'calm', 'hook_style': 'question'},
    'playful': {'palette_style': 'brand_bold', 'pace': 'snappy', 'hook_style': 'question'},
    'bold': {'palette_style': 'brand_bold', 'pace': 'snappy', 'hook_style': 'bold_claim'},
    'direct-response': {'palette_style': 'brand_bold', 'pace': 'snappy', 'hook_style': 'pain'},
    'emotional': {'palette_style': 'duotone', 'pace': 'calm', 'hook_style': 'pov'},
    'conversational': {'palette_style': 'duotone', 'pace': 'calm', 'hook_style': 'question'},
}


def _s(v, n=400):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


def ensure_schema():
    core.db().execute(
        'CREATE TABLE IF NOT EXISTS campaigns ('
        'id TEXT PRIMARY KEY, email TEXT, ip_hash TEXT, day TEXT NOT NULL, icp TEXT, source_url TEXT, '
        'data TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)')
    core.db().execute('CREATE INDEX IF NOT EXISTS ix_campaigns_day ON campaigns(day, ip_hash)')


def facts_text(profile, source_text=''):
    p = profile or {}
    parts = [source_text or '']
    for k in ('business_name', 'industry', 'products_services', 'usp', 'target_audience', 'cta_contact', 'location', 'brand_brief_text'):
        parts.append(_s(p.get(k), 800))
    return ' '.join(parts)


def claim_ok(text, facts):
    """True when every number in text is present in the verified facts."""
    import motion
    return motion.number_verified(text or '', facts or '')


def scrub_claims(text, facts):
    text = strategy.scrub(_s(text, 500))
    if text and not claim_ok(text, facts):
        text = re.sub(r'\d[\d.,%]*', '', text)
        text = re.sub(r'\s{2,}', ' ', text).strip(' ,;:-')
    return text


def _item(raw, facts, keys):
    if isinstance(raw, str):
        raw = {'text': raw}
    if not isinstance(raw, dict):
        return None
    out = {}
    for k in keys:
        out[k] = scrub_claims(raw.get(k), facts) if k in ('text', 'name', 'hook', 'pain', 'desire', 'angle', 'offer') else _s(raw.get(k), 400)
    label = out.get('text') or out.get('name') or out.get('hook') or out.get('pain') or out.get('angle')
    if not label:
        return None
    status = str(raw.get('status') or 'hypothesis').lower()
    out['status'] = 'verified' if status == 'verified' else 'hypothesis'
    if raw.get('why'):
        out['why'] = scrub_claims(raw.get('why'), facts)
    return out


def clean_profile(raw, facts, source_ok):
    raw = raw if isinstance(raw, dict) else {}
    def fact_list(key, n=6):
        out = []
        for x in raw.get(key) or []:
            item = _item(x, facts, ('text', 'status', 'why'))
            if item:
                out.append(item)
        return out[:n]
    profile = {
        'business_description': scrub_claims(raw.get('business_description'), facts),
        'offering': scrub_claims(raw.get('offering'), facts),
        'features': fact_list('features', 8),
        'usps': fact_list('usps', 6),
        'differentiators': fact_list('differentiators', 6),
        'positioning': scrub_claims(raw.get('positioning'), facts),
        'segments': fact_list('segments', 6),
        'competitors': fact_list('competitors', 5) if source_ok else [],
        'benefits': fact_list('benefits', 6),
        'missing': [_s(x, 180) for x in (raw.get('missing') or []) if _s(x)][:8],
        'assumptions': [_s(x, 220) for x in (raw.get('assumptions') or []) if _s(x)][:8],
        'source_analyzed': bool(source_ok),
    }
    if not source_ok:
        profile['missing'] = list(dict.fromkeys(profile['missing'] + ['The website was not analyzed. Add a description or a link that opens.']))
    return profile


def profile_issues(profile):
    why = []
    if not _s((profile or {}).get('offering')) and not _s((profile or {}).get('business_description')):
        why.append('Sahira could not tell what this business sells.')
    if not (profile or {}).get('source_analyzed') and not _s((profile or {}).get('business_description')):
        why.append('The website was not analyzed. Add a short description before strategy is generated.')
    return why


def clean_icp(raw, facts):
    raw = raw if isinstance(raw, dict) else {}
    name = scrub_claims(raw.get('name') or raw.get('segment'), facts)
    if not name:
        return None
    return {
        'name': name[:80],
        'characteristics': scrub_claims(raw.get('characteristics'), facts),
        'context': scrub_claims(raw.get('context'), facts),
        'needs': scrub_claims(raw.get('needs'), facts),
        'pains': [scrub_claims(x, facts) for x in (raw.get('pains') or []) if scrub_claims(x, facts)][:4],
        'triggers': [scrub_claims(x, facts) for x in (raw.get('triggers') or []) if scrub_claims(x, facts)][:4],
        'objections': [scrub_claims(x, facts) for x in (raw.get('objections') or []) if scrub_claims(x, facts)][:4],
        'awareness': _s(raw.get('awareness'), 40) or 'problem-aware',
        'status': 'hypothesis',
    }


def clean_strategy(raw, facts, icp_kind):
    raw = raw if isinstance(raw, dict) else {}
    icps = [x for x in (clean_icp(i, facts) for i in (raw.get('icps') or [])) if x][:5]
    def texts(key, n=6):
        out = []
        for x in raw.get(key) or []:
            item = _item(x if isinstance(x, dict) else {'text': x, 'status': 'hypothesis'}, facts, ('text', 'status', 'why'))
            if item:
                out.append(item)
        return out[:n]
    tones = []
    for t in raw.get('tones') or []:
        name = _s(t.get('name') if isinstance(t, dict) else t, 40).lower()
        if name in TONES and name not in tones:
            tones.append(name)
    if not tones:
        tones = ['conversational', 'direct-response', 'premium'] if icp_kind == 'saas' else ['conversational', 'direct-response', 'playful']
    return {
        'icps': icps,
        'pains': texts('pains'),
        'desires': texts('desires'),
        'angles': texts('angles'),
        'offers': texts('offers'),
        'hooks': texts('hooks'),
        'tones': tones,
    }


def strategy_issues(board):
    why = []
    if len(board.get('icps') or []) < 2:
        why.append('Need at least two distinct audience segments.')
    if len(board.get('angles') or []) < 2:
        why.append('Need at least two marketing angles.')
    if len(board.get('hooks') or []) < 2:
        why.append('Need at least two hooks.')
    return why


def clean_concept(raw, facts, kind_hint=''):
    raw = raw if isinstance(raw, dict) else {}
    name = scrub_claims(raw.get('name'), facts)
    idea = scrub_claims(raw.get('core_idea'), facts)
    if not name or not idea:
        return None
    kind = _s(raw.get('kind') or kind_hint, 32).lower()
    return {
        'id': _s(raw.get('id'), 24) or kind or 'concept',
        'kind': kind,
        'name': name[:80],
        'core_idea': idea,
        'icp': scrub_claims(raw.get('icp'), facts),
        'pain': scrub_claims(raw.get('pain'), facts),
        'angle': scrub_claims(raw.get('angle'), facts),
        'message': scrub_claims(raw.get('message'), facts),
        'hook': scrub_claims(raw.get('hook'), facts),
        'narrative': scrub_claims(raw.get('narrative'), facts),
        'emotion': scrub_claims(raw.get('emotion'), facts),
        'visual': scrub_claims(raw.get('visual'), facts),
        'format': _s(raw.get('format'), 40),
        'cta': scrub_claims(raw.get('cta'), facts),
        'why': scrub_claims(raw.get('why'), facts),
    }


def concepts_differ(concepts):
    ideas = [strategy.norm_hook(c.get('core_idea') or '') for c in concepts]
    kinds = [c.get('kind') for c in concepts]
    if len(concepts) < 3:
        return False
    if len(set(kinds)) < 3:
        return False
    return len(set(ideas)) == len(ideas) and not any(strategy.similar(a.get('core_idea'), b.get('core_idea')) for i, a in enumerate(concepts) for b in concepts[i + 1:])


def clean_storyboard(raw, facts, formats):
    raw = raw if isinstance(raw, dict) else {}
    formats = formats or []
    out = {'formats': formats, 'video': None, 'carousel': None, 'static': None, 'copy': None}
    if 'video' in formats or not formats:
        scenes = []
        for i, sc in enumerate(raw.get('video_scenes') or raw.get('scenes') or []):
            if not isinstance(sc, dict):
                continue
            scenes.append({
                'n': i + 1,
                'duration': _s(sc.get('duration'), 12) or '4s',
                'purpose': scrub_claims(sc.get('purpose') or sc.get('role'), facts),
                'vo': scrub_claims(sc.get('vo'), facts),
                'text': scrub_claims(sc.get('text'), facts),
                'visual': scrub_claims(sc.get('visual'), facts),
                'animation': scrub_claims(sc.get('animation'), facts),
                'transition': scrub_claims(sc.get('transition'), facts),
                'sfx': scrub_claims(sc.get('sfx'), facts),
                'music': scrub_claims(sc.get('music'), facts),
            })
        if len(scenes) >= 3:
            out['video'] = scenes[:7]
    if any(f in formats for f in ('carousel', 'screenshot', 'review')) or not formats:
        slides = []
        for i, sl in enumerate(raw.get('carousel_slides') or []):
            if not isinstance(sl, dict):
                continue
            slides.append({
                'n': i + 1,
                'headline': scrub_claims(sl.get('headline'), facts),
                'copy': scrub_claims(sl.get('copy'), facts),
                'visual': scrub_claims(sl.get('visual'), facts),
                'layout': scrub_claims(sl.get('layout'), facts),
                'cta': scrub_claims(sl.get('cta'), facts),
            })
        if slides:
            out['carousel'] = slides[:6]
    if 'static' in formats or not formats:
        st = raw.get('static') if isinstance(raw.get('static'), dict) else {}
        if st:
            out['static'] = {k: scrub_claims(st.get(k), facts) for k in ('headline', 'message', 'hierarchy', 'composition', 'cta')}
    if any(f in formats for f in ('copy', 'outreach')):
        out['copy'] = scrub_claims(raw.get('copy'), facts)
    return out


def as_script(storyboard):
    scenes = (storyboard or {}).get('video') or []
    if not scenes:
        return None
    return {
        'v': 1, 'mode': 'storyboard', 'lang': 'en', 'script_lang': 'en', 'photos': [],
        'scenes': [{'visual': s.get('visual') or '', 'text': s.get('text') or '', 'vo': s.get('vo') or ''} for s in scenes],
        'text': '\n'.join('Scene %d: %s. Text: %s. VO: %s' % (s['n'], s.get('visual') or '', s.get('text') or '', s.get('vo') or '') for s in scenes),
    }


def creative_direction(selected, concept):
    tone = _s((selected or {}).get('tone'), 40).lower()
    style = dict(TONE_STYLE.get(tone) or TONE_STYLE['conversational'])
    style.update({
        'tone': tone or 'conversational',
        'visual_style': _s((concept or {}).get('visual'), 240),
        'typography': 'Large readable headlines, high contrast, no decorative type that clips.',
        'motion': 'Purposeful motion only: one transition language, no random effects.',
        'product_demo': 'Show the real product, screenshot, or service. Do not invent UI.',
        'sound': 'Light bed under the voice. No fake crowd or invented testimonial audio.',
    })
    return style


def qa_report(campaign):
    sel = campaign.get('selected') or {}
    concept = campaign.get('concept') or {}
    facts = campaign.get('facts') or ''
    checks = []
    def add(name, ok, detail):
        checks.append({'check': name, 'ok': bool(ok), 'detail': detail})
    add('icp_match', bool(sel.get('icp')) and (not concept or sel.get('icp') in json.dumps(concept)), 'Concept should stay with the selected audience.')
    add('angle_present', bool(sel.get('angle')), 'A marketing angle is selected.')
    add('hook_present', bool(sel.get('hook') or concept.get('hook')), 'A hook is selected.')
    board = campaign.get('storyboard') or {}
    claim_bits = [concept.get(k) for k in ('name', 'core_idea', 'hook', 'message', 'cta')]
    for scene in board.get('video') or []:
        claim_bits.extend([scene.get('vo'), scene.get('text'), scene.get('purpose')])
    for slide in board.get('carousel') or []:
        claim_bits.extend([slide.get('headline'), slide.get('copy'), slide.get('cta')])
    static = board.get('static') or {}
    claim_bits.extend([static.get('headline'), static.get('message'), static.get('cta'), board.get('copy')])
    add('no_unverified_numbers', claim_ok(' '.join(str(x or '') for x in claim_bits), facts), 'Numbers must already exist in the business facts.')
    add('cta_present', bool(concept.get('cta') or sel.get('offer')), 'A next step is present.')
    add('concept_selected', bool(concept.get('name')), 'A creative concept is approved.')
    return {'ok': all(c['ok'] for c in checks), 'checks': checks}


def snapshot_for_order(campaign):
    if not campaign:
        return None
    return {
        'id': campaign.get('id'),
        'profile': campaign.get('profile'),
        'selected': campaign.get('selected'),
        'concept': campaign.get('concept'),
        'storyboard': campaign.get('storyboard'),
        'creative_direction': campaign.get('creative_direction'),
        'qa': campaign.get('qa'),
        'formats': campaign.get('formats') or [],
    }


def apply_to_profile(profile, campaign):
    p = dict(profile or {})
    snap = snapshot_for_order(campaign)
    if not snap:
        return p
    p['campaign'] = snap
    sel = snap.get('selected') or {}
    if sel.get('icp'):
        p['target_audience'] = sel['icp']
    if snap.get('creative_direction'):
        p['creative_direction'] = snap['creative_direction']
    if snap.get('storyboard'):
        p['campaign_storyboard'] = snap['storyboard']
    note = strategy_note(campaign)
    if note:
        p['campaign_note'] = note
    return p


def strategy_note(campaign):
    if not campaign:
        return ''
    sel = campaign.get('selected') or {}
    concept = campaign.get('concept') or {}
    lines = ['APPROVED CAMPAIGN STRATEGY (follow it; do not invent facts):']
    for k in FIELDS:
        if sel.get(k):
            lines.append('- %s: %s' % (k, sel[k]))
    if concept:
        lines.append('- Concept: %s. %s' % (concept.get('name'), concept.get('core_idea')))
        if concept.get('hook'):
            lines.append('- Concept hook: ' + concept['hook'])
        if concept.get('cta'):
            lines.append('- CTA: ' + concept['cta'])
    direction = campaign.get('creative_direction') or {}
    if direction:
        lines.append('- Creative direction: tone %s, palette %s, pace %s. %s' % (
            direction.get('tone'), direction.get('palette_style'), direction.get('pace'), direction.get('product_demo')))
    lines.append('- Verified facts only. Hypotheses are not proof.')
    return '\n'.join(lines)[:2400]


def icp_from_campaign(campaign, base=None):
    base = dict(base or {})
    if not campaign:
        return base or None
    base['icp'] = campaign.get('icp') or base.get('icp')
    base['business_name'] = campaign.get('business_name') or base.get('business_name')
    base['description'] = campaign.get('description') or base.get('description')
    sel = campaign.get('selected') or {}
    if sel.get('icp'):
        base['target_audience'] = sel['icp']
    if sel.get('pain'):
        base['main_problem'] = sel['pain']
    if campaign.get('formats'):
        base['output_formats'] = campaign['formats']
    if campaign.get('channel'):
        base['channel'] = campaign['channel']
    if campaign.get('objective'):
        base['objective'] = campaign['objective']
    if campaign.get('reviews'):
        base['customer_reviews'] = campaign['reviews']
    base['campaign_id'] = campaign.get('id')
    return base


def _llm(llm_fn, system, user, max_tokens=2200):
    if llm_fn:
        return llm_fn([{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], max_tokens)
    model = core.cfg()['models']['preview_text']
    data, _usage = core.llm(model, [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                            'preview', 'campaign', max_tokens=max_tokens, temperature=0.55)
    return data


def analyze_profile(profile, source_text, icp_kind, llm_fn=None):
    facts = facts_text(profile, source_text)
    source_ok = len(_s(source_text, 5000)) >= 80 or len(_s((profile or {}).get('products_services'), 700)) >= 25
    system = (
        'You are Sahira, a marketing creative director. Build a Business Intelligence Profile. '
        'Reply ONLY with JSON: {"business_description":"","offering":"","features":[{"text":"","status":"verified|hypothesis"}],'
        '"usps":[{"text":"","status":"verified|hypothesis"}],"differentiators":[{"text":"","status":"verified|hypothesis"}],'
        '"positioning":"","segments":[{"text":"","status":"hypothesis"}],"competitors":[{"text":"","status":"verified|hypothesis"}],'
        '"benefits":[{"text":"","status":"verified|hypothesis"}],"missing":[""],"assumptions":[""]}. '
        'Mark a point verified only when the source states it. Otherwise mark hypothesis. '
        'Never invent capabilities, testimonials, statistics, prices, or competitive advantages. '
        'If competitors are not evidenced, return an empty competitors list. '
        + ('This is a SaaS product. Do not assume the customer is a developer or founder unless the source says so. '
           if icp_kind == 'saas' else
           'This is a local or ecommerce business. Use the real offer. Do not invent reviews. ')
        + strategy.HONESTY_RULE)
    user = 'ICP: %s\nPROFILE:\n%s\nSOURCE TEXT:\n%s' % (icp_kind, json.dumps(profile or {}, ensure_ascii=False)[:4000], _s(source_text, 5000))
    raw = _llm(llm_fn, system, user, 1800)
    return clean_profile(raw, facts, source_ok), facts


def generate_strategy(profile, bi, icp_kind, llm_fn=None, avoid=None, facts=None):
    facts = facts or facts_text(profile)
    system = (
        'You are Sahira. Generate a marketing strategy board. Reply ONLY with JSON: '
        '{"icps":[{"name":"","characteristics":"","context":"","needs":"","pains":[""],"triggers":[""],"objections":[""],"awareness":""}],'
        '"pains":[{"text":"","why":""}],"desires":[{"text":"","why":""}],'
        '"angles":[{"text":"","why":""}],"offers":[{"text":"","why":""}],'
        '"hooks":[{"text":"","why":""}],"tones":["conversational"]}. '
        'Create at least 3 distinct ICPs. Do not assume one audience. '
        'Angles must fit THIS product. Offers must use only the real offer. No invented discounts, guarantees, or scarcity. '
        'Tones must be from: ' + ', '.join(TONES) + '. '
        + ('SaaS customers may be enterprise, SMB, consumer, or technical. Do not default to founders. '
           if icp_kind == 'saas' else
           'Local and ecommerce customers buy for trust, convenience, and the real offer. Use supplied reviews only if present. ')
        + strategy.HONESTY_RULE)
    user = 'BUSINESS PROFILE:\n%s\nINTELLIGENCE:\n%s\nAVOID REPEATING:\n%s' % (
        json.dumps(profile or {}, ensure_ascii=False)[:2500], json.dumps(bi or {}, ensure_ascii=False)[:3500], json.dumps(avoid or [])[:800])
    raw = _llm(llm_fn, system, user, 2400)
    return clean_strategy(raw, facts, icp_kind)


def regenerate_field(campaign, field, llm_fn=None):
    if field not in FIELDS:
        raise ValueError('Unknown strategy field.')
    if field in (campaign.get('locks') or []):
        raise ValueError('That field is locked.')
    facts = campaign.get('facts') or ''
    selected = dict(campaign.get('selected') or {})
    system = (
        'Regenerate ONE strategy field only. Keep it coherent with the locked selections. '
        'Reply ONLY with JSON {"options":[{"text":"","why":""}], "pick":""}. '
        'Do not invent discounts, reviews, metrics, or product capabilities. ' + strategy.HONESTY_RULE)
    user = 'FIELD: %s\nKEEP THESE SELECTIONS:\n%s\nBUSINESS:\n%s\nCURRENT OPTIONS:\n%s' % (
        field, json.dumps(selected, ensure_ascii=False), json.dumps(campaign.get('profile') or {}, ensure_ascii=False)[:2500],
        json.dumps((campaign.get('board') or {}).get(field + 's' if field != 'icp' else 'icps') or [], ensure_ascii=False)[:1500])
    raw = _llm(llm_fn, system, user, 1200)
    options = []
    for x in (raw.get('options') if isinstance(raw, dict) else []) or []:
        item = _item(x, facts, ('text', 'why', 'status'))
        if item:
            options.append(item)
    pick = scrub_claims((raw or {}).get('pick') if isinstance(raw, dict) else '', facts)
    current = _s((campaign.get('selected') or {}).get(field), 300)
    fresh = [o['text'] for o in options if o.get('text') and o['text'] != current]
    if pick == current and fresh:
        pick = fresh[0]
    if not pick and fresh:
        pick = fresh[0]
    if not pick and options:
        pick = options[0]['text']
    if not pick:
        raise ValueError('No new alternative was generated.')
    return options[:4], pick


def surprise_strategy(campaign, llm_fn=None):
    locks = set(campaign.get('locks') or [])
    selected = dict(campaign.get('selected') or {})
    system = (
        'Create one coherent strategy combination. Reply ONLY with JSON '
        '{"icp":"","pain":"","desire":"","angle":"","offer":"","tone":"","hook":""}. '
        'The pain, desire, angle, and hook must fit the ICP. Do not invent offers or proof. ' + strategy.HONESTY_RULE)
    user = 'LOCKED, do not change: %s\nCURRENT: %s\nBOARD: %s' % (
        json.dumps(sorted(locks)), json.dumps(selected), json.dumps(campaign.get('board') or {}, ensure_ascii=False)[:3000])
    raw = _llm(llm_fn, system, user, 900)
    raw = raw if isinstance(raw, dict) else {}
    out = dict(selected)
    facts = campaign.get('facts') or ''
    for field in FIELDS:
        if field in locks:
            continue
        val = scrub_claims(raw.get(field), facts)
        if field == 'tone':
            val = _s(raw.get('tone'), 40).lower()
            if val not in TONES:
                continue
        if val:
            out[field] = val
    return out


def generate_concepts(campaign, llm_fn=None):
    facts = campaign.get('facts') or ''
    system = (
        'Create THREE genuinely different creative concepts. Reply ONLY with JSON {"concepts":[3 objects]} '
        'each {"kind":"problem|demo|unexpected","name":"","core_idea":"","icp":"","pain":"","angle":"","message":"",'
        '"hook":"","narrative":"","emotion":"","visual":"","format":"","cta":"","why":""}. '
        'Concept 1 is problem-driven storytelling. Concept 2 is a product or service demonstration. '
        'Concept 3 is an unexpected approach. They must not be paraphrases. '
        'Use only real product facts. No fake UI, no invented reviews. ' + strategy.HONESTY_RULE)
    user = 'ICP KIND: %s\nSELECTED: %s\nPROFILE: %s\nFORMATS: %s' % (
        campaign.get('icp'), json.dumps(campaign.get('selected') or {}), json.dumps(campaign.get('profile') or {})[:2500],
        ', '.join(campaign.get('formats') or []))
    raw = _llm(llm_fn, system, user, 2200)
    concepts = []
    for i, item in enumerate((raw.get('concepts') if isinstance(raw, dict) else []) or []):
        kind = CONCEPT_KINDS[i][0] if i < 3 else ''
        c = clean_concept(item, facts, kind)
        if c:
            c['id'] = kind or c['id']
            c['kind'] = kind or c['kind']
            concepts.append(c)
    return concepts[:3]


def improve_concept(campaign, concept, instruction, llm_fn=None):
    facts = campaign.get('facts') or ''
    system = ('Improve the selected concept without changing its kind. Reply ONLY with one concept JSON object. '
              'Do not invent claims. ' + strategy.HONESTY_RULE)
    user = 'INSTRUCTION: %s\nCONCEPT: %s\nSELECTED: %s' % (_s(instruction, 400), json.dumps(concept), json.dumps(campaign.get('selected') or {}))
    raw = _llm(llm_fn, system, user, 900)
    improved = clean_concept(raw, facts, (concept or {}).get('kind'))
    if not improved:
        raise ValueError('The concept could not be improved.')
    improved['id'] = (concept or {}).get('id') or improved['id']
    return improved


def generate_storyboard(campaign, llm_fn=None):
    facts = campaign.get('facts') or ''
    formats = campaign.get('formats') or []
    system = (
        'Write a production storyboard for the approved concept. Do not reuse one rigid arc for every campaign. '
        'Reply ONLY with JSON {"video_scenes":[{"duration":"","purpose":"","vo":"","text":"","visual":"","animation":"","transition":"","sfx":"","music":""}],'
        '"carousel_slides":[{"headline":"","copy":"","visual":"","layout":"","cta":""}],'
        '"static":{"headline":"","message":"","hierarchy":"","composition":"","cta":""},"copy":""}. '
        'Use real product visuals only. No fabricated UI or claims. ' + strategy.HONESTY_RULE)
    user = 'FORMATS: %s\nCONCEPT: %s\nDIRECTION: %s\nSELECTED: %s\nPROFILE: %s' % (
        ', '.join(formats), json.dumps(campaign.get('concept') or {}), json.dumps(campaign.get('creative_direction') or {}),
        json.dumps(campaign.get('selected') or {}), json.dumps(campaign.get('profile') or {})[:2000])
    raw = _llm(llm_fn, system, user, 2400)
    board = clean_storyboard(raw, facts, formats)
    if 'video' in formats and not board.get('video'):
        raise ValueError('The video storyboard was incomplete.')
    if any(f in formats for f in ('carousel', 'static', 'screenshot', 'review', 'copy', 'outreach')) and not (board.get('carousel') or board.get('static') or board.get('copy')):
        raise ValueError('The slide or copy storyboard was incomplete.')
    return board


def public_campaign(row):
    data = json.loads(row['data'])
    data['id'] = row['id']
    data.pop('facts', None)
    data.pop('source_text', None)
    return data


def save(campaign):
    ensure_schema()
    now = core.now()
    campaign['updated_at'] = now
    core.db().execute(
        'INSERT INTO campaigns(id,email,ip_hash,day,icp,source_url,data,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?) '
        'ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, email=excluded.email',
        (campaign['id'], campaign.get('email') or '', campaign.get('ip_hash') or '', campaign.get('day') or core.today(),
         campaign.get('icp') or '', campaign.get('source_url') or '', json.dumps(campaign, ensure_ascii=False),
         campaign.get('created_at') or now, now))
    return campaign


def load(cid):
    ensure_schema()
    row = core.db().execute('SELECT * FROM campaigns WHERE id=?', (cid,)).fetchone()
    if not row:
        return None
    data = json.loads(row['data'])
    data['id'] = row['id']
    return data


def push_history(campaign):
    hist = list(campaign.get('history') or [])
    hist.append({
        'selected': dict(campaign.get('selected') or {}),
        'locks': list(campaign.get('locks') or []),
        'concept': campaign.get('concept'),
        'formats': list(campaign.get('formats') or []),
    })
    campaign['history'] = hist[-12:]


def undo(campaign):
    hist = list(campaign.get('history') or [])
    if not hist:
        return campaign
    prev = hist.pop()
    campaign['history'] = hist
    campaign['selected'] = prev.get('selected') or {}
    campaign['locks'] = prev.get('locks') or []
    campaign['concept'] = prev.get('concept')
    campaign['formats'] = prev.get('formats') or campaign.get('formats') or []
    return campaign
