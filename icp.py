"""Dual-ICP workflow helpers for Sahira.

One content engine, two entry workflows. ICP context is stored in JSON
(package_snapshot + businesses.profile). No schema migration.
Formats map onto the existing priced SKUs: image/copy packs -> carousel, video -> short.
"""
import re

SAAS_FORMATS = ('carousel', 'screenshot', 'video', 'copy', 'outreach', 'static')
LOCAL_FORMATS = ('video', 'static', 'carousel', 'review')
IMAGE_FORMATS = {'carousel', 'screenshot', 'static', 'review', 'copy', 'outreach', 'showcase'}
VIDEO_FORMATS = {'video', 'short', 'demo'}

# Objective recommends; the user may still select any supported format.
RECOMMEND = {
    'saas': {
        'showcase': ('carousel', 'screenshot'),
        'explain': ('carousel', 'screenshot'),
        'launch': ('carousel', 'video', 'copy'),
        'promote': ('carousel', 'video', 'copy'),
        'authority': ('carousel', 'copy'),
        'outreach': ('outreach', 'screenshot'),
    },
    'local_ecom': {
        'promote': ('video', 'static'),
        'explain': ('carousel', 'video'),
        'reviews': ('review', 'carousel'),
    },
}


def _s(v, n):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


def clean_context(raw):
    """Sanitize optional dual-ICP workflow context. Returns dict or None."""
    if not isinstance(raw, dict):
        return None
    icp = str(raw.get('icp') or '').strip().lower()
    if icp not in ('saas', 'local_ecom'):
        return None
    allowed = SAAS_FORMATS if icp == 'saas' else LOCAL_FORMATS
    fmts = []
    for x in (raw.get('output_formats') or []):
        f = re.sub(r'[^a-z0-9_-]', '', str(x).strip().lower())[:32]
        if f in allowed and f not in fmts:
            fmts.append(f)
    out = {
        'icp': icp,
        'objective': re.sub(r'[^a-z0-9_-]', '', str(raw.get('objective') or '').strip().lower())[:40],
        'channel': re.sub(r'[^a-z0-9_-]', '', str(raw.get('channel') or '').strip().lower())[:40],
        'output_formats': fmts,
        'business_name': _s(raw.get('business_name'), 120),
        'description': _s(raw.get('description'), 600),
        'target_audience': _s(raw.get('target_audience'), 300),
        'campaign_id': re.sub(r'[^A-Za-z0-9]', '', str(raw.get('campaign_id') or ''))[:24],
    }
    if icp == 'saas':
        out['main_problem'] = _s(raw.get('main_problem'), 400)
        out['key_capabilities'] = _s(raw.get('key_capabilities'), 500)
        out['real_metrics'] = _s(raw.get('real_metrics'), 300)
    else:
        out['business_category'] = _s(raw.get('business_category'), 120)
        out['main_offer'] = _s(raw.get('main_offer'), 400)
        out['customer_reviews'] = _s(raw.get('customer_reviews'), 600)
        out['brand_colors'] = _s(raw.get('brand_colors'), 120)
    return {k: v for k, v in out.items() if v}


def recommended_formats(icp, objective):
    table = RECOMMEND.get(icp) or {}
    return list(table.get(objective) or table.get(next(iter(table), ''), ()))


def preview_kind(ctx):
    """Free preview follows the chosen formats. No ICP context keeps the legacy video storyboard."""
    if not ctx:
        return 'video'
    fmts = ctx.get('output_formats') or []
    video = any(f in VIDEO_FORMATS for f in fmts)
    image = any(f in IMAGE_FORMATS for f in fmts)
    if video and image:
        return 'both'
    if image:
        return 'image'
    return 'video'


def selection_from_formats(formats):
    """Map workflow formats onto existing priced SKUs. Video stays a short; everything else is a carousel pack."""
    fmts = [re.sub(r'[^a-z0-9_-]', '', str(x).strip().lower()) for x in (formats or [])]
    carousel = 1 if any(f in IMAGE_FORMATS for f in fmts) else 0
    shorts = ['bofu'] if any(f in VIDEO_FORMATS for f in fmts) else []
    return {'poster': 0, 'carousel': carousel, 'shorts': shorts}


FORMAT_LABELS = {
    'carousel': 'Carousel',
    'screenshot': 'Screenshot showcase',
    'static': 'Static ad',
    'review': 'Review showcase',
    'copy': 'Copy pack',
    'outreach': 'Outreach drafts',
    'video': '9:16 video',
}


def pack_name(ctx, fallback=''):
    """Customer-facing pack name from the brief. Falls back to the SKU name when there is no brief."""
    fmts = (ctx or {}).get('output_formats') or []
    labels = [FORMAT_LABELS.get(f, f) for f in fmts]
    return ' · '.join(labels) if labels else fallback


def order_problem(ctx):
    """Return an English error if the ICP order cannot be fulfilled honestly, else None."""
    if not ctx:
        return None
    fmts = ctx.get('output_formats') or []
    if ctx.get('icp') == 'local_ecom' and 'review' in fmts and not (ctx.get('customer_reviews') or '').strip():
        return 'Review Showcase needs real customer reviews. Paste reviews you actually received, or choose another format.'
    if fmts and not selection_from_formats(fmts)['carousel'] and not selection_from_formats(fmts)['shorts']:
        return 'Choose at least one output format.'
    return None


def apply_to_profile(profile, icp_ctx):
    """Merge user-supplied ICP fields into a business profile without inventing facts."""
    if not icp_ctx or not isinstance(profile, dict):
        return profile
    p = dict(profile)
    p['icp_context'] = icp_ctx
    if icp_ctx.get('business_name'):
        p['business_name'] = icp_ctx['business_name']
    if icp_ctx.get('description'):
        extra = p.get('products_services') or ''
        if icp_ctx['description'] not in extra:
            p['products_services'] = icp_ctx['description'] + ((' | ' + extra) if extra else '')
    if icp_ctx.get('target_audience'):
        p['target_audience'] = icp_ctx['target_audience']
    if icp_ctx.get('icp') == 'saas':
        p.setdefault('industry', 'SaaS / Software')
        parts = [x for x in (icp_ctx.get('main_problem'), icp_ctx.get('key_capabilities'), icp_ctx.get('real_metrics')) if x]
        if parts:
            p['usp'] = ' | '.join(parts)
    else:
        if icp_ctx.get('business_category'):
            p['industry'] = icp_ctx['business_category']
        parts = [x for x in (icp_ctx.get('main_offer'), icp_ctx.get('customer_reviews')) if x]
        if parts:
            p['usp'] = ' | '.join(parts)
        if icp_ctx.get('brand_colors'):
            p['brand_colors'] = icp_ctx['brand_colors']
    return p


def context_note(ctx):
    """Prompt block: stated audience, objective, channel, and honesty constraints. Empty if no ICP context."""
    if not ctx:
        return ''
    lines = ['ICP WORKFLOW (user-supplied; follow it, do not invent facts):',
             '- ICP: %s' % ctx.get('icp'),
             '- Objective: %s' % (ctx.get('objective') or 'not stated'),
             '- Channel: %s' % (ctx.get('channel') or 'not stated'),
             '- Requested formats: %s' % (', '.join(ctx.get('output_formats') or []) or 'not stated')]
    if ctx.get('target_audience'):
        lines.append('- Target customer (write for THIS customer, not an assumed founder audience): ' + ctx['target_audience'])
    if ctx.get('description'):
        lines.append('- Description: ' + ctx['description'])
    if ctx.get('icp') == 'saas':
        lines.append('- Tone: specific, honest, anti-hype. Do not assume the reader is a founder or developer unless the target customer says so.')
        if ctx.get('main_problem'):
            lines.append('- Problem solved: ' + ctx['main_problem'])
        if ctx.get('key_capabilities'):
            lines.append('- Capabilities: ' + ctx['key_capabilities'])
        if ctx.get('real_metrics'):
            lines.append('- Real metrics supplied by the user (the ONLY metrics you may cite): ' + ctx['real_metrics'])
        else:
            lines.append('- No metrics were supplied. Do not invent numbers, results, or UI facts.')
        lines.append('- Video, if requested, is a product demo, launch, or founder-led video. Do not use a local-business retail ad template. Use authentic screenshots when available.')
    else:
        lines.append('- Tone: native, direct, human. Not a polished corporate commercial.')
        if ctx.get('main_offer'):
            lines.append('- Offer: ' + ctx['main_offer'])
        if ctx.get('customer_reviews'):
            lines.append('- Customer reviews supplied (quote only these, faithfully): ' + ctx['customer_reviews'])
        else:
            lines.append('- No customer reviews were supplied. Do not invent reviews, names, ratings, or testimonials.')
    return '\n'.join(lines)
