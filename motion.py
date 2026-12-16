"""Motion-graphic shorts v2 (Remotion "RachelMotion").

Pipeline: brand photos filtered (OCR / labels / size) -> gpt-4.1 writes a JSON SCENE SPEC -> spec validated
(repair once, else deterministic fallback) -> variety enforced against the brand's recent specs -> ElevenLabs VO per
beat (with word timestamps) -> beat durations from real audio -> optional Veo-lite clip for ONE matching beat ->
renderer (127.0.0.1:3005 /render/rachel-motion) renders visuals -> ffmpeg mixes VO + ducked music + SFX.
gen.do_short falls back to the legacy ffmpeg slideshow if anything here raises (except BudgetWait).
"""
import colorsys, hashlib, json, math, os, random, re, shutil, struct, subprocess, time, urllib.request, urllib.error, wave
import core, tts

FPS = 30
MAX_FRAMES = 45 * FPS
RENDER_URL = os.environ.get('RACHEL_RENDERER_URL', 'http://127.0.0.1:3005')
SFX_DIR = os.path.join(core.HERE, 'assets', 'sfx')

# ----------------------------------------------------------------------------------------------- scene library
SCENES = {
    'hook':         {'variants': ['stack', 'zoom', 'split'], 'min_frames': 60},
    'problem':      {'variants': ['chips', 'strike'], 'min_frames': 75},
    'ui_demo':      {'variants': ['phone_form', 'browser', 'steps'], 'min_frames': 120},
    'chat':         {'variants': ['whatsapp', 'dm'], 'min_frames': 105},
    'stat':         {'variants': ['big', 'ring', 'badge'], 'min_frames': 75},
    'before_after': {'variants': ['split', 'swipe'], 'min_frames': 105},
    'benefits':     {'variants': ['list', 'cards', 'chips'], 'min_frames': 90},
    'showcase':     {'variants': ['full', 'frame', 'grid'], 'min_frames': 75},
    'quote':        {'variants': ['card'], 'min_frames': 90},
    'statement':    {'variants': ['center', 'marquee'], 'min_frames': 60},
    'footage':      {'variants': ['full', 'framed'], 'min_frames': 75},
    'cta':          {'variants': ['card', 'button', 'stack'], 'min_frames': 105},
    'website':      {'variants': ['phone', 'browser'], 'min_frames': 90},   # v8: real screenshots of the customer's site
}
MIDDLE_TYPES = [t for t in SCENES if t not in ('hook', 'cta')]
TRANSITIONS = ['slide', 'slide_up', 'scale', 'zoom', 'blur', 'wipe']
PALETTE_STYLES = ['midnight', 'paper', 'brand_bold', 'duotone']
BG_STYLES = ['blobs', 'grid', 'dots', 'rays']
HOOK_STYLES = ['question', 'bold_claim', 'pain', 'number', 'pov']
PACES = ['snappy', 'calm']
LOOKS = ['v2']  # Motion v2 (16 Dec 2026): one premium system (src/rachel/v2); the v3 looks device/bold/editorial stay in the renderer for old specs
LEGACY_LOOKS = ['device', 'bold', 'editorial']
ICONS = ['check', 'link', 'play', 'chat', 'star', 'bolt', 'heart', 'clock', 'sparkle', 'qr', 'pin', 'bag', 'phone', 'leaf', 'gift', 'cal', 'wa']
FOLLOW_CTA = re.compile(r'\b(follow|ikuti|simpan|save|subscribe|langganan|like|share|bagikan)\b', re.I)
ABSTRACT_CLIP = re.compile(r'abstract|shapes?\b|ribbons?|particles?|geometric|swirl|flows? of|flowing lines|minimalist animation|motion graphic|'
                           r'icons?\b|3d render|hologra|glowing lines|data streams?|network of|nodes?\b|futuristic interface', re.I)
SOFTWARE_RE = re.compile(r'software|aplikasi|\bapps?\b|saas|platform|sistem|dashboard|otomatisasi|automation|workflow|\bai\b|'
                         r'\bcrm\b|\berp\b|website builder|digital tool|e-?form|approval', re.I)
LIMITS = {'text': 60, 'eyebrow': 32, 'item': 36, 'step': 34, 'input': 44, 'button': 26, 'result': 34, 'input_label': 26,
          'message': 96, 'label': 44, 'ba_title': 18, 'ba_point': 32, 'quote': 160, 'author': 40, 'headline': 52,
          'action': 28, 'price': 26, 'link': 44, 'sub': 70}
VO_WORDS = (3, 24)
VO_TOTAL_WORDS = 92


def _s(v):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()


def _words(v):
    return len(_s(v).split())


# ----------------------------------------------------------------------------------------------- photos
REJECT_LABEL = re.compile(r'video ?poster|poster|thumbnail|thumb\b|logo|icon|favicon|banner|screenshot|og[:\s_-]?image|'
                          r'cover video|placeholder|sprite|qr', re.I)


def _ocr_words(path):
    """Confident OCR words (len>=4) -> list. None when tesseract is unavailable."""
    exe = shutil.which('tesseract')
    if not exe:
        return None
    from PIL import Image
    tmp = path + '.ocr.png'
    try:
        im = Image.open(path).convert('L')
        im.thumbnail((1400, 1400))
        im.save(tmp)
        r = subprocess.run([exe, tmp, '-', '--psm', '11', 'tsv'], capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    out = []
    for line in r.stdout.splitlines()[1:]:
        parts = line.split('\t')
        if len(parts) < 12:
            continue
        try:
            conf = float(parts[10])
        except ValueError:
            continue
        word = re.sub(r'[^\w@.]', '', parts[11])
        if conf >= 80 and len(re.sub(r'[\W_]', '', word)) >= 4:
            out.append(word)
    return out


def _ahash(path):
    from PIL import Image
    with Image.open(path) as src:
        im = src.convert('L').resize((8, 8))
    px = list(im.getdata())
    avg = sum(px) / 64.0
    return sum(1 << i for i, v in enumerate(px) if v > avg)


SMALL_TEXT_WORDS = 2  # v7: photos with 1-2 OCR words (logo, small label) are usable; ranked below clean photos


def photo_check(path, label='', mode='classic'):
    """-> dict(ok, reason, w, h, text_words). Cached next to the photo (keyed by size+mtime).
    mode='native' keeps landscape product/place photos for a 9:16 crop and allows short packaging labels."""
    try:
        st = os.stat(path)
    except OSError:
        return {'ok': False, 'reason': 'missing'}
    cache_p = os.path.join(os.path.dirname(path), '.motion_photos.json')
    key = '%s:%d:%d' % (os.path.basename(path), st.st_size, int(st.st_mtime))
    try:
        cache = json.load(open(cache_p))
    except (OSError, ValueError):
        cache = {}
    if key in cache and cache[key].get('v') == 2:
        res = dict(cache[key])
    else:
        from PIL import Image
        try:
            with Image.open(path) as _im:
                w, h = _im.size
        except Exception:
            return {'ok': False, 'reason': 'unreadable'}
        words = _ocr_words(path)
        res = {'v': 2, 'w': w, 'h': h, 'text_words': words, 'ahash': _ahash(path)}
        cache[key] = res
        try:
            json.dump(cache, open(cache_p, 'w'))
        except OSError:
            pass
    w, h, words = res['w'], res['h'], res.get('text_words')
    reason = ''
    if REJECT_LABEL.search(label or ''):
        reason = 'label:' + label[:30]
    elif min(w, h) < 480:
        reason = 'too small'
    elif mode == 'native' and (w / float(h) > 2.6 or w / float(h) < 0.35):
        reason = 'aspect'
    elif mode != 'native' and (w / float(h) > 1.3 or w / float(h) < 0.4):
        reason = 'aspect'
    elif words is None:
        reason = ''  # OCR unavailable: rely on label/size rules only
    elif len(words) > (10 if mode == 'native' else SMALL_TEXT_WORDS):
        reason = 'burned-in text: ' + ' '.join(words[:5])  # text-heavy (menus, flyers, memes); small labels are allowed
    res.update(ok=not reason, reason=reason)
    return res


def photo_catalog(biz, limit=8, min_photos=2, mode='classic'):
    """Real brand photos ranked (not just filtered): clean photos first (input order = upstream quality rank), then photos
    with small text; text-heavy ones only as a last resort so a brand never ends up with zero photos. Label/size/aspect
    rejects and near-duplicates are never used."""
    labels = {row.get('path'): _s(row.get('label')) for row in biz.get('image_sources', []) if isinstance(row, dict)}
    ranked, heavy, hashes = [], [], []
    for order_i, path in enumerate(biz.get('images') or []):
        if not path or not os.path.isfile(path):
            continue
        chk = photo_check(path, labels.get(path, ''), mode=mode)
        hsh = chk.get('ahash') or 0
        if 'w' not in chk or any(bin(hsh ^ o).count('1') <= 6 for o in hashes):
            continue
        n_text = len(chk.get('text_words') or [])
        if not chk.get('ok'):
            if str(chk.get('reason', '')).startswith('burned-in text'):
                heavy.append((n_text, order_i, path, chk))
            continue
        hashes.append(hsh)
        ranked.append((min(n_text, 1), order_i, path, chk))  # clean (0) before small text (1), then upstream order
    ranked.sort(key=lambda r: (r[0], r[1]))
    if len(ranked) < min_photos:
        heavy.sort(key=lambda r: (r[0], r[1]))
        ranked += heavy[:min_photos - len(ranked)]
    out = []
    for _, _, path, chk in ranked[:limit]:
        w, h = chk['w'], chk['h']
        orient = 'portrait' if h > w * 1.1 else ('landscape' if w > h * 1.1 else 'square')
        out.append({'id': 'p%d' % (len(out) + 1), 'path': path, 'orient': orient, 'label': labels.get(path, '')[:80]})
    return out


# ----------------------------------------------------------------------------------------------- palette
def _rgb(hx):
    hx = hx.lstrip('#')
    return tuple(int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _hex(rgb):
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(c * 255)))) for c in rgb)


def _lum(hx):
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(hx)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _hls(h, l, s):
    return _hex(colorsys.hls_to_rgb(h % 1.0, max(0, min(1, l)), max(0, min(1, s))))


def _on(bg):
    return '#ffffff' if contrast('#ffffff', bg) >= contrast('#14141a', bg) else '#14141a'


def _fit_l(h, s, l, against, need, step=-0.03):
    c = _hls(h, l, s)
    for _ in range(40):
        if contrast(c, against) >= need:
            return c
        l += step
        if l <= 0.02 or l >= 0.98:
            break
        c = _hls(h, l, s)
    return c


def brand_colors(profile, colors=None):
    cols = [c.lower() for c in (colors or []) if re.fullmatch(r'#[0-9a-fA-F]{6}', str(c))]
    cols += [c.lower() for c in re.findall(r'#[0-9a-fA-F]{6}', str(profile.get('brand_colors') or ''))]
    seen, out = set(), []
    for c in cols:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _accent_readable(c, dark_bg):
    """Nudge lightness until white or near-black text on the accent reaches 4.5:1."""
    h, l, s_ = colorsys.rgb_to_hls(*_rgb(c))
    for _ in range(40):
        if max(contrast('#ffffff', c), contrast('#14141a', c)) >= 4.5:
            return c
        l = l + 0.02 if dark_bg else l - 0.02
        c = _hls(h, l, s_)
    return c


def palette_for(style, colors, seed=0):
    """Readable palette (WCAG-checked) derived from brand colours; style changes mood, not brand identity."""
    sat = []
    for c in colors or []:
        h, l, s = colorsys.rgb_to_hls(*_rgb(c))
        if s >= 0.25 and 0.12 < l < 0.88:
            sat.append((h, l, s, c))
    if not sat:
        curated = [0.93, 0.58, 0.07, 0.42, 0.75, 0.0]
        h0 = curated[seed % len(curated)]
        sat = [(h0, 0.55, 0.8, _hls(h0, 0.55, 0.8))]
    h1, l1, s1, _ = sat[0]
    second = next((x for x in sat[1:] if min(abs(x[0] - h1), 1 - abs(x[0] - h1)) > 0.06), None)
    h2, s2 = (second[0], second[2]) if second else ((h1 + 0.12) % 1.0, max(0.6, s1))
    s1 = max(0.55, min(0.95, s1))
    p = {'success': '#1fae66', 'danger': '#e5484d', 'surface': '#ffffff', 'surfaceText': '#15151c', 'surfaceMuted': '#5f5f6c'}
    if style == 'paper':
        bg = _hls(h1, 0.95, 0.45)
        p.update(bg=bg, bg2=_hls(h2, 0.9, 0.4), text=_hls(h1, 0.12, 0.35), muted=_hls(h1, 0.32, 0.15), isDark=False,
                 surface2=_hls(h1, 0.94, 0.2))
        p['accent'] = _fit_l(h1, s1, 0.5, bg, 3.2)
        p['accent2'] = _fit_l(h2, s2, 0.5, bg, 2.6)
    elif style == 'brand_bold':
        bg = _fit_l(h1, s1, min(0.42, l1), '#ffffff', 5.0)
        p.update(bg=bg, bg2=_hls(h1, 0.16, s1), text='#ffffff', muted=_hls(h1, 0.88, 0.35), isDark=True, surface2=_hls(h1, 0.95, 0.25))
        p['accent'] = _fit_l(h2, 0.9, 0.62, bg, 3.0, step=0.03) if second else _fit_l(0.13, 1.0, 0.62, bg, 3.0, step=0.03)
        p['accent2'] = _fit_l((h1 + 0.14) % 1, 0.95, 0.66, bg, 3.0, step=0.03)
    elif style == 'duotone':
        bg = _hls(h1, 0.2, 0.7)
        p.update(bg=bg, bg2=_hls(h2, 0.34, 0.65), text='#ffffff', muted=_hls(h2, 0.82, 0.3), isDark=True, surface2=_hls(h2, 0.95, 0.2))
        p['accent'] = _fit_l(h2, s2, 0.6, bg, 3.5, step=0.03)
        p['accent2'] = _fit_l(h1, s1, 0.66, bg, 3.0, step=0.03)
    else:  # midnight
        bg = _hls(h1, 0.07, 0.35)
        p.update(bg=bg, bg2=_hls(h2, 0.12, 0.4), text='#ffffff', muted='#c9c9d6', isDark=True, surface2='#f1f0f5')
        p['accent'] = _fit_l(h1, s1, max(0.52, l1), bg, 3.5, step=0.03)
        p['accent2'] = _fit_l(h2, s2, 0.62, bg, 3.0, step=0.03)
    p['accent'] = _accent_readable(p['accent'], p['isDark'])
    p['accent2'] = _accent_readable(p['accent2'], p['isDark'])
    p['onAccent'] = _on(p['accent'])
    p['onAccent2'] = _on(p['accent2'])
    p['captionHi'] = p['accent2'] if contrast(p['accent2'], '#1a1a1f') >= 6.0 else ('#ffd84d' if contrast(p['accent'], '#1a1a1f') < 6.0 else p['accent'])
    p['style'] = style
    return p


# ----------------------------------------------------------------------------------------------- facts
def facts_text(profile, extra=''):
    return ' '.join(_s(profile.get(k)) for k in ('business_name', 'products_services', 'usp', 'cta_contact', 'handle', 'location',
                                                  'website', 'source_url', 'testimonials', 'target_audience', 'industry', 'brand_brief_text')) + ' ' + _s(extra)


def _nums(text):
    out = set()
    for m in re.finditer(r'\d[\d.,]*', text or ''):
        raw = m.group(0).rstrip('.,')
        digits = re.sub(r'[.,]', '', raw)
        if digits:
            out.add(digits.lstrip('0') or '0')
        if re.fullmatch(r'\d+[.,]\d+', raw) and len(raw.split('.' if '.' in raw else ',')[-1]) != 3:
            out.add(raw.split('.' if '.' in raw else ',')[0])
    tail = text or ''
    for m in re.finditer(r'(\d+)\s*(?:rb|ribu|k)\b', tail, re.I):
        out.add(m.group(1))
        out.add(m.group(1) + '000')
    for m in re.finditer(r'(\d+)\s*(?:jt|juta)\b', tail, re.I):
        out.add(m.group(1))
        out.add(m.group(1) + '000000')
    return out


def number_verified(value_text, facts):
    found = _nums(facts)
    for n in _nums(value_text):
        if n in found or (n + '000') in found or (n.endswith('000') and n[:-3] in found):
            continue
        return False
    return True


def link_verified(link, facts, extra_links=()):
    link = _s(link)
    if not link:
        return True
    low = facts.lower() + ' ' + ' '.join(extra_links).lower()
    digits = re.sub(r'\D', '', link)
    if len(digits) >= 8:
        fd = re.sub(r'\D', '', facts)
        return digits in fd or ('0' + digits[2:]) in fd or ('62' + digits[1:]) in fd
    dom = re.search(r'([a-z0-9-]+\.)+[a-z]{2,}', link.lower())
    if dom:
        d = re.sub(r'^www\.', '', dom.group(0))
        return d in low
    handle = re.search(r'@[\w.]+', link)
    if handle:
        return handle.group(0).lower() in low
    return True


# ----------------------------------------------------------------------------------------------- spec normalize / validate
def _clip_list(v, n, lim):
    return [_s(x)[:lim * 2] for x in (v if isinstance(v, list) else []) if _s(x)][:n]


def normalize_spec(spec):
    """Type coercion only (never invents content): trims strings, coerces lists, lower-cases enums."""
    if not isinstance(spec, dict):
        return {'beats': []}
    out = dict(spec)
    beats = []
    for b in spec.get('beats') if isinstance(spec.get('beats'), list) else []:
        if not isinstance(b, dict):
            continue
        b = dict(b)
        for k in ('type', 'variant', 'transition'):
            b[k] = _s(b.get(k)).lower().replace('-', '_').replace(' ', '_')
        if not beats and b['transition'] not in TRANSITIONS:
            b['transition'] = 'scale'  # the opener has no incoming cut; LLMs often send "none" here
        for k in ('vo', 'text', 'highlight', 'eyebrow', 'input', 'input_label', 'button', 'result', 'label', 'prefix', 'suffix',
                  'quote', 'author', 'headline', 'action', 'price', 'url', 'contact', 'sub'):
            if k in b:
                b[k] = _s(b[k])
        for k in ('items', 'steps', 'photos', 'icons'):
            if k in b:
                b[k] = [_s(x) for x in (b[k] if isinstance(b[k], list) else []) if _s(x)]
        if 'messages' in b:
            b['messages'] = [{'from': 'brand' if _s(m.get('from')).lower() in ('brand', 'bisnis', 'seller', 'toko', 'admin') else 'customer',
                              'text': _s(m.get('text'))} for m in (b['messages'] if isinstance(b['messages'], list) else [])
                             if isinstance(m, dict) and _s(m.get('text'))]
        for side in ('before', 'after'):
            if side in b and isinstance(b[side], dict):
                b[side] = {'title': _s(b[side].get('title')), 'points': [_s(x) for x in (b[side].get('points') or []) if _s(x)]}
        if 'value' in b:
            try:
                b['value'] = float(str(b['value']).replace('.', '').replace(',', '.')) if not isinstance(b['value'], (int, float)) else float(b['value'])
            except ValueError:
                b['value'] = None
        beats.append(b)
    out['beats'] = beats
    for k in ('hook_style', 'palette_style', 'background', 'pace'):
        out[k] = _s(spec.get(k)).lower()
    return out


CLAIM_TERMS = ('klinis', 'bpom', 'halal', 'higienis', 'steril', 'dermatolog', 'dokter', 'dijamin', 'garansi', 'terbaik', 'nomor 1', 'no.1', 'no 1', '#1',
               '100%', 'terbukti', 'tanpa efek samping', 'aman untuk semua', 'bersertifikat', 'sertifikat', 'organik', 'paling murah', 'termurah')


def _all_strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if k not in ('type', 'variant', 'transition', 'photos', 'icons', 'from', 'deco'):
                yield from _all_strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _all_strings(v)


def unverified_claims(beat, facts):
    """Claim words (certification, guarantees, superlatives) that the business profile itself never states."""
    low_facts = (facts or '').lower()
    text = ' '.join(_all_strings(beat)).lower()
    return sorted({t for t in CLAIM_TERMS if t in text and t not in low_facts})


def _url_like(x):
    return bool(re.search(r'[\w-]+\.[a-z]{2,}|/|@', _s(x).lower()))


def unverified_numbers(beat, facts):
    """Numbers >= 11 (or any percentage) in a beat's texts/VO that the profile/brand brief never states."""
    bad = []
    for txt in _all_strings({k: v for k, v in beat.items() if k not in ('value', 'prefix', 'suffix', 'photos', 'url', 'contact', 'price')}):
        for m in re.finditer(r'\d[\d.,]*\s*%?', txt):
            tok = m.group(0).strip()
            digits = re.sub(r'\D', '', tok)
            if not digits:
                continue
            if not tok.endswith('%') and len(digits) <= 2 and int(digits) <= 10:
                continue  # "3 langkah", "1 menit"
            if re.fullmatch(r'(19|20)\d\d', digits):
                continue  # years
            ctx_txt = txt[max(0, m.start() - 3):m.end() + 6]
            if not number_verified(ctx_txt if re.search(r'rb|ribu|k\b|jt|juta', ctx_txt, re.I) else tok, facts):
                bad.append(tok)
    return sorted(set(bad))[:5]


_BEAT_ERR = re.compile(r'^beat (\d+) \((\w*)\): (.*)$')


def _trim(text, lim):
    text = _s(text)
    if len(text) <= lim:
        return text
    cut = text[:lim].rsplit(' ', 1)[0].rstrip(' ,;:-')
    return cut or text[:lim]


def salvage_spec(spec, errors, ctx, facts_cta=''):
    """Keep the LLM's specific script: fix mechanical errors and drop ONLY the offending middle beats.
    -> (spec, notes) or (None, notes) when it cannot be made valid with >= 4 beats."""
    import copy
    sp = copy.deepcopy(spec)
    beats = sp.get('beats') or []
    notes = []
    ctx2 = dict(ctx, salvage=True)
    for _round in range(4):
        errs = validate_spec(dict(sp, beats=beats), ctx2)
        if not errs:
            break
        drop = set()
        for e in errs:
            m = _BEAT_ERR.match(e)
            if not m:
                continue
            i, msg = int(m.group(1)) - 1, m.group(3)
            if not 0 <= i < len(beats):
                continue
            b = beats[i]
            t = b.get('type')
            first, last = i == 0, i == len(beats) - 1
            if msg.startswith('transition must'):
                b['transition'] = 'slide' if i else 'scale'
            elif msg.startswith('variant must') and t in SCENES:
                b['variant'] = SCENES[t]['variants'][0]
            elif msg.startswith('highlight must'):
                b.pop('highlight', None)
            elif 'too long (max' in msg and not msg.startswith('vo'):
                field = msg.split(' too long')[0].split(':')[-1].strip().split(' ')[0]
                lim = int(re.search(r'max (\d+)', msg).group(1))
                if isinstance(b.get(field), str):
                    b[field] = _trim(b[field], lim)
                elif isinstance(b.get(field), list):
                    b[field] = [_trim(x, lim) for x in b[field]]
                else:
                    drop.add(i)
            elif t == 'cta' and msg.startswith('price'):
                b.pop('price', None)
                notes.append('cta: removed unverified price')
            elif t == 'cta' and 'CTA must be an order/contact action' in msg:
                wa = 'whatsapp' in _s(b.get('contact') or facts_cta).lower()
                b['action'] = 'Chat on WhatsApp' if wa else 'Visit website'  # English-only shop (27 Nov 2026)
                if FOLLOW_CTA.search(_s(b.get('headline'))):
                    b['headline'] = 'Ready to start?'
                if FOLLOW_CTA.search(_s(b.get('vo'))):
                    b['vo'] = _trim('Reach us at %s.' % (b.get('contact') or b.get('url') or facts_cta), 160)
                notes.append('cta: follow/save -> contact action')
            elif t == 'cta' and 'url/contact must be' in msg and facts_cta:
                b.pop('url', None)
                b['contact'] = _trim(facts_cta, LIMITS['link'])
                notes.append('cta: contact replaced by the verified one')
            elif t == 'showcase' and 'not in catalog' in msg:
                b['photos'] = [x for x in b.get('photos') or [] if x in ctx.get('photo_ids', ())]
                if not b['photos']:
                    drop.add(i)
            elif t == 'stat' and not first and not last and 'number' in msg:
                # keep the scene's idea without the invented number: becomes a statement (if its VO is number-free)
                if not unverified_numbers({'vo': b.get('vo'), 'text': b.get('label') or b.get('text')}, ctx.get('facts', '')):
                    beats[i] = {'type': 'statement', 'variant': 'center', 'transition': b.get('transition') or 'blur',
                                'text': _trim(b.get('label') or b.get('text') or '', LIMITS['text']), 'vo': b.get('vo', '')}
                    notes.append('beat %d: stat with invented number -> statement' % (i + 1))
                else:
                    drop.add(i)
            elif first or last:
                continue  # hook/cta problems we cannot fix mechanically -> spec stays invalid
            else:
                drop.add(i)
        if drop:
            notes.append('dropped beats %s' % sorted(x + 1 for x in drop))
            beats = [b for j, b in enumerate(beats) if j not in drop]
        # no two consecutive beats of the same type
        merged = []
        for b in beats:
            if merged and merged[-1].get('type') == b.get('type'):
                notes.append('dropped repeated %s beat' % b.get('type'))
                continue
            merged.append(b)
        beats = merged
        if len(beats) < 4:
            return None, notes + ['too few beats left']
    sp['beats'] = beats
    errs = validate_spec(sp, ctx2)
    return (sp if not errs else None), notes + errs[:3]


def validate_spec(spec, ctx):
    """-> list of human-readable errors (empty = valid). ctx: facts, photo_ids, clip_allowed, testimonials, links."""
    errs = []
    beats = spec.get('beats') or []
    if not 4 <= len(beats) <= 7:
        errs.append('beats must contain 4-7 items (got %d)' % len(beats))
    if ctx.get('script_beats') and not ctx.get('salvage') and abs(len(beats) - ctx['script_beats']) > 1:
        errs.append('CUSTOMER SCRIPT MODE: use one beat per customer scene (about %d beats, got %d)' % (ctx['script_beats'], len(beats)))
    if beats and beats[0].get('type') != 'hook':
        errs.append('beat 1 must be type "hook"')
    if beats and beats[-1].get('type') != 'cta':
        errs.append('last beat must be type "cta"')
    total_words = 0
    footage = 0
    facts = ctx.get('facts', '')
    if ctx.get('photo_ids') and beats and not ctx.get('salvage') and not any(b.get('type') == 'showcase' for b in beats):
        errs.append('the brand has real photos in the PHOTO CATALOG: include exactly one showcase beat that uses them (real photos beat generic UI)')
    if ctx.get('site') and beats and not ctx.get('salvage') and not any(b.get('type') == 'website' for b in beats):
        errs.append('real screenshots of the business website are available: include exactly one website beat that shows them')
    if sum(1 for b in beats if b.get('type') == 'website') > 1:
        errs.append('at most one website beat')
    for i, b in enumerate(beats):
        t, v = b.get('type'), b.get('variant')
        tag = 'beat %d (%s)' % (i + 1, t)
        if t not in SCENES:
            errs.append('%s: unknown type' % tag)
            continue
        if 0 < i < len(beats) - 1 and t in ('hook', 'cta'):
            errs.append('%s: hook/cta only allowed first/last' % tag)
        if i > 0 and beats[i - 1].get('type') == t:
            errs.append('%s: same type as previous beat' % tag)
        if v not in SCENES[t]['variants']:
            errs.append('%s: variant must be one of %s' % (tag, SCENES[t]['variants']))
        if b.get('transition') not in TRANSITIONS:
            errs.append('%s: transition must be one of %s' % (tag, TRANSITIONS))
        vo = b.get('vo', '')
        nw = _words(vo)
        total_words += nw
        if not VO_WORDS[0] <= nw <= VO_WORDS[1] or len(vo) > 170:
            errs.append('%s: vo must be %d-%d words' % (tag, VO_WORDS[0], VO_WORDS[1]))
        if t == 'ui_demo' and v == 'browser' and not _url_like(b.get('input')):
            errs.append('%s: browser variant needs input = a website/link (use phone_form for chat/WhatsApp ordering)' % tag)
        if t == 'statement' and nw > 14:
            errs.append('%s: statement vo must be <=14 words (one idea); use ui_demo steps for a process' % tag)
        bad_nums = unverified_numbers(b, facts)
        if bad_nums:
            errs.append('%s: number(s) %s are not in the business profile/brand brief - never invent numbers' % (tag, bad_nums))
        claims = unverified_claims(b, facts)
        if claims:
            errs.append('%s: unverified claim(s) %s not stated in the business profile - remove them' % (tag, claims))
        def need(field, lim, required=True):
            val = _s(b.get(field))
            if required and not val:
                errs.append('%s: %s is required' % (tag, field))
            elif len(val) > lim:
                errs.append('%s: %s too long (max %d chars)' % (tag, field, lim))
        def need_list(field, lo, hi, lim):
            val = b.get(field) or []
            if not lo <= len(val) <= hi:
                errs.append('%s: %s needs %d-%d entries' % (tag, field, lo, hi))
            for x in val:
                if len(_s(x)) > lim:
                    errs.append('%s: %s entry "%s" too long (max %d chars)' % (tag, field, _s(x)[:20], lim))
        if t == 'hook':
            need('text', LIMITS['text'])
            need('eyebrow', LIMITS['eyebrow'], required=False)
        elif t == 'problem':
            need('text', LIMITS['text'])
            need_list('items', 2, 4, LIMITS['item'])
        elif t == 'ui_demo':
            need('text', LIMITS['text'])
            need_list('steps', 2, 3, LIMITS['step'])
            if v in ('phone_form', 'browser'):
                need('input', LIMITS['input'])
            if v == 'phone_form':
                need('button', LIMITS['button'])
            need('result', LIMITS['result'], required=False)
            if b.get('input') and not link_verified(b['input'], facts, ctx.get('links', ())) and not re.search(r'tokokamu|bisnismu|namatoko|contoh|example|yourshop|yourbusiness', b['input'], re.I):
                errs.append('%s: input must be a generic example (e.g. instagram.com/tokokamu, or instagram.com/yourshop in English) or the verified link' % tag)
        elif t == 'chat':
            msgs = b.get('messages') or []
            if not 2 <= len(msgs) <= 3:
                errs.append('%s: messages needs 2-3 entries' % tag)
            for m in msgs:
                if len(m['text']) > LIMITS['message']:
                    errs.append('%s: message too long (max %d chars)' % (tag, LIMITS['message']))
                if m['from'] == 'brand' and not number_verified(m['text'], facts):
                    errs.append('%s: brand message contains an unverified number/price' % tag)
            need('text', LIMITS['text'], required=False)
        elif t == 'stat':
            val = b.get('value')
            if not isinstance(val, (int, float)) or not 0 < val < 1e9:
                errs.append('%s: value must be a positive number' % tag)
            elif not number_verified('%s%s%s' % (b.get('prefix', ''), int(val) if float(val).is_integer() else val, b.get('suffix', '')), facts):
                errs.append('%s: number %s is not in the business profile (never invent numbers)' % (tag, val))
            if len(_s(b.get('prefix'))) > 4 or len(_s(b.get('suffix'))) > 6:
                errs.append('%s: prefix max 4 chars, suffix max 6 chars' % tag)
            need('label', LIMITS['label'])
            need('text', LIMITS['text'], required=False)
        elif t == 'before_after':
            for side in ('before', 'after'):
                d = b.get(side) or {}
                if not d.get('title') or len(d['title']) > LIMITS['ba_title']:
                    errs.append('%s: %s.title required (max %d chars)' % (tag, side, LIMITS['ba_title']))
                pts = d.get('points') or []
                if not 1 <= len(pts) <= 3 or any(len(x) > LIMITS['ba_point'] for x in pts):
                    errs.append('%s: %s.points needs 1-3 entries max %d chars' % (tag, side, LIMITS['ba_point']))
            if ctx.get('health'):
                errs.append('%s: before/after is not allowed for health/skin/clinic businesses' % tag)
            need('text', LIMITS['text'], required=False)
        elif t == 'benefits':
            need('text', LIMITS['text'])
            need_list('items', 2, 4, LIMITS['item'])
            for x in b.get('icons') or []:
                if x not in ICONS:
                    errs.append('%s: icon "%s" unknown' % (tag, x[:16]))
        elif t == 'showcase':
            ids = b.get('photos') or []
            if not ids:
                errs.append('%s: photos required' % tag)
            for pid in ids:
                if pid not in ctx.get('photo_ids', ()):
                    errs.append('%s: photo id "%s" not in catalog' % (tag, pid[:10]))
            if v == 'grid' and len(ids) < 2:
                errs.append('%s: grid needs 2-3 photos' % tag)
            need('text', LIMITS['text'], required=False)
        elif t == 'quote':
            q = _s(b.get('quote'))
            if not q or len(q) > LIMITS['quote']:
                errs.append('%s: quote required (max %d chars)' % (tag, LIMITS['quote']))
            elif not ctx.get('testimonials') or _s(q).lower()[:40] not in _s(ctx['testimonials']).lower():
                errs.append('%s: quote must be copied from a real testimonial in the profile' % tag)
        elif t == 'statement':
            need('text', LIMITS['text'])
            need('sub', LIMITS['sub'], required=False)
        elif t == 'website':
            if not ctx.get('site'):
                errs.append('%s: no website screenshots available for this business' % tag)
            need('text', LIMITS['text'])
        elif t == 'footage':
            footage += 1
            if not ctx.get('clip_allowed'):
                errs.append('%s: footage not available for this video' % tag)
            if i == 0:
                errs.append('footage may not be the opener')
            need('text', LIMITS['text'], required=False)
        elif t == 'cta':
            need('headline', LIMITS['headline'])
            need('action', LIMITS['action'])
            need('price', LIMITS['price'], required=False)
            if b.get('price') and not number_verified(b['price'], facts):
                errs.append('%s: price "%s" is not in the business profile' % (tag, b['price'][:20]))
            link = b.get('url') or b.get('contact')
            if not link:
                errs.append('%s: url or contact required' % tag)
            elif len(link) > LIMITS['link']:
                errs.append('%s: url/contact too long (max %d chars)' % (tag, LIMITS['link']))
            elif not link_verified(link, facts, ctx.get('links', ())):
                errs.append('%s: url/contact must be the verified website or contact from the profile' % tag)
            if ctx.get('funnel') in ('mofu', 'bofu') and FOLLOW_CTA.search(' '.join(_s(b.get(k)) for k in ('headline', 'action'))):
                errs.append('%s: %s CTA must be an order/contact action (chat WhatsApp, pesan, coba, kunjungi website), not follow/save' % (tag, ctx['funnel'].upper()))
        for k in ('text', 'headline'):
            if b.get(k) and b.get('highlight') and _s(b['highlight']).lower() not in _s(b[k]).lower():
                errs.append('%s: highlight must be a word from %s' % (tag, k))
    if footage > 1:
        errs.append('at most one footage beat')
    if total_words > VO_TOTAL_WORDS:
        errs.append('total narration %d words; max %d' % (total_words, VO_TOTAL_WORDS))
    if ctx.get('v2') and not ctx.get('salvage') and beats:  # v2 (11 Dec 2026)
        import strategy
        hits = strategy.banned_hits(json.dumps(beats, ensure_ascii=False))
        if hits:
            errs.append('remove these banned cliche words: ' + ', '.join(hits))
        if any(strategy.similar(_s(beats[0].get('vo')), h) for h in ctx.get('recent_hooks') or []):
            errs.append('beat 1 (hook) repeats the hook of a previous video for this brand: write a different hook')
    return errs


# ----------------------------------------------------------------------------------------------- variety / anti-duplicate
def _ensure_table():
    core.db().execute('CREATE TABLE IF NOT EXISTS motion_specs (id INTEGER PRIMARY KEY AUTOINCREMENT, brand_key TEXT NOT NULL, '
                      'ref TEXT, signature TEXT NOT NULL, created_at REAL NOT NULL)')
    core.db().execute('CREATE INDEX IF NOT EXISTS ix_motion_specs_brand ON motion_specs(brand_key, created_at)')


def signature(spec):
    beats = spec.get('beats') or []
    return {'types': [b.get('type') for b in beats], 'variants': sorted('%s:%s' % (b.get('type'), b.get('variant')) for b in beats),
            'palette': spec.get('palette_style'), 'background': spec.get('background'), 'hook_style': spec.get('hook_style'),
            'transitions': [b.get('transition') for b in beats], 'pace': spec.get('pace'), 'voice': spec.get('voice'),
            'music': spec.get('music'), 'look': spec.get('look'), 'hook_arch': spec.get('hook_arch')}


def recent_signatures(brand_key, n=5):
    _ensure_table()
    rows = core.db().execute('SELECT signature FROM motion_specs WHERE brand_key=? ORDER BY id DESC LIMIT ?', (brand_key, n)).fetchall()
    out = []
    for r in rows:
        try:
            out.append(json.loads(r['signature'] if hasattr(r, 'keys') else r[0]))
        except (ValueError, TypeError):
            pass
    return out


def remember(brand_key, ref, spec):
    _ensure_table()
    core.db().execute('INSERT INTO motion_specs(brand_key, ref, signature, created_at) VALUES(?,?,?,?)',
                      (brand_key, ref, json.dumps(signature(spec)), core.now()))


def dup_issues(spec, recent):
    """Rules vs the brand's most recent spec (and type sequence vs last N)."""
    if not recent:
        return []
    sig, last = signature(spec), recent[0]
    issues = []
    if any(sig['types'] == r.get('types') for r in recent):
        issues.append('types')
    if sig['variants'] == last.get('variants'):
        issues.append('variants')
    if sig['palette'] == last.get('palette'):
        issues.append('palette')
    if sig['hook_style'] == last.get('hook_style'):
        issues.append('hook_style')
    if sig['transitions'] == last.get('transitions'):
        issues.append('transitions')
    if sig.get('look') and sig['look'] == last.get('look'):
        issues.append('look')
    return issues


def pick_style(recent, rng):
    """Randomised look/pacing for this video that differs from the brand's last video."""
    last = recent[0] if recent else {}
    used_pal = [r.get('palette') for r in recent[:2]]
    def choose(options, avoid):
        pool = [o for o in options if o not in avoid] or list(options)
        return rng.choice(pool)
    return {'palette_style': choose(PALETTE_STYLES, used_pal), 'background': choose(BG_STYLES, [last.get('background')]),
            'hook_style': choose(HOOK_STYLES, [r.get('hook_style') for r in recent[:2]]), 'pace': rng.choice(PACES),
            'look': choose(LOOKS, [last.get('look')])}


def look_for(spec, recent, seed):
    """Look for a spec saved before looks existed: deterministic per video, different from the brand's last video."""
    if spec.get('look') in LOOKS:
        return spec['look']
    last = (recent[0] if recent else {}).get('look')
    pool = [x for x in LOOKS if x != last] or list(LOOKS)
    return pool[seed % len(pool)]


def enforce_variety(spec, recent, rng):
    """Deterministic fixes so consecutive videos never share palette, variant set, transitions or scene sequence."""
    spec = json.loads(json.dumps(spec))
    issues = dup_issues(spec, recent)
    if not issues:
        return spec, []
    last = recent[0]
    beats = spec['beats']
    if 'palette' in issues:
        spec['palette_style'] = rng.choice([p for p in PALETTE_STYLES if p != last.get('palette')])
    if 'hook_style' in issues:
        spec['hook_style'] = rng.choice([h for h in HOOK_STYLES if h != last.get('hook_style')])
    if 'look' in issues:
        spec['look'] = rng.choice([x for x in LOOKS if x != last.get('look')])
    if 'types' in issues:
        # Content-preserving: swap two adjacent middle beats (narration stays with its visual) so the sequence differs.
        recent_types = [r.get('types') for r in recent]
        for i in range(len(beats) - 3, 0, -1):
            cand = beats[:i] + [beats[i + 1], beats[i]] + beats[i + 2:]
            types = [x['type'] for x in cand]
            if all(types[k] != types[k + 1] for k in range(len(types) - 1)) and types not in recent_types:
                beats[:] = cand
                break
    if 'variants' in issues or 'types' in issues:
        last_set = set(last.get('variants') or [])
        for b in beats:
            vs = SCENES[b['type']]['variants']
            if '%s:%s' % (b['type'], b['variant']) in last_set and len(vs) > 1:
                alts = [v for v in vs if '%s:%s' % (b['type'], v) not in last_set] or [v for v in vs if v != b['variant']]
                if b['type'] == 'showcase' and len(b.get('photos') or []) < 2:
                    alts = [v for v in alts if v != 'grid'] or ['full']
                if b['type'] == 'ui_demo' and not _url_like(b.get('input')):
                    alts = [v for v in alts if v != 'browser'] or [b['variant']]
                b['variant'] = rng.choice(alts)
    if 'transitions' in issues or dup_issues(spec, recent):
        for b in beats:
            b['transition'] = rng.choice([t for t in TRANSITIONS if t != b.get('transition')])
    return spec, issues


# ----------------------------------------------------------------------------------------------- LLM spec
LIBRARY_DOC = '''SCENE LIBRARY (type: variants -> fields). Every beat ALSO has "vo" (narration, 6-20 words, ONE sentence) and "transition" (slide|slide_up|scale|zoom|blur|wipe).
- hook: stack|zoom|split -> text (headline <=8 words, scroll-stopping), highlight (1 word from text), eyebrow (optional, <=4 words). Its vo (<=12 words) SAYS the same hook idea/words so screen and voice match in the first 3 seconds.
- problem: chips|strike -> text (<=8 words), items (2-4 short pain points, <=5 words each)
- ui_demo: phone_form|browser|steps -> text (<=7 words), steps (2-3 steps, <=4 words each), input (what is typed: a generic example like "instagram.com/tokokamu" (Indonesian) / "instagram.com/yourshop" (English) or the verified website), button (<=3 words; phone_form only), input_label (optional), result (optional <=5 words). Built in code as a clean UI mock: use it to SHOW how ordering / using the product works.
- chat: whatsapp|dm -> text (<=6 words), messages (2-3 of {"from":"customer"|"brand","text":<=14 words}). Only to illustrate how to ask/order; brand replies use profile facts only.
- stat: big|ring|badge -> value (number), prefix (e.g. "Rp"), suffix (e.g. "rb", "%"), label (<=6 words), text (optional headline). ONLY numbers that appear in the profile.
- before_after: split|swipe -> text, before {title<=2 words, points 1-3 <=4 words}, after {...}. A situation/process change, never a body/skin result.
- benefits: list|cards|chips -> text (<=7 words), items (2-4, <=5 words each), icons (optional, from: check link play chat star bolt heart clock sparkle qr pin bag phone leaf gift cal wa)
- showcase: full|frame|grid -> photos (ids from PHOTO CATALOG; grid needs 2-3), text (<=7 words). ONLY when the vo talks about what such a photo shows (the brand's real products/work).
- quote: card -> quote (copied verbatim from a real testimonial in the profile), author. Skip if the profile has no testimonial.
- statement: center|marquee -> text (<=8 words), highlight, sub (optional). ONE short idea, vo <=14 words; never a process/steps (use ui_demo steps).
- footage: full|framed -> text (<=7 words). A 6-second realistic live-action b-roll clip of THIS business's real product/service being made, served or used (people allowed; no text/logos), illustrating exactly this beat's vo. Only if FOOTAGE is allowed; never first.
- website: phone|browser -> text (<=7 words). REAL screenshots of the business's own website scrolling inside a phone (phone) or laptop browser (browser) mock. Only if SITE SCREENS are available - then use it exactly once, where the vo talks about the product/site itself.
- cta: card|button|stack -> headline (<=7 words), action (button label <=4 words), price (optional, only if stated in profile), url (verified website) OR contact (verified WhatsApp/handle). Use url when the business is ordered on its website (e.g. the angle mentions pasting a link / ordering online); otherwise contact. DEFAULT = an order/contact action (Pesan via WhatsApp, Coba demo, Kunjungi website, Chat sekarang) and the vo says that next step and the url/contact; only a TOFU video may instead ask to follow/save, and it still shows the url/contact.
RULE: no claims about certification, safety, hygiene, guarantees or superlatives (klinis, BPOM, halal, higienis, dijamin, terbaik, 100%, organik...) unless the profile literally states them - in texts, chat messages AND vo.'''


def spec_system(funnel, profile, cfg, style, photos, clip_allowed, recent, language_rule, rules, site=False):
    F = cfg['funnels'][funnel]
    cat = '\n'.join('- %s: %s photo%s' % (p['id'], p['orient'], (' ("%s")' % p['label']) if p['label'] else '') for p in photos) or '(none: do not use showcase)'
    avoid = '; '.join(' > '.join(r.get('types') or []) for r in recent[:3]) or 'none'
    return ('You are a senior motion-graphics director and copywriter for small businesses. Plan ONE vertical 9:16 short (25-35 seconds) '
            'as an ordered list of animated scenes built from the library below. ' + F['prompt'] + '\n\n' + LIBRARY_DOC + '\n\n'
            'STRUCTURE: 5-6 beats (min 4, max 7). Beat 1 = hook (the first 3 seconds must stop the scroll; hook style: %s). Middle beats tell ONE connected story, '
            'each showing exactly what its vo says. Last beat = cta and its vo states the next step. No two consecutive beats of the same type; use at least 3 different middle scene types when possible. '
            'If the PHOTO CATALOG has photos, include one showcase beat with them. Prefer ui_demo / chat / stat / before_after / benefits when there is no matching photo. Never use the same transition for every beat.\n'
            'PHOTO CATALOG (real brand photos, no burned-in text):\n%s\n'
            'FOOTAGE allowed: %s.\nSITE SCREENS (real website screenshots): %s.\nAvoid repeating these recent scene sequences for this brand: %s.\n'
            'NUMBERS: use only numbers (prices, counts, ratings, percentages, durations, years) that appear verbatim in the business profile / BRAND BRIEF; never invent statistics. '
            'Use a stat beat ONLY when such a number exists - otherwise pick another scene type. Prefer REAL product names, prices, offers and the real order channel from the profile. '
            'On-screen texts are short and add information; vo lines are natural spoken %s. '
            'Return ONLY JSON: {"hook_style": "%s", "beats": [ {"type":..., "variant":..., "transition":..., "vo":..., ...fields} ], '
            '"clip_prompt": ENGLISH 40-70 words for the footage beat or "": a CONCRETE realistic live-action scene of this business\'s real product/service being made, served or used by real people in a real-world setting that fits the business\'s own location and customers (e.g. "hands pouring cuko over fresh pempek at a busy stall", "an office manager approving a purchase request on her phone at a desk"); never abstract shapes, ribbons, particles, flows, icons or futuristic interfaces; no readable text, no logos, '
            '"caption": Reels caption 300-500 chars ending with the profile CTA contact, no hashtags, "hashtags": 5-8}. '
            % (style['hook_style'], cat, 'yes' if clip_allowed else 'no', 'yes - include exactly one website beat' if site else 'none (do not use website)', avoid,
               'English' if profile.get('content_language') == 'en' else 'Indonesian', style['hook_style'])
            + rules + language_rule + _icp_direction(profile))


def visual_path(profile):
    """saas = ICP A UI/screenshot path. local = ICP B product/place photo path. Legacy orders follow the business."""
    icp = ((profile or {}).get('icp_context') or {}).get('icp')
    if icp == 'saas':
        return 'saas'
    if icp == 'local_ecom':
        return 'local'
    return 'saas' if is_software(profile or {}) else 'local'


def _icp_direction(profile):
    """Creative direction for the dual-ICP workflows (Motion v2 designed scenes). Empty ICP -> common rules only."""
    ctx = (profile or {}).get('icp_context') or {}
    icp = ctx.get('icp')
    obj = ctx.get('objective') or ''
    path = visual_path(profile)
    common = ('\nDESIGNED VIDEO: premium motion graphics built ONLY from this business\'s real assets '
              '(site UI parts, product photos, real copy, real prices). Frame 0 already moves and shows a real product, UI part or the real offer; never open on plain text over a background. '
              'Every middle beat features at least one real asset (a UI card, button, product photo, pricing tier or pasted review), animated as its own piece. '
              'Kinetic headlines are max 6 words and repeat the VO\'s key phrase; highlight exactly one word. '
              'Do not use generic icon-only scenes (X / check / bolt tiles) when a real asset can show the same point. '
              'Visual cuts land on music beats, about 1.5-2.8 seconds each. The CTA states the real next step (visit, shop, book, order) plus the real domain or contact, never follow/save.')
    if path == 'saas' or icp == 'saas':
        kind = {
            'showcase': 'Product demo: show the real interface and the task being done.',
            'explain': 'Walkthrough: one real workflow on the real screens.',
            'launch': 'Launch: what shipped, who it is for, and the real next step.',
            'promote': 'Promo that still demonstrates the product.',
            'authority': 'A clear point of view, still grounded in the real product.',
            'outreach': 'Value first, no hard sell.',
        }.get(obj, 'SaaS product demo or walkthrough.')
        return (common + '\nICP A DIRECTION: %s Show the real interface: assemble its real cards, buttons and screens, zoom into the part the VO names, and demo one real task with a cursor tap. '
                'Use the real pricing tier when it exists. Never invent UI, dashboards, metrics or customer results; if there are no SITE SCREENS, build the beat from the real headline, feature names and price as kinetic type. '
                'Tone is specific and anti-hype.' % kind)
    if path == 'local' or icp == 'local_ecom':
        return (common + '\nICP B DIRECTION: open on a real product, place or service photo (cut out or cropped to 9:16) from the PHOTO CATALOG. '
                'Show real products as a grid or hero, then the real price, hours or offer only when it is in the profile. '
                'Review bubbles only from pasted customer reviews. The CTA follows the offer (shop, book, order). Never fabricate reviews, customers or numbers.')
    return common


_DANGLING = {'tanpa', 'dan', 'dari', 'untuk', 'dengan', 'yang', 'di', 'ke', 'atau', 'serta', 'and', 'or', 'with', 'without', 'for',
             'from', 'to', 'the', 'a', 'of', 'in', 'by', 'per', 'cuma', 'hanya', 'lebih', 'paling'}


def _phrase(text, max_words):
    """Shorten to a complete-looking phrase: prefer the first clause, never end on a connector word."""
    text = _s(text)
    if not text:
        return ''
    first = re.split(r'[,;:.!?\u2014]| - ', text)[0].strip()
    words = (first if 2 <= len(first.split()) <= max_words else text).split()[:max_words]
    while len(words) > 2 and words[-1].lower().strip('.,') in _DANGLING:
        words.pop()
    return ' '.join(words).strip(' ,;:-')


def verified_contact(profile):
    """Short CTA contact from profile facts only: WhatsApp number, else website, else handle."""
    contact = _s(profile.get('cta_contact'))
    phone = re.search(r'(\+?\d[\d\s-]{7,}\d)', contact)
    site = _s(profile.get('website') or profile.get('source_url'))
    site = re.sub(r'^https?://(www\.)?', '', site).rstrip('/') if site and 'instagram.com' not in site else ''
    return ('WhatsApp ' + re.sub(r'[\s-]', '', phone.group(1))) if phone else (site or _s(profile.get('handle')))


def fallback_spec(profile, funnel, topic, photos, style, rng, site_screens=False):
    """Deterministic, always-valid spec from profile facts only (no LLM)."""
    en = profile.get('content_language') == 'en'
    name = _s(profile.get('business_name')) or ('Our shop' if en else 'Toko kami')
    prods = [re.sub(r'\s*(rp|idr)\s*[\d.,]+.*$', '', _s(x), flags=re.I).strip() for x in re.split(r'[;\n]|,(?!\d)', _s(profile.get('products_services')))]
    prods = [p[:LIMITS['item']].rsplit(' ', 1)[0] if len(p) > LIMITS['item'] else p for p in prods if p][:3]
    contact = _s(profile.get('cta_contact'))
    phone = re.search(r'(\+?\d[\d\s-]{7,}\d)', contact)
    site = _s(profile.get('website') or profile.get('source_url'))
    site = re.sub(r'^https?://(www\.)?', '', site).rstrip('/') if site and 'instagram.com' not in site else ''
    link = ('WhatsApp ' + re.sub(r'[\s-]', '', phone.group(1))) if phone else (site or _s(profile.get('handle')))
    usp = _s(profile.get('usp'))
    usp_short = _phrase(usp, 7)
    T = (lambda e, i: e if en else i)
    beats = [{'type': 'hook', 'variant': rng.choice(SCENES['hook']['variants']), 'transition': 'scale',
              'text': ' '.join((T('Meet ', 'Kenalan dengan ') + name).split()[:8])[:LIMITS['text']], 'highlight': name.split()[0],
              'vo': T('Have you met %s yet?', 'Sudah kenal %s belum?') % name}]
    if usp_short:
        beats.append({'type': 'statement', 'variant': rng.choice(['center', 'marquee']), 'transition': 'blur',
                      'text': usp_short[:LIMITS['text']], 'highlight': usp_short.split()[0],
                      'vo': _phrase(usp, 14)})
    if len(prods) >= 2:
        beats.append({'type': 'benefits', 'variant': rng.choice(SCENES['benefits']['variants']), 'transition': 'slide',
                      'text': T('What you can get', 'Pilihan dari kami'), 'items': prods,
                      'vo': ' '.join((T('Choose from ', 'Ada ') + ', '.join(prods[:-1]) + T(' and ', ' dan ') + prods[-1] + '.').split()[:22])})
    if photos:
        ids = [p['id'] for p in photos[:3]]
        beats.append({'type': 'showcase', 'variant': 'grid' if len(ids) >= 2 else 'full', 'transition': 'zoom', 'photos': ids,
                      'text': T('A look at our work', 'Intip hasil kami'), 'vo': T('Take a look at some of our work.', 'Intip sebagian hasil kerja kami.')})
    if site_screens:
        beats.append({'type': 'website', 'variant': rng.choice(SCENES['website']['variants']), 'transition': 'slide',
                      'text': ' '.join((T('Check out ', 'Intip ') + name).split()[:7])[:LIMITS['text']],
                      'vo': T('Take a look at %s for yourself.', 'Coba lihat langsung %s.') % name})
    beats.append({'type': 'ui_demo', 'variant': 'steps', 'transition': 'slide_up', 'text': T('Ordering is easy', 'Cara pesannya gampang'),
                  'highlight': T('easy', 'gampang'), 'steps': [T('Pick what you like', 'Pilih yang kamu suka'), T('Message us', 'Hubungi kami'), T('We arrange the rest', 'Kami bantu prosesnya')],
                  'vo': T('Ordering is easy: pick what you like, then message us.', 'Caranya gampang: pilih yang kamu suka, lalu hubungi kami.')})
    if len(beats) < 4:
        beats.append({'type': 'statement', 'variant': 'center', 'transition': 'blur', 'text': name[:LIMITS['text']], 'highlight': name.split()[0],
                      'vo': T('Everything is ready for you at %s.', 'Semua siap untukmu di %s.') % name})
    cta_vo = (T('Contact us via ', 'Hubungi kami lewat ') + link + '.') if link else T('Visit us today.', 'Kunjungi kami sekarang.')
    beats.append({'type': 'cta', 'variant': rng.choice(SCENES['cta']['variants']), 'transition': 'wipe',
                  'headline': T('Ready to order?', 'Siap pesan?'), 'action': T('Contact us', 'Hubungi kami'),
                  ('contact' if phone or not site else 'url'): link[:LIMITS['link']] or name, 'vo': ' '.join(cta_vo.split()[:22])})
    spec = dict(style, beats=beats, clip_prompt='', caption='%s\n\n%s' % (usp or name, contact), hashtags=[])
    return spec


SCRIPT_SPEC_RULE = ('\nCUSTOMER SCRIPT MODE: the customer wrote the scenes (see CUSTOMER SCRIPT in the user message). Build the beats from them IN ORDER: '
    'one beat per customer scene (more than 7 scenes: merge neighbours; fewer than 4: split the richest scene). Beat 1 is ALWAYS type "hook" and carries scene 1 '
    '(its text = scene 1\'s Text, its vo = scene 1\'s VO); never footage/showcase as beat 1 - if scene 1 is a live-action shot, the footage beat comes later. '
    'The last beat is ALWAYS type "cta": use the last scene for it when it is a call to action, otherwise add a short cta beat after it (stay within 7 beats). '
    'Never two consecutive beats of the same type. For every beat: vo = that scene\'s VO '
    '(keep the customer\'s words, trim only to fit the word limits, write one in the output language if missing or in another language), the main on-screen text = '
    'that scene\'s Text (shorten only to fit the limits), and pick the scene type/variant that best SHOWS that scene\'s visual description. At most ONE footage beat '
    '(only when FOOTAGE is allowed): give it to the single most live-action scene and make clip_prompt depict exactly that scene\'s visual; other live-action scenes use '
    'showcase when a catalog photo matches, otherwise the closest motion-graphics scene (statement, benefits, chat, ui_demo, stat...). The cta needs a url or contact: '
    'use the verified website/contact, else the business name. Facts, numbers and contacts written in the customer script count as verified. The PHOTO CATALOG may include photos the customer uploaded for these scenes.')


def script_structure_fix(spec, profile):
    """Script mode: keep the customer's scene order but make the frame valid (beat 1 = hook, last = cta) without dropping their words."""
    beats = [b for b in (spec.get('beats') or []) if isinstance(b, dict)]
    if not beats:
        return spec
    en = profile.get('content_language') == 'en'
    b0 = beats[0]
    if b0.get('type') != 'hook':
        text = _s(b0.get('text') or b0.get('headline'))[:LIMITS['text']]
        if b0.get('type') == 'footage' and len(beats) < 7 and text:
            # keep the live-action shot as beat 2, open with a hook carrying the same words
            beats.insert(0, {'type': 'hook', 'variant': 'stack', 'transition': 'scale', 'text': text, 'highlight': (text.split() or [''])[0],
                             'vo': ' '.join(text.split()[:12])})
        else:
            beats[0] = {'type': 'hook', 'variant': 'stack', 'transition': b0.get('transition') or 'scale', 'text': text or _s(profile.get('business_name')),
                        'highlight': ((text or _s(profile.get('business_name'))).split() or [''])[0], 'vo': _s(b0.get('vo'))}
    if beats[-1].get('type') != 'cta':
        last = beats[-1]
        link = verified_contact(profile)
        cta = {'type': 'cta', 'variant': 'card', 'transition': 'wipe',
               'headline': (_s(last.get('text') or last.get('headline')) or ('Visit us today' if en else 'Mampir hari ini'))[:LIMITS['headline']],
               'action': 'Visit us' if en else 'Kunjungi kami',
               ('url' if link and not link.startswith(('WhatsApp', '@')) else 'contact'): (link or _s(profile.get('business_name')))[:LIMITS['link']]}
        if len(beats) < 7 and last.get('type') not in ('statement',):
            cta['vo'] = ('Visit %s today.' if en else 'Kunjungi %s hari ini.') % (_s(profile.get('business_name')) or ('us' if en else 'kami'))
            beats.append(cta)
        else:
            cta['vo'] = _s(last.get('vo'))
            beats[-1] = cta
    seen_footage = False
    for b in beats[1:-1]:  # one footage beat max (one AI clip per video): later live-action scenes become statements with the same words
        if b.get('type') == 'footage':
            if seen_footage:
                b.update(type='statement', variant='center', highlight=(_s(b.get('text')).split() or [''])[0])
            seen_footage = True
    c = beats[-1]
    if c.get('type') == 'cta' and not _s(c.get('url')) and not _s(c.get('contact')):
        link = verified_contact(profile)
        c['url' if link and not link.startswith(('WhatsApp', '@')) else 'contact'] = (link or _s(profile.get('business_name')))[:LIMITS['link']]
    # empty vo after a hook split: let the footage beat narrate the next words instead of staying silent
    for b in beats:
        if not _s(b.get('vo')):
            b['vo'] = _s(b.get('text') or b.get('headline'))
    spec = dict(spec, beats=beats)
    return spec


def script_beats_expected(script):
    n = len([x for x in (script or {}).get('scenes') or [] if isinstance(x, dict)])
    return min(7, max(4, n)) if n else 0


def build_spec(order, biz, funnel, topic, m, photos, clip_allowed, style, recent, llm_fn, rng, site=False):
    """-> (spec, source, errors). llm_fn(messages, max_tokens) -> dict (raises BudgetWait on budget)."""
    import gen, script_mode
    p = biz['profile']
    c = core.cfg()
    script = biz.get('script') if script_mode.scene_lines(biz.get('script')) else None
    facts = facts_text(p, '%s %s' % (topic.get('topic'), topic.get('angle')) + (' ' + (script.get('text') or '') + ' ' + ' '.join(
        ' '.join(x.get(k, '') for k in ('visual', 'text', 'vo')) for x in script_mode.scene_lines(script)) if script else ''))
    ctx = {'facts': facts, 'photo_ids': {x['id'] for x in photos}, 'clip_allowed': clip_allowed, 'site': bool(site), 'funnel': funnel,
           'testimonials': _s(p.get('testimonials')), 'links': [_s(p.get('website')), _s(p.get('source_url')), _s(biz.get('source_url'))],
           'health': bool(re.search(r'klinik|dokter|gigi|dental|kesehatan|skincare|kulit|kecantikan|beauty|derma|bodycare|kosmetik',
                                    ' '.join(_s(p.get(k)) for k in ('industry', 'business_name', 'products_services')).lower()))}
    ctx.update(biz.get('v2_ctx') or {})  # v2 (11 Dec 2026): banned-cliche + hook de-dup checks in validate_spec
    sys = spec_system(funnel, p, c, style, photos, clip_allowed, recent, gen.language_rule(p), gen.RULES, site=site)
    if ctx.get('v2'):
        import strategy
        sys += ' ' + strategy.STRUCTURE_RULE + strategy.HONESTY_RULE
    if script:
        ctx['script_beats'] = script_beats_expected(script)
        sys += SCRIPT_SPEC_RULE
    if ctx['health']:
        sys += ' This is a health/skin/beauty business: no before_after scene, no results claims, no invented testimonials.'
    user = gen.brief(p) + '\nVerified website: %s\nTopik video: %s\nSudut: %s' % (
        ctx['links'][1] or ctx['links'][2] or '-', topic.get('topic'), topic.get('angle'))
    if script:
        user += script_mode.fence(script)
    msgs = [{'role': 'system', 'content': sys}, {'role': 'user', 'content': user}]
    errors, seen, cands = [], [], []
    for attempt in range(2):
        try:
            raw = llm_fn(msgs, 3000)
        except gen.BudgetWait:
            raise
        except Exception as e:
            errors = ['llm error: %s' % str(e)[:160]]
            break
        spec = normalize_spec(raw)
        if script:
            spec = script_structure_fix(spec, p)
        spec.update({k: style[k] for k in ('palette_style', 'background', 'pace')})
        direction = p.get('creative_direction') if isinstance(p.get('creative_direction'), dict) else {}
        if direction.get('palette_style') in PALETTE_STYLES:
            spec['palette_style'] = direction['palette_style']
        if direction.get('pace') in PACES:
            spec['pace'] = direction['pace']
        if direction.get('hook_style') in HOOK_STYLES:
            spec['hook_style'] = direction['hook_style']
        cands.append(spec)
        spec['hook_style'] = spec.get('hook_style') if spec.get('hook_style') in HOOK_STYLES else style['hook_style']
        errors = validate_spec(spec, ctx)
        if not errors and attempt == 0 and not script and 'types' in dup_issues(spec, recent):
            errors = ['scene type sequence %s is identical to a recent video of this brand - use a different sequence of scene types'
                      % ' > '.join(x['type'] for x in spec['beats'])]
        if not errors:
            spec, _ = enforce_variety(spec, recent, rng)
            errors = validate_spec(spec, ctx)
            if not errors:
                return spec, ('llm' if attempt == 0 else 'repair'), seen
        seen += errors
        msgs = msgs + [{'role': 'assistant', 'content': json.dumps(raw, ensure_ascii=False)[:6000]},
                       {'role': 'user', 'content': 'The spec is invalid. Fix ALL of these problems and return the full corrected JSON only:\n- ' + '\n- '.join(errors[:25])}]
    errors = seen or errors
    if script:
        # Script mode never ships the generic template (it would ignore the customer's scenes): fail -> do_short retry -> failed order + refund alert.
        if not cands:
            raise RuntimeError('script mode: no LLM spec (%s)' % '; '.join(errors[:3]))
    # salvage: keep the LLM's specific script, drop/repair only the offending scene(s); generic template is last resort
    link = verified_contact(p)
    for cand in sorted(cands, key=lambda c: len(validate_spec(c, ctx))):
        sv, notes = salvage_spec(cand, errors, ctx, link)
        if sv:
            sv2, _ = enforce_variety(sv, recent, rng)
            if not validate_spec(sv2, dict(ctx, salvage=True)):
                sv = sv2
            core.log(order['id'], 'motion spec salvaged (%s); kept %d LLM beats' % ('; '.join(notes)[:300], len(sv['beats'])), 'warn')
            return sv, 'salvage', errors
    if script:
        raise RuntimeError('script mode: LLM spec could not follow the customer scenes validly: %s' % '; '.join(errors[:4]))
    spec = fallback_spec(p, funnel, topic, photos, style, rng, site_screens=site)
    spec, _ = enforce_variety(spec, recent, rng)
    fb_err = validate_spec(spec, ctx)
    if fb_err:
        raise RuntimeError('fallback spec invalid: %s' % '; '.join(fb_err[:5]))
    return spec, 'fallback', errors


# ----------------------------------------------------------------------------------------------- timing & captions
def word_times(text, alignment, duration):
    """-> [(word, start_s, end_s)] from ElevenLabs character alignment, else proportional estimate."""
    words = _s(text).split()
    if alignment and alignment.get('characters'):
        chars = alignment['characters']
        st, en = alignment.get('character_start_times_seconds') or [], alignment.get('character_end_times_seconds') or []
        out, cur, cs, ce = [], '', None, None
        for i, ch in enumerate(chars):
            if ch.isspace():
                if cur:
                    out.append((cur, cs, ce))
                cur, cs = '', None
                continue
            if cs is None:
                cs = st[i] if i < len(st) else 0
            cur += ch
            ce = en[i] if i < len(en) else cs
        if cur:
            out.append((cur, cs, ce))
        if out:
            return out
    total = sum(len(w) + 1 for w in words) or 1
    t, out = 0.08, []
    span = max(0.3, duration - 0.15)
    for w in words:
        d = span * (len(w) + 1) / total
        out.append((w, t, t + d))
        t += d
    return out


def phrases_for(words, offset_f, end_f, max_words=4, max_chars=26):
    """Group timed words into short caption phrases (global frames)."""
    out, cur = [], []
    def flush():
        if cur:
            out.append({'start': cur[0]['s'], 'words': list(cur)})
            cur.clear()
    for w, s, e in words:
        cur.append({'t': w, 's': offset_f + int(round(s * FPS))})
        text = ' '.join(x['t'] for x in cur)
        if len(cur) >= max_words or len(text) >= max_chars or re.search(r'[.,!?;:]$', w):
            flush()
    flush()
    for i, ph in enumerate(out):
        ph['end'] = out[i + 1]['start'] if i + 1 < len(out) else end_f
    return out


def annotate_vo(beat, words, phrases, offset_f, beat_from):
    """VO beat sync for the renderer: beat['words'] = [[word, beat-local frame]], beat['cuts'] = later phrase starts (beat-local)."""
    beat['words'] = [[w, offset_f - beat_from + int(round(s * FPS))] for w, s, _e in words]
    beat['cuts'] = [ph['start'] - beat_from for ph in phrases[1:]]
    return beat


def timeline(spec, vo_durs, pace='snappy'):
    """Beat frames from real VO length. -> (beats_with_frames, vo_offsets_frames). Raises if > 45s."""
    lead, tail = (4, 10) if pace == 'snappy' else (8, 16)
    beats, offsets, total = [], [], 0
    n = len(spec['beats'])
    for i, b in enumerate(spec['beats']):
        vo_f = int(math.ceil(vo_durs[i] * FPS))
        ld = 2 if i == 0 else lead
        tl = 30 if i == n - 1 else tail
        frames = max(SCENES[b['type']]['min_frames'], ld + vo_f + tl)
        beats.append(dict(b, frames=frames))
        offsets.append(total + ld)
        total += frames
    if total > MAX_FRAMES:
        over = total - MAX_FRAMES
        for b in beats:
            cut = min(over, max(0, b['frames'] - SCENES[b['type']]['min_frames']), 12)
            b['frames'] -= cut
            over -= cut
        offsets, acc = [], 0
        for i, b in enumerate(beats):
            offsets.append(acc + (2 if i == 0 else lead))
            acc += b['frames']
        total = acc
        if total > MAX_FRAMES:
            raise RuntimeError('narration too long for a 45s short (%.1fs)' % (total / FPS))
    return beats, offsets, total


# ----------------------------------------------------------------------------------------------- audio
def ensure_sfx():
    os.makedirs(SFX_DIR, exist_ok=True)
    rate = 44100
    def write(name, samples):
        p = os.path.join(SFX_DIR, name)
        if os.path.isfile(p):
            return p
        with wave.open(p, 'w') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, s)) * 32000)) for s in samples))
        return p
    rnd = random.Random(7)
    n = int(rate * 0.32)
    whoosh, lp, lp2 = [], 0.0, 0.0
    for i in range(n):
        t = i / n
        a = min(1.0, t / 0.35) * (1 - t) ** 1.6
        cut = 0.02 + 0.25 * t
        x = rnd.uniform(-1, 1)
        lp += cut * (x - lp)
        lp2 += cut * (lp - lp2)
        whoosh.append((lp - lp2) * a * 2.6)
    tick = [math.sin(2 * math.pi * (880 + 440 * i / (rate * 0.06)) * i / rate) * math.exp(-i / (rate * 0.018)) * 0.5 for i in range(int(rate * 0.09))]
    pop_ = [math.sin(2 * math.pi * (300 + 900 * math.exp(-i / (rate * 0.02))) * i / rate) * math.exp(-i / (rate * 0.05)) * 0.55 for i in range(int(rate * 0.18))]
    return {'whoosh': write('whoosh.wav', whoosh), 'tick': write('tick.wav', tick), 'pop': write('pop.wav', pop_)}


def mix_audio(silent, out, vos, vo_offsets_f, total_f, music, music_offset, sfx_events, threads=2):
    """VO at exact offsets + music ducked under VO (never silent) + subtle SFX, loudness-normalised."""
    total = total_f / float(FPS)
    inputs, flt, vo_labels = ['-i', silent], [], []
    k = 1
    for path, off in zip(vos, vo_offsets_f):
        ms = int(off * 1000 / FPS)
        inputs += ['-i', path]
        flt.append('[%d:a]aresample=44100,aformat=channel_layouts=stereo,adelay=%d|%d[v%d]' % (k, ms, ms, k))
        vo_labels.append('[v%d]' % k)
        k += 1
    flt.append(''.join(vo_labels) + 'amix=inputs=%d:normalize=0:duration=longest,apad=whole_dur=%.3f,atrim=0:%.3f,asplit=2[vo][vosc]' % (len(vo_labels), total, total))
    sfx_labels = []
    for name, at_f, vol in sfx_events:
        inputs += ['-i', name]
        ms = max(0, int(at_f * 1000 / FPS))
        flt.append('[%d:a]aresample=44100,aformat=channel_layouts=stereo,volume=%.3f,adelay=%d|%d[s%d]' % (k, vol, ms, ms, k))
        sfx_labels.append('[s%d]' % k)
        k += 1
    mixes = ['[vo]']
    if music:
        inputs += ['-stream_loop', '-1', '-i', music]
        flt.append('[%d:a]aresample=44100,aformat=channel_layouts=stereo,atrim=start=%.2f:duration=%.3f,asetpts=PTS-STARTPTS,'
                   'volume=0.40,afade=t=in:st=0:d=0.4,afade=t=out:st=%.3f:d=0.5[mraw]' % (k, music_offset, total, max(0.0, total - 0.5)))
        flt.append('[mraw][vosc]sidechaincompress=threshold=0.02:ratio=5:attack=15:release=350:makeup=1[mus]')
        mixes.append('[mus]')
    else:
        flt.append('[vosc]anullsink')
    mixes += sfx_labels
    flt.append(''.join(mixes) + 'amix=inputs=%d:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100[aout]' % len(mixes))
    cmd = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-threads', str(threads)] + inputs + [
        '-filter_complex', ';'.join(flt), '-map', '0:v', '-map', '[aout]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k',
        '-t', '%.3f' % total, '-movflags', '+faststart', out]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError('audio mix failed: ' + (r.stderr or '')[-400:])
    return out


def audio_tail_level(path, seconds=1.0):
    """Mean volume (dB) of the final `seconds` of a file; used by tests/self-checks to prove there is no dead ending."""
    d = probe_duration(path)
    r = subprocess.run(['ffmpeg', '-hide_banner', '-ss', '%.2f' % max(0, d - seconds), '-i', path, '-vn', '-af', 'volumedetect', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=120)
    m = re.search(r'mean_volume:\s*(-?[\d.]+) dB', r.stderr or '')
    return float(m.group(1)) if m else -99.0


def probe_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------------------------------- renderer
def renderer_key():
    k = core.secret('RACHEL_RENDERER_API_KEY')
    if k:
        return k
    try:
        for raw in open(tts.RENDERER_ENV):
            key, _, val = raw.strip().partition('=')
            if key == 'API_KEY' and val.strip():
                return val.strip().strip('"\'')
    except OSError:
        pass
    return ''


def render_remote(props, files, output_path, timeout_s=600):
    if ((core.cfg().get('video') or {}).get('lambda') or {}).get('enabled'):  # AWS Lambda path (default OFF, see lambda_render.py)
        try:
            import lambda_render
            r = lambda_render.render(props, files, output_path, timeout_s)
            core.log('lambda', 'lambda render ok %ss $%.4f %s' % (r.get('secs'), r.get('cost_usd') or 0, os.path.basename(os.path.dirname(os.path.dirname(output_path)))))
            return r
        except Exception as e:
            core.log('lambda', 'lambda render failed, using VPS renderer: %s' % str(e)[:200], 'warn')
    body = json.dumps({'props': props, 'files': files, 'outputPath': output_path}).encode()
    req = urllib.request.Request(RENDER_URL + '/render/rachel-motion', data=body, method='POST',
                                 headers={'Content-Type': 'application/json', 'x-api-key': renderer_key()})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            res = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError('renderer HTTP %s: %s' % (e.code, e.read().decode(errors='replace')[:300]))
    if not res.get('ok') or not os.path.isfile(output_path):
        raise RuntimeError('renderer failed: %s' % str(res)[:300])
    return res



# ----------------------------------------------------------------------------------------------- v8: website visuals, clip prompt, QC
SOCIAL_RE = re.compile(r'instagram\.com|tiktok\.com|facebook\.com|fb\.com|shopee\.|tokopedia\.|wa\.me|whatsapp\.com|linktr\.ee|'
                       r'youtube\.com|x\.com|twitter\.com|threads\.net|lynk\.id|bio\.link', re.I)


ID_EXAMPLE_RE = re.compile(r'tokokamu|namatoko|bisnismu|usahamu', re.I)


def globalize_beats(beats):
    """English (global) videos: never show Indonesian placeholder handles in UI mocks (owner rule Nov 4 2026).
    The renderer gets props.lang='en' -> English UI strings + card checkout instead of QRIS."""
    for b in beats:
        for k in ('input', 'text', 'result', 'button', 'input_label'):
            v = b.get(k)
            if isinstance(v, str) and ID_EXAMPLE_RE.search(v):
                b[k] = ID_EXAMPLE_RE.sub('yourshop', v)
        if isinstance(b.get('steps'), list):
            b['steps'] = [ID_EXAMPLE_RE.sub('yourshop', x) if isinstance(x, str) else x for x in b['steps']]
        if b.get('type') == 'stat' and str(b.get('prefix') or '').lower() == 'rp':
            b['prefix'] = '$'
    return beats


def site_url_for(biz):
    """The customer's own website for website-input orders (IG/marketplace inputs -> None: they keep brand-brief photos)."""
    p = biz.get('profile') or {}
    src = _s(biz.get('source_url')) or _s(p.get('source_url'))
    if not src or SOCIAL_RE.search(src) or not re.match(r'https?://', src):
        return None
    return src


def site_visuals(biz, wd, log=None):
    """-> (site_meta {key: {id, path, w, h}}, extra_images [(path, label)]). Cached in <order>/site/. Never raises."""
    url = site_url_for(biz)
    if not url or not core.cfg().get('video', {}).get('motion', {}).get('site_capture', True):
        return {}, []
    try:
        import sitecap
        from PIL import Image
        cap = sitecap.capture(url, os.path.join(wd, 'site'))
    except Exception as e:
        if log:
            log('site capture failed: %s' % type(e).__name__, 'warn')
        return {}, []
    meta = {}
    for sh in cap.get('shots') or []:
        prefix = 'm_' if sh['device'] == 'mobile' else 'd_'
        if sh.get('kind') == 'full':
            suffix = 'full'
        elif sh.get('kind') == 'scroll':
            suffix = 's%d' % int(sh.get('index') or 1)
        else:
            suffix = 'hero'
        key = prefix + suffix
        try:
            with Image.open(sh['path']) as im:
                w, h = im.size
        except Exception:
            continue
        meta[key] = {'id': 'site_' + key, 'path': sh['path'], 'w': w, 'h': h}
    extra = [(im['path'], _s(im.get('alt')) or 'website photo') for im in cap.get('images') or []
             if not im.get('src', '').endswith('.svg') and not re.search(r'logo|favicon|icon', '%s %s' % (im.get('src') or '', im.get('alt') or ''), re.I)]
    if log:
        log('site capture %s: %d screenshots, %d site images%s' % (re.sub(r'^https?://', '', url)[:60], len(meta), len(extra),
                                                                      (' (%s)' % cap['error']) if cap.get('error') else ''))
    return meta, extra


def is_software(profile):
    return bool(SOFTWARE_RE.search(' '.join(_s(profile.get(k)) for k in ('industry', 'business_name', 'products_services', 'usp'))))


def concrete_clip_prompt(profile, beat_vo=''):
    """Deterministic on-topic live-action prompt from profile facts (used when the LLM prompt is abstract/empty)."""
    prods = [re.sub(r'\s*(rp|idr)\s*[\d.,]+.*$', '', _s(x), flags=re.I).strip() for x in re.split(r'[;\n]|,(?!\d)', _s(profile.get('products_services')))]
    prod = next((x for x in prods if x), '') or _s(profile.get('industry')) or _s(profile.get('business_name'))
    ind = ' '.join(_s(profile.get(k)) for k in ('industry', 'products_services', 'business_name')).lower()
    if re.search(r'kuliner|makan|food|catering|kue|snack|pempek|kopi|coffee|minum|resto|warung|bakery', ind):
        scene = 'hands preparing and serving fresh %s at a warm, busy local food stall, steam rising, close-up details of the food' % prod
    elif is_software(profile):
        scene = 'an office worker at a desk tapping "approve" on a smartphone, then smiling at a colleague; modern office, laptop in the background, using %s' % prod
    elif re.search(r'fashion|baju|hijab|pakaian|butik|kaos|sepatu|tas', ind):
        scene = 'a customer trying on %s in a bright boutique, hands adjusting the fabric, mirror reflection' % prod
    elif re.search(r'salon|spa|barber|kecantikan|beauty', ind):
        scene = 'a stylist at work in a clean, bright salon, focus on hands and tools, relaxed customer'
    else:
        scene = 'a small business owner handing %s to a happy customer in a bright shop' % prod
    return scene


def clip_prompt_for(spec, profile, beat):
    prompt = _s(spec.get('clip_prompt'))
    if not prompt or ABSTRACT_CLIP.search(prompt):
        prompt = concrete_clip_prompt(profile, beat.get('vo'))
    return prompt + '. Photorealistic live-action, natural light, vertical 9:16, smooth handheld camera motion, no on-screen text, no letters, no logos, no watermarks.'


def qc_fix_props(props, rep):
    """Fixes for a failed QC, applied only to the failing beats: calmer/smaller text, extra cuts for long holds,
    and a typographic scene instead of a blank photo/clip. -> (props, notes)"""
    import copy
    pr = copy.deepcopy(props)
    notes = []
    starts, t0 = [], 0
    for b in pr['beats']:
        starts.append(t0)
        t0 += b['frames']
    hold_beats = set()
    for s0, d in rep.get('holds') or []:
        for i, b in enumerate(pr['beats']):
            if starts[i] / FPS <= s0 + d / 2 < (starts[i] + b['frames']) / FPS:
                hold_beats.add(i)
    blank_beats = set()
    for s0, d in rep.get('blank') or []:
        for i, b in enumerate(pr['beats']):
            if starts[i] / FPS <= s0 < (starts[i] + b['frames']) / FPS:
                blank_beats.add(i)
    for i in rep.get('fail_beats') or []:
        b = pr['beats'][i]
        b['safe'] = True
        notes.append('beat %d safe-text' % (i + 1))
        if i in hold_beats:
            b['cuts'] = sorted(set((b.get('cuts') or []) + list(range(45, max(46, b['frames'] - 20), 45))))
            notes.append('beat %d extra cuts' % (i + 1))
        if i in blank_beats and b['type'] in ('footage', 'showcase', 'website') and 0 < i < len(pr['beats']) - 1:
            b.update(type='statement', variant='center', text=b.get('text') or _phrase(b.get('vo'), 6))
            notes.append('beat %d blank visual -> statement' % (i + 1))
    return pr, notes


def save_grid(video, dest, n=12):
    try:
        dur = probe_duration(video)
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', video, '-vf', 'fps=%f,scale=270:-1,tile=6x2' % (n / max(1.0, dur)),
                        '-frames:v', '1', dest], timeout=120)
    except Exception:
        pass


# ----------------------------------------------------------------------------------------------- orchestration
def brand_key(order, biz):
    try:
        r = core.db().execute('SELECT source_key FROM businesses WHERE id=?', (order['business_id'],)).fetchone()
        if r and r['source_key']:
            return r['source_key']
    except Exception:
        pass
    if biz.get('source_url'):
        return core.source_key(biz['source_url'])
    return 'name:' + re.sub(r'[^a-z0-9]+', '-', _s(biz.get('profile', {}).get('business_name')).lower()).strip('-')


EN_RECENT_P = os.path.join(core.HERE, 'data', 'recent_en_media.json')


def recent_en(kind):
    """Most-recent-first list of voices / music tracks used by English (global) renders, across all brands."""
    try:
        return json.load(open(EN_RECENT_P)).get(kind) or []
    except Exception:
        return []


def remember_en(kind, value, keep=12):
    if not value:
        return
    try:
        d = json.load(open(EN_RECENT_P))
    except Exception:
        d = {}
    d[kind] = ([value] + [x for x in d.get(kind) or [] if x != value])[:keep]
    tmp = EN_RECENT_P + '.tmp'
    json.dump(d, open(tmp, 'w'))
    os.replace(tmp, EN_RECENT_P)


def _voice_for(profile, recent, rng):
    t = core.cfg()['tts']
    if profile.get('content_language') == 'en' and t.get('en_voices'):
        # Global (English) renders: native American voices only; rotate, avoiding the last few used for English.
        names = ['en_' + v['name'] for v in t['en_voices']]
        used = set((recent_en('voice') or [])[:3]) | {r.get('voice') for r in (recent or [])[:1]}
        return rng.choice([n for n in names if n not in used] or names)
    name, gender = tts.pick_voice(profile)
    if name != t.get('default_voice', 'maya'):
        return name  # industry-matched brand voice stays consistent
    pool = t['elevenlabs_voice_names_male' if gender == 'male' else 'elevenlabs_voice_names_female']
    last = recent[0].get('voice') if recent else None
    options = [v for v in pool if v != last] or pool
    return rng.choice(options)


def render_short(order, biz, ctx, idx, n, funnel, topic, m, llm_fn=None, log=None):
    import gen
    c = core.cfg()
    V = c['video']
    MC = V.get('motion') or {}
    oid = order['id']
    ref = gen.iref(oid, idx)
    p = biz['profile']
    log = log or (lambda msg, lvl='info': core.log(oid, msg, lvl))
    workdir = os.path.join(ctx['wd'], 'v%d' % idx)
    os.makedirs(workdir, exist_ok=True)
    rel = 'video/video%02d_%s.mp4' % (n, funnel)
    final = os.path.join(ctx['pack'], rel)
    os.makedirs(os.path.dirname(final), exist_ok=True)
    meta_p = os.path.join(workdir, 'motion_result.json')
    if os.path.isfile(final) and os.path.isfile(meta_p):
        return json.load(open(meta_p))
    t_start = time.monotonic()
    bkey = brand_key(order, biz)
    recent = recent_signatures(bkey, int(MC.get('anti_dup_last_n', 5)))
    seed = int.from_bytes(hashlib.sha256(('%s:%s:%s' % (oid, idx, funnel)).encode()).digest()[:8], 'big')
    rng = random.Random(seed)
    site_meta, site_imgs = site_visuals(biz, ctx['wd'], log)
    if site_imgs:  # real images from the customer's own site join the photo catalog (same text/size/aspect rules)
        biz = dict(biz, images=list(biz.get('images') or []) + [x[0] for x in site_imgs],
                   image_sources=list(biz.get('image_sources') or []) + [{'path': x[0], 'label': x[1]} for x in site_imgs])
    photos = photo_catalog(biz, mode='native' if visual_path(p) == 'local' else 'classic')
    if visual_path(p) == 'saas':
        try:
            from PIL import Image
            for i, path in enumerate(gen.uploaded_photos(biz)):
                try:
                    with Image.open(path) as im:
                        w, h = im.size
                except Exception:
                    continue
                site_meta['upload_%d' % i] = {'id': 'site_upload_%d' % i, 'path': path, 'w': w, 'h': h}
        except Exception as e:
            log('uploaded screenshots skipped: %s' % type(e).__name__, 'warn')
    clip_allowed = int(m.get('ai_clips_per_video', 1)) > 0 and bool(MC.get('allow_clip', True))
    if clip_allowed and site_meta and is_software(p):
        clip_allowed = False  # software/SaaS: real screenshot mock scenes beat generic AI b-roll
        log('motion clip skipped: software business with website screenshots')
    spec_p = os.path.join(workdir, 'motion_spec.json')
    if os.path.isfile(spec_p):
        spec = json.load(open(spec_p))
    else:
        style = pick_style(recent, rng)
        llm = llm_fn or (lambda msgs, mt: gen._llm_paid(order, m, msgs, mt, ref))
        spec, source, errs = build_spec(order, biz, funnel, topic, m, photos, clip_allowed, style, recent, llm, rng, site=bool(site_meta))
        if source == 'fallback' and biz.get('qc_hard_stop'):
            # v2 QC gate (11 Dec 2026): never deliver the generic profile template; do_short retries once, then the order fails honestly
            raise RuntimeError('qc_stop: generic fallback spec (LLM spec invalid: %s)' % '; '.join(errs[:3])[:200])
        if biz.get('qc_hard_stop'):
            import strategy
            spec['beats'] = strategy.scrub_obj(spec['beats'])
        spec['source'] = source
        spec['voice'] = _voice_for(p, recent, rng)
        if errs:
            log('motion spec %s; LLM spec errors seen: %s' % (source, '; '.join(errs[:8])), 'warn')
        json.dump(spec, open(spec_p, 'w'), ensure_ascii=False, indent=1)
    if spec.get('look') not in LOOKS and not MC.get('legacy_looks'):
        spec['look'] = 'v2'
    elif spec.get('look') not in LOOKS + LEGACY_LOOKS:
        spec['look'] = look_for(spec, recent, seed)
    json.dump(spec, open(spec_p, 'w'), ensure_ascii=False, indent=1)
    # --- optional Veo-lite clip, only for the footage beat it illustrates
    clip_src = os.path.join(workdir, 'ai_clip.mp4')
    clip_info = None
    fi = next((i for i, b in enumerate(spec['beats']) if b['type'] == 'footage'), None)
    if fi is not None and not os.path.isfile(clip_src):
        model = m.get('paid_video_clip')
        secs = int(m.get('video_clip_seconds') or 6)
        prompt = clip_prompt_for(spec, p, spec['beats'][fi])
        try:
            gen.budget_gate(order, c['models']['est_cost_usd']['video_per_second'].get(model, 0.4) * secs + 0.1)
            data, clip_info = core.gen_video_clip(model, prompt, 'paid', ref, duration=secs)
            clip_info['prompt'] = prompt[:600]
            open(clip_src, 'wb').write(data)
            clip_info['model'] = model
            json.dump(clip_info, open(os.path.join(workdir, 'ai_clip.json'), 'w'))
            log('motion clip %s ok' % model)
        except Exception as e:
            log('motion clip skipped (%s): %s' % (type(e).__name__, str(e)[:160]), 'warn')
    if fi is not None and not os.path.isfile(clip_src):
        b = spec['beats'][fi]
        b['type'], b['variant'] = ('showcase', 'full') if photos else ('statement', 'center')
        if photos:
            b['photos'] = [photos[fi % len(photos)]['id']]
        if not b.get('text'):
            b['text'] = ' '.join(_s(b.get('vo')).split()[:6])
        json.dump(spec, open(spec_p, 'w'), ensure_ascii=False, indent=1)
    elif os.path.isfile(clip_src) and clip_info is None:
        try:
            clip_info = json.load(open(os.path.join(workdir, 'ai_clip.json')))
        except (OSError, ValueError):
            clip_info = {'cached': True}
    # --- voice-over per beat (timed)
    vo_meta_p = os.path.join(workdir, 'motion_vo.json')
    if os.path.isfile(vo_meta_p):
        vo_meta = json.load(open(vo_meta_p))
    else:
        lines = [b['vo'] for b in spec['beats']]
        paths, info, aligns = tts.synth_lines_timed(lines, p, order['tts_provider'] or c['tts']['default_provider'], workdir, oid,
                                                    voice_name=spec.get('voice'), prefix='mvo')
        vo_meta = {'paths': paths, 'info': info, 'aligns': aligns, 'durs': [probe_duration(x) for x in paths]}
        json.dump(vo_meta, open(vo_meta_p, 'w'))
    # Nov 22 2026: profile motion_mode='explainer' (pethalvoid B2B edu) -> calm VO-cued renderer style, calm pacing
    explainer = p.get('motion_mode') == 'explainer'
    beats, offsets, total_f = timeline(spec, vo_meta['durs'], 'calm' if explainer else (spec.get('pace') or 'snappy'))
    v2 = spec.get('look') == 'v2' and not explainer
    music = music_offset = None
    md = c.get('music_dir')
    v2_meta = {}
    if v2:
        import motion_v2
        # music first: cuts and element entrances snap to its beat grid
        if md and os.path.isdir(md):
            recent_tracks = [r.get('music') for r in recent if r.get('music')]
            if p.get('content_language') == 'en':
                recent_tracks += recent_en('music')[:int(c.get('music_recent_en_n', 6))]
            music, music_offset = motion_v2.pick_music(md, seed, total_f / FPS, recent_tracks)
        grid = motion_v2.beat_grid(music)
        if music:
            music_offset = motion_v2.align_offset(grid, music_offset)
        gfr, gstrong = motion_v2.grid_frames(grid, music_offset or 0.0, total_f + 120)
        beats, offsets, total_f, snap_stats = motion_v2.snap_cuts(beats, vo_meta['durs'], gfr, {k: v['min_frames'] for k, v in SCENES.items()})
        if total_f > MAX_FRAMES:
            beats, offsets, total_f = timeline(spec, vo_meta['durs'], spec.get('pace') or 'snappy')
            snap_stats = {'snapped': 0, 'cuts': len(beats) - 1, 'note': 'over 45s after snapping'}
        v2_meta = {'grid_frames': gfr, 'bpm': (grid or {}).get('bpm'), 'snap': snap_stats}
    deco_rng, prev = random.Random(seed + 11), None
    for b in beats:
        b['deco'] = deco_rng.choice([d for d in ('circle', 'band', 'ring', 'corner', 'none') if d != prev])
        prev = b['deco']
    captions = []
    for i, b in enumerate(beats):
        words = word_times(b['vo'], (vo_meta['aligns'] or [None] * len(beats))[i], vo_meta['durs'][i])
        end_f = offsets[i] + int(math.ceil(vo_meta['durs'][i] * FPS)) + 6
        phr = phrases_for(words, offsets[i], end_f)
        captions += phr
        annotate_vo(b, words, phr, offsets[i], sum(x['frames'] for x in beats[:i]))
    palette = palette_for(spec.get('palette_style') or 'midnight', brand_colors(p, biz.get('colors')), seed)
    files = {'photos': {}}
    used = {pid for b in beats if b['type'] == 'showcase' for pid in b.get('photos') or []}
    for ph in photos:
        if ph['id'] in used:
            files['photos'][ph['id']] = ph['path']
    # v9 (Nov 10 2026): a showcase 'full' photo with burned-in text (e.g. a frame of a sample promo video) is shown whole
    # (renderer fit='contain': floating card, no crop/punch-in), so its headline is never clipped mid-word
    text_ids = {ph['id'] for ph in photos if ph['id'] in used and (photo_check(ph['path']).get('text_words') or [])}
    for b in beats:
        if b['type'] == 'showcase' and b.get('variant') == 'full' and any(x in text_ids for x in b.get('photos') or []):
            b['fit'] = 'contain'
    site_props = {}
    if site_meta and (spec.get('look') == 'native' or any(b['type'] == 'website' for b in beats)):
        for key, sm in site_meta.items():
            files['photos'][sm['id']] = sm['path']
            site_props[key] = {'id': sm['id'], 'w': sm['w'], 'h': sm['h']}
    if spec.get('look') == 'native':
        for ph in photos:
            files['photos'].setdefault(ph['id'], ph['path'])
    parts_props, cutouts, brand_style_v2 = [], {}, None
    if v2:
        import motion_v2
        site_url = site_url_for(biz)
        cap = motion_v2.site_parts(site_url, ctx['wd'], log) if site_url else {}
        for key in ('d_hero', 'm_hero', 'm_s1'):
            sm = site_meta.get(key)
            if sm and len(files['photos']) < 11:
                files['photos'][sm['id']] = sm['path']
                site_props[key] = {'id': sm['id'], 'w': sm['w'], 'h': sm['h']}
        if visual_path(p) == 'local':
            for ph in photos:
                if ph['id'] in files['photos'] and len(files['photos']) < 11:
                    cp = motion_v2.cutout(ph['path'], os.path.join(workdir, 'cutouts'))
                    if cp:
                        cid = ('cut_' + ph['id'])[:20]
                        files['photos'][cid] = cp
                        cutouts[ph['id']] = cid
        for pid, part in motion_v2.pick_parts(cap, max(0, 12 - len(files['photos']))):
            files['photos'][pid] = part['path']
            parts_props.append({'id': pid, 'kind': part['kind'], 'w': part['pw'], 'h': part['ph'], 'text': _s(part.get('text'))[:120],
                                'radius': part.get('radius') or 0})
        brand_style_v2 = motion_v2.brand_style(cap, palette, visual_path(p))
        brand_style_v2['headline'] = _s(((cap or {}).get('brand') or {}).get('headline'))[:120]
        # hook archetype + which parts each scene animates
        visual_parts = [x['id'] for x in parts_props if x['kind'] in ('shot', 'card', 'price', 'review')]
        recent_arch = [r.get('hook_arch') for r in recent if r.get('hook_arch')]
        n_photos = len([1 for b in beats if b['type'] == 'showcase' for _ in b.get('photos') or []])
        arch = motion_v2.pick_hook(visual_path(p), bool(site_props.get('d_hero') or site_props.get('m_hero')), n_photos, len(visual_parts), recent_arch, rng)
        beats[0]['arch'] = arch
        beats[0]['typed'] = site_host_for = re.sub(r'^https?://(www\.)?', '', site_url or '').split('/')[0][:32]
        hero_photo = next((pid for b in beats if b['type'] == 'showcase' for pid in b.get('photos') or []), None)
        beats[0]['parts'] = (visual_parts[:3] if visual_path(p) == 'saas' else []) or ([hero_photo] if hero_photo else visual_parts[:2])
        if hero_photo and hero_photo not in files['photos']:
            ph = next((x for x in photos if x['id'] == hero_photo), None)
            if ph:
                files['photos'][hero_photo] = ph['path']
        if arch == 'deck':
            beats[0]['parts'] = [pid for b in beats if b['type'] == 'showcase' for pid in b.get('photos') or []][:4]
            for pid in beats[0]['parts']:
                ph = next((x for x in photos if x['id'] == pid), None)
                if ph:
                    files['photos'].setdefault(pid, ph['path'])
        rest = [x for x in visual_parts if x not in beats[0]['parts']] or visual_parts
        for b in beats:
            if b['type'] == 'website':
                b['parts'] = rest[:3]
            elif b['type'] in ('benefits', 'problem', 'statement', 'stat', 'quote', 'before_after') and rest:
                b['backdrop'] = rest[(beats.index(b)) % len(rest)]
        motion_v2.fix_cta(beats, _s(p.get('business_name')), site_host_for)
        motion_v2.add_cues(beats, v2_meta.get('grid_frames') or [])
        spec['hook_arch'] = arch
    clip_frames = None
    if os.path.isfile(clip_src) and any(b['type'] == 'footage' for b in beats):
        files['clip'] = clip_src
        clip_frames = int(probe_duration(clip_src) * FPS) or 180
    site_host = re.sub(r'^https?://(www\.)?', '', site_url_for(biz) or '').split('/')[0]
    lang = 'en' if p.get('content_language') == 'en' else 'id'
    if lang == 'en':
        globalize_beats(beats)
    props = {'lang': lang, 'beats': beats, 'palette': palette, 'brand': {'name': _s(p.get('business_name')), 'handle': _s(p.get('handle')), 'site': site_host},
             'captions': captions, 'backgroundStyle': spec.get('background') or 'blobs', 'seed': seed % 1000,
             'assets': {'clipFrames': clip_frames}, 'look': spec.get('look') or 'device', 'siteMeta': site_props,
             'visualPath': visual_path(p)}
    if explainer:
        props['mode'] = 'explainer'
    if v2:
        props.update({'look': 'v2', 'parts': parts_props, 'cutouts': cutouts, 'brandStyle': brand_style_v2, 'siteMeta': site_props})
    silent = os.path.join(workdir, 'motion_visual.mp4')
    t0 = time.monotonic()
    res = render_remote(props, files, silent, int(MC.get('render_timeout_s', 600)))
    render_secs = round(time.monotonic() - t0, 1)
    # --- v8 pre-delivery QC gate: blank frames, holds > 2.8s, clipped/overlapping text; one fixed re-render; never blocks
    qc = None
    if MC.get('qc_gate', True):
        import videoqc
        t_qc = time.monotonic()
        # explainer: calm layout -> a 'hold' = no new on-screen element (lower change threshold) for > 4s
        qc = videoqc.check_video(silent, beats, **({'hold_limit': float(MC.get('explainer_hold_s', 4.0)), 'hold_thr': 4.0} if explainer else {}))
        log('motion qc: %s (%.0fs)' % (videoqc.summary(qc), time.monotonic() - t_qc), 'info' if qc.get('ok') else 'warn')
        elapsed = time.monotonic() - t_start
        budget = float(MC.get('time_budget_s', 290))
        # a re-render costs about one more render + QC pass; skip it (logged, first render delivered) if it would break the 5-min budget
        est = elapsed + render_secs + 25
        if explainer and not qc.get('ok'):
            qc['rerender_skipped'] = 'explainer mode: QC fixes (safe text / extra cuts) do not apply'
            log('motion qc re-render skipped (explainer mode)', 'warn')
        elif not qc.get('ok') and not qc.get('error') and qc.get('fail_beats') and est > budget:
            qc['rerender_skipped'] = 'time budget: %.0fs elapsed + ~%.0fs re-render > %.0fs' % (elapsed, render_secs + 25, budget)
            log('motion qc re-render skipped (%s); delivering first render' % qc['rerender_skipped'], 'warn')
        elif not qc.get('ok') and not qc.get('error') and qc.get('fail_beats'):
            props2, fix_notes = qc_fix_props(props, qc)
            silent2 = os.path.join(workdir, 'motion_visual_qc.mp4')
            try:
                t1 = time.monotonic()
                render_remote(props2, files, silent2, int(MC.get('render_timeout_s', 600)))
                render_secs += round(time.monotonic() - t1, 1)
                qc2 = videoqc.check_video(silent2, props2['beats'])
                better = len(qc2.get('fail_beats') or []) <= len(qc.get('fail_beats') or [])
                log('motion qc re-render (%s): %s -> %s' % (', '.join(fix_notes), videoqc.summary(qc2), 'used' if better else 'kept first render'),
                    'info' if qc2.get('ok') else 'warn')
                if better:
                    os.replace(silent2, silent)
                    props, beats = props2, props2['beats']
                    qc = dict(qc2, rerendered=True, first_fail_beats=qc.get('fail_beats'), fixes=fix_notes)
                else:
                    qc['rerender_rejected'] = True
            except Exception as e:
                log('motion qc re-render failed (%s); delivering first render' % type(e).__name__, 'warn')
        save_grid(silent, os.path.join(workdir, 'qc_grid.jpg'))
    sfx = ensure_sfx()
    events = [(sfx['whoosh'], b_from - 3, 0.35) for b_from in [sum(x['frames'] for x in beats[:i]) for i in range(1, len(beats))]]
    events.append((sfx['pop'], sum(x['frames'] for x in beats[:-1]) + 10, 0.35))
    if v2:
        import motion_v2
        s2 = motion_v2.ensure_sfx_v2(SFX_DIR)
        if len(s2) == len(motion_v2.SFX_V2):
            events = motion_v2.sfx_events(beats, s2)
    if not v2:
        music, music_offset = None, 0.0
    if md and os.path.isdir(md):
        recent_tracks = [r.get('music') for r in recent if r.get('music')]
        en_render = p.get('content_language') == 'en'
        if en_render:  # English renders: avoid tracks used by the last N English videos of ANY brand
            recent_tracks += recent_en('music')[:int(c.get('music_recent_en_n', 6))]
        if not v2:
            music, music_offset = gen.pick_music(oid, idx, funnel, md, total_f / FPS, recent_tracks)
        if en_render and music:
            remember_en('music', os.path.relpath(music, md))
            remember_en('voice', spec.get('voice'))
    mix_audio(silent, final, vo_meta['paths'], offsets, total_f, music, music_offset, events, V.get('threads', 2))
    quality = None
    if v2:
        try:
            import videoqc, motion_v2
            quality = videoqc.quality_bar(final, beats, props, motion_v2.beat_alignment(beats, v2_meta.get('grid_frames') or []))
            log('motion v2 quality bar: %s %s' % ('ok' if quality['ok'] else 'FAIL', '; '.join(quality['fails'])), 'info' if quality['ok'] else 'warn')
        except Exception as e:
            log('quality bar skipped: %s' % type(e).__name__, 'warn')
    spec['music'] = os.path.relpath(music, md) if music else None
    remember(bkey, ref, spec)
    json.dump(spec, open(spec_p, 'w'), ensure_ascii=False, indent=1)
    result = {'title': next((b.get('text') for b in beats if b.get('text')), _s(p.get('business_name'))), 'files': [rel],
              'caption': gen.strip_tags(spec.get('caption')), 'hashtags': gen.norm_tags(spec.get('hashtags'), spec.get('caption')),
              'funnel': funnel, 'voice': vo_meta['info'], 'seconds': round(total_f / FPS, 1), 'ai_clip': clip_info,
              'music': bool(music), 'music_track': spec['music'], 'music_offset_s': music_offset if music else None,
              'engine': 'remotion', 'spec_source': spec.get('source'), 'scenes': ['%s:%s' % (b['type'], b['variant']) for b in beats],
              'palette': spec.get('palette_style'), 'render_secs': render_secs, 'motion_secs': round(time.monotonic() - t_start, 1),
              'qc': ({k: qc.get(k) for k in ('ok', 'fail_beats', 'longest_hold', 'holds', 'blank', 'rerendered', 'first_fail_beats', 'fixes', 'error')} if qc else None),
              'site_screens': sorted(site_meta), 'mode': props.get('mode'),
              'vo_timing': 'aligned' if any(vo_meta.get('aligns') or []) else 'estimated', 'quality': quality, 'look': props.get('look')}
    json.dump(result, open(meta_p, 'w'), ensure_ascii=False)
    log('motion short done %.1fs video, render %.1fs, scenes %s' % (total_f / FPS, render_secs, ','.join(result['scenes'])))
    return result


def usable_paths(biz, paths):
    """Filter a photo pool (legacy ffmpeg fallback) with the same burned-in-text / label / size rules."""
    labels = {row.get('path'): _s(row.get('label')) for row in biz.get('image_sources', []) if isinstance(row, dict)}
    return [x for x in paths if x and os.path.isfile(x) and photo_check(x, labels.get(x, '')).get('ok')]
