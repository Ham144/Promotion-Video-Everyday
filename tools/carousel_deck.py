"""Carousel deck generator + publisher for B2B organic (Pethalvoid / Horizon Paradigm).

Generates 4 square slides (1080x1080 PNG) from a JSON brief and a single PDF
(for LinkedIn document/carousel post), then publishes:
  - LinkedIn: PDF carousel via n8n workflow "Rachel – Publish Approved"
    (existing LI PDF nodes; package content_format='carousel', enabled_formats=['li_pdf']).
  - X: 4 PNGs as a multi-image post via free Buffer (kind='carousel', max 4 images).
IG and FB stay video Reel and are NOT touched by this script.

Branding (restyled 11 Dec 2026): imperial navy-gold. Navy #0E1C2C bg, gold #C9A24A-#D4B06A accents,
cream #F3EAD7 text; Cormorant Garamond headlines, Cinzel labels, Inter available. Fonts+logo in assets/brand/.
Text is rendered with PIL so it is exact. Old yellow/black version: backup-navygold-20261211/tools/carousel_deck.py.
No AI image generation, no invented numbers, no burner domains, no B2C topics.
Never mix brand #1 (AI/Fullstack, Horizon Paradigm) with #2 (GTM/Outbound, Pethalvoid).

Usage:
  venv/bin/python tools/carousel_deck.py generate <brief.json> --out <dir>
      -> writes slide1.png..slide4.png, deck.pdf, manifest.json
  venv/bin/python tools/carousel_deck.py publish <deck-dir> [--live]
      -> dry run by default (no live post). --live posts to LinkedIn + X.
  venv/bin/python tools/carousel_deck.py check <deck-dir>
      -> verifies public URLs + n8n gate (no live post).

Brief JSON format:
  {
    "id": "pethalvoid-10inbox-20261201",
    "brand": "pethalvoid",              # or "horizon"
    "site": "pethalvoid.com",           # or "horizonparadigm.com"
    "topic": "Sending 100 cold emails a day from 1 inbox kills your domain",
    "caption_linkedin": "...",          # LinkedIn caption (<=3000 chars)
    "x_caption": "...",                 # X caption (<=280 chars, fit_x trims)
    "slides": [
      {"kind": "hook", "text": "...", "sub": "..."},
      {"kind": "fail", "heading": "...", "lines": ["...", "..."]},
      {"kind": "system", "heading": "...", "lines": ["...", "..."]},
      {"kind": "lesson", "text": "...", "cta": "pethalvoid.com"}
    ]
  }
"""
import datetime
import json
import os
import shutil
import sys
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))  # rachel-shop root: n8n_publish, social_post

W, H = 1080, 1080
# Navy-gold imperial brand (11 Dec 2026): navy #0E1C2C, gold #C9A24A-#D4B06A, cream #F3EAD7.
NAVY = (14, 28, 44)
NAVY_HI = (20, 40, 61)   # #14283d centre glow
NAVY_LO = (9, 19, 32)    # #091320 edge
GOLD = (201, 162, 74)
GOLD2 = (212, 176, 106)
CREAM = (243, 234, 215)
MUTED = (185, 168, 138)
BRAND_DIR = os.path.join(os.path.dirname(_HERE), 'assets', 'brand')
F_SERIF = os.path.join(BRAND_DIR, 'CormorantGaramond-VariableFont_wght.ttf')
F_CINZEL = os.path.join(BRAND_DIR, 'Cinzel-VariableFont_wght.ttf')
F_INTER = os.path.join(BRAND_DIR, 'Inter-Variable.ttf')
LOGO = os.path.join(BRAND_DIR, 'logo-gold.png')
MARGIN = 110
CONTENT_W = W - 2 * MARGIN
TAGS = {1: 'AGGRESSIVE MULTICHANNEL OUTBOUND'}
TAG_DEFAULT = 'YOUR PRIMARY DOMAIN STAYS UNTOUCHED'
_FCACHE = {}
_FEAT = ['lnum']  # lining figures (Cormorant defaults to old-style numerals)


def _vfont(path, size, weight):
    from PIL import ImageFont
    key = (path, size, weight)
    if key not in _FCACHE:
        f = ImageFont.truetype(path, size)
        try:
            axes = f.get_variation_axes()
            vals = [weight if (a.get('name') in (b'Weight', 'Weight')) else a.get('default') for a in axes]
            f.set_variation_by_axes(vals)
        except Exception:
            pass
        _FCACHE[key] = f
    return _FCACHE[key]


def _serif(size, weight=700):
    return _vfont(F_SERIF, size, weight)


def _cinzel(size, weight=600):
    return _vfont(F_CINZEL, size, weight)


def _font(size, bold=True):  # kept for backward compatibility
    return _serif(size, 700 if bold else 500)


def _spaced_w(d, text, f, track):
    return sum(d.textlength(c, font=f, features=_FEAT) for c in text) + track * max(0, len(text) - 1)


def _text_spaced(d, xy, text, f, fill, track):
    x, y = xy
    for c in text:
        d.text((x, y), c, font=f, features=_FEAT, fill=fill)
        x += d.textlength(c, font=f, features=_FEAT) + track


def _wrap(d, text, f, width):
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f, features=_FEAT) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit(d, text, width, max_h, start, weight=700, min_size=34, gap=1.05, step=4):
    size = start
    while size >= min_size:
        f = _serif(size, weight)
        lines = _wrap(d, text, f, width)
        widest = max([d.textlength(l, font=f, features=_FEAT) for l in lines] or [0])
        if int(size * gap) * len(lines) <= max_h and widest <= width:
            return f, lines
        size -= step
    f = _serif(min_size, weight)
    return f, _wrap(d, text, f, width)


def _gold_gradient_text(im, xy, text, f):
    """Draw text filled with a vertical gold gradient (#E6C98A -> #D4B06A -> #C9A24A)."""
    from PIL import Image, ImageDraw
    d0 = ImageDraw.Draw(im)
    w = int(d0.textlength(text, font=f, features=_FEAT)) + 8
    asc, desc = f.getmetrics()
    h = asc + desc + 8
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).text((0, 0), text, font=f, features=_FEAT, fill=255)
    grad = Image.new('RGB', (1, h))
    for yy in range(h):
        t = yy / max(1, h - 1)
        if t < .45:
            a, b, u = (230, 201, 138), (212, 176, 106), t / .45
        else:
            a, b, u = (212, 176, 106), (201, 162, 74), (t - .45) / .55
        grad.putpixel((0, yy), tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    grad = grad.resize((w, h))
    im.paste(grad, (int(xy[0]), int(xy[1])), mask)


def _draw_lines(im, d, lines, f, x, y, fill=CREAM, gap=1.05, center=False, gold_from=None):
    """gold_from: index of the first line drawn in gold gradient (None = none)."""
    for i, ln in enumerate(lines):
        xx = (W - d.textlength(ln, font=f, features=_FEAT)) / 2 if center else x
        if gold_from is not None and i >= gold_from:
            _gold_gradient_text(im, (xx, y), ln, f)
        else:
            d.text((xx, y), ln, font=f, features=_FEAT, fill=fill)
        y += int(f.size * gap)
    return y


def _hline(im, x0, x1, y, alpha, color=GOLD):
    """1px horizontal rule fading out at both ends."""
    from PIL import Image
    n = x1 - x0
    for i in range(n):
        t = i / max(1, n - 1)
        fade = min(1.0, t / .15, (1 - t) / .15)
        a = alpha * max(0.0, fade)
        px = im.getpixel((x0 + i, y))
        im.putpixel((x0 + i, y), tuple(int(px[k] * (1 - a) + color[k] * a) for k in range(3)))


def _rect_alpha(im, box, alpha, width=1, color=GOLD):
    from PIL import Image, ImageDraw
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rectangle(box, outline=color + (int(255 * alpha),), width=width)
    im.paste(Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB'))


def _background():
    from PIL import Image
    import numpy as np
    yy, xx = np.mgrid[0:H, 0:W].astype('float32')
    cx, cy = W * .5, H * .38
    r = np.sqrt(((xx - cx) / (W * .78)) ** 2 + ((yy - cy) / (H * .85)) ** 2)  # approx ellipse farthest-corner
    t = np.clip(r, 0, 1)[..., None]
    c0, c1, c2 = np.array(NAVY_HI, 'float32'), np.array(NAVY, 'float32'), np.array(NAVY_LO, 'float32')
    out = np.where(t < .55, c0 + (c1 - c0) * (t / .55), c1 + (c2 - c1) * ((t - .55) / .45))
    return Image.fromarray(out.astype('uint8'), 'RGB')


def _logo(im, size, pos):
    from PIL import Image
    lg = Image.open(LOGO).convert('RGBA').resize((size, size), Image.LANCZOS)
    im.paste(lg, pos, lg)


def _slide_base(site, k, n, tag=None, frame_only_top=False):
    from PIL import ImageDraw
    im = _background()
    _rect_alpha(im, (40, 40, W - 41, H - 41), .75, 2)
    _rect_alpha(im, (52, 52, W - 53, H - 53), .22, 1)
    d = ImageDraw.Draw(im)
    f = _cinzel(22, 600)
    _text_spaced(d, (96, 84), 'PETHALVOID', f, GOLD2, 22 * .34)
    cnt = '%02d / %02d' % (k, n)
    cw = _spaced_w(d, cnt, f, 22 * .22)
    _text_spaced(d, (W - 96 - cw, 84), cnt, f, GOLD2, 22 * .22)
    _hline(im, 96, W - 96, 136, .8)
    if tag is not False:
        _hline(im, 96, W - 96, H - 140, .55)
        t = tag or TAGS.get(k, TAG_DEFAULT)
        ft = _cinzel(18, 500)
        _text_spaced(d, (96, H - 84 - 22), t, ft, (173, 144, 88), 18 * .3)
        _logo(im, 64, (W - 92 - 64, H - 62 - 64))
    return im, d


def _eyebrow(im, d, text, y, color=GOLD2, size=28, track=.42):
    f = _cinzel(size, 600)
    # shrink long labels so they stay on one line
    while _spaced_w(d, text, f, size * track) > CONTENT_W and size > 18:
        size -= 2
        f = _cinzel(size, 600)
    w = _spaced_w(d, text, f, size * track)
    _text_spaced(d, ((W - w) / 2, y), text, f, color, size * track)
    return y + int(size * 1.2)


def _ornament(im, y):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    cx = W // 2
    for i in range(120):  # left rule fades in toward the diamond, right mirrors
        a = i / 119
        for sx, x in ((0, cx - 22 - 120 + i), (1, cx + 22 + 119 - i)):
            px = im.getpixel((x, y))
            im.putpixel((x, y), tuple(int(px[k] * (1 - a * .8) + GOLD[k] * a * .8) for k in range(3)))
    d.polygon([(cx, y - 6), (cx + 6, y), (cx, y + 6), (cx - 6, y)], fill=GOLD2)


def slide_hook(s, site, k, n):
    im, d = _slide_base(site, k, n)
    sub = (s.get('sub') or '').strip()
    short_sub = bool(sub) and len(sub) <= 34
    top, bottom = 160, H - 160
    y0 = top
    if short_sub:
        y0 = _eyebrow(im, d, sub.rstrip('.').upper(), top + 70)
        _ornament(im, y0 + 22)
        top = y0 + 40
    f, lines = _fit(d, s['text'], CONTENT_W, (bottom - top) - (170 if (sub and not short_sub) else 0) - 40, 170, 700, 64, 1.0)
    block_h = int(f.size * 1.0) * len(lines)
    extra = 0
    f2 = lines2 = None
    if sub and not short_sub:
        f2, lines2 = _fit(d, sub, CONTENT_W - 60, 150, 44, 500, 30, 1.2)
        extra = 40 + int(f2.size * 1.2) * len(lines2)
    y = top + max(0, ((bottom - top) - block_h - extra) // 2)
    gold_from = len(lines) - 1 if len(lines) > 1 else None
    y = _draw_lines(im, d, lines, f, 0, y, fill=CREAM, gap=1.0, center=True, gold_from=gold_from)
    if f2:
        _draw_lines(im, d, lines2, f2, 0, y + 40, fill=GOLD2, gap=1.2, center=True)
    return im


def slide_bullets(s, site, k, n, heading_size=72, body_size=48, top=200, body_top=380):
    im, d = _slide_base(site, k, n)
    label = 'THE OLD WAY' if s.get('kind') == 'fail' else 'OUR SYSTEM'
    kind_fail = s.get('kind') == 'fail'
    y = _eyebrow(im, d, label, 176, color=(185, 168, 138) if kind_fail else GOLD2, size=26)
    _ornament(im, y + 20)
    area_top, area_bot = y + 52, H - 170
    lines_in = s['lines']
    # find the largest sizes that fit the whole block
    hs, bs = 86, 62
    while True:
        hf, hl = _fit(d, s['heading'], CONTENT_W, 400, hs, 700, 52, 1.04)
        bf = _serif(bs, 600)
        blocks = [_wrap(d, ln, bf, CONTENT_W - 56) for ln in lines_in]
        gap_items = int(bs * .36)
        total = int(hf.size * 1.04) * len(hl) + 34 + sum(int(bs * 1.1) * len(b) for b in blocks) + gap_items * (len(blocks) - 1)
        if total <= area_bot - area_top or bs <= 34:
            break
        bs -= 2
        hs = max(60, hs - 2)
    yy = area_top + max(0, ((area_bot - area_top) - total) // 2)
    yy = _draw_lines(im, d, hl, hf, MARGIN, yy, fill=CREAM, gap=1.04)
    yy += 34
    for b in blocks:
        dy = yy + int(bs * .6)
        d.polygon([(MARGIN + 7, dy - 7), (MARGIN + 14, dy), (MARGIN + 7, dy + 7), (MARGIN, dy)], fill=GOLD2)
        for ln in b:
            d.text((MARGIN + 42, yy), ln, font=bf, features=_FEAT, fill=CREAM)
            yy += int(bs * 1.1)
        yy += gap_items
    return im


def slide_lesson(s, site, k, n):
    import re
    im, d = _slide_base(site, k, n, tag=False)
    cta = (s.get('cta') or site).upper()
    top, bottom = 160, H - 160
    # headline block: up to 330px, logo 200px, cta line
    f, lines = _fit(d, s['text'], CONTENT_W, 400, 108, 700, 56, 1.02)
    sentences = [t for t in re.split(r'(?<=[.!?])\s+', s['text'].strip()) if t]
    # gold applies to the last sentence's lines when the lesson has several sentences
    gold_from = None
    if len(sentences) > 1:  # last sentence starts on its own line, in gold
        head = _wrap(d, ' '.join(sentences[:-1]), f, CONTENT_W)
        tail = _wrap(d, sentences[-1], f, CONTENT_W)
        lines = head + tail
        gold_from = len(head)
        if int(f.size * 1.02) * len(lines) > 400:  # re-fit smaller with the split lines
            for sz in range(f.size - 4, 55, -4):
                f = _serif(sz, 700)
                head = _wrap(d, ' '.join(sentences[:-1]), f, CONTENT_W)
                tail = _wrap(d, sentences[-1], f, CONTENT_W)
                lines = head + tail
                gold_from = len(head)
                if int(sz * 1.02) * len(lines) <= 400:
                    break
    elif len(lines) > 1:
        gold_from = len(lines) - 1
    block_h = int(f.size * 1.02) * len(lines)
    logo_sz, gap1, ctaf = 200, 52, _cinzel(36, 600)
    total = block_h + gap1 + logo_sz + 40 + 44
    y = top + max(0, ((bottom - top) - total) // 2)
    y = _draw_lines(im, d, lines, f, 0, y, fill=CREAM, gap=1.02, center=True, gold_from=gold_from)
    y += gap1
    _logo(im, logo_sz, ((W - logo_sz) // 2, y))
    y += logo_sz + 40
    track = 36 * .28
    cw = _spaced_w(d, cta, ctaf, track)
    _text_spaced(d, ((W - cw) / 2, y), cta, ctaf, GOLD2, track)
    return im


def generate(brief_path, out_dir):
    from PIL import Image
    brief = json.load(open(brief_path, encoding='utf-8'))
    slides = brief['slides']
    assert len(slides) == 4, 'brief needs exactly 4 slides, got %d' % len(slides)
    site = brief.get('site', 'pethalvoid.com')
    os.makedirs(out_dir, exist_ok=True)
    imgs = []
    for i, s in enumerate(slides, start=1):
        kind = s['kind']
        if kind == 'hook':
            im = slide_hook(s, site, i, 4)
        elif kind in ('fail', 'system'):
            if kind == 'fail':
                im = slide_bullets(s, site, i, 4, heading_size=72, body_size=48, top=200, body_top=380)
            else:
                im = slide_bullets(s, site, i, 4, heading_size=72, body_size=44, top=150, body_top=330)
        elif kind == 'lesson':
            im = slide_lesson(s, site, i, 4)
        else:
            raise ValueError('unknown slide kind: %r' % kind)
        p = os.path.join(out_dir, 'slide%d.png' % i)
        im.save(p, 'PNG')
        imgs.append(im)
    pdf_path = os.path.join(out_dir, 'deck.pdf')
    imgs[0].save(pdf_path, 'PDF', save_all=True, append_images=imgs[1:], resolution=150.0)
    manifest = {
        'id': brief.get('id', 'deck-%s' % datetime.datetime.now().strftime('%Y%m%d')),
        'brand': brief.get('brand', 'pethalvoid'),
        'site': site,
        'topic': brief.get('topic', ''),
        'caption_linkedin': brief.get('caption_linkedin', ''),
        'x_caption': brief.get('x_caption', ''),
        'slides': ['slide%d.png' % i for i in range(1, 5)],
        'pdf': 'deck.pdf',
    }
    with open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8') as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    return manifest


# ---------------- publish ----------------

def _head_ok(url):
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'carousel-publish-check'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200, 'HTTP %s %s %s bytes' % (r.status, r.headers.get('Content-Type'), r.headers.get('Content-Length'))
    except Exception as e:
        return False, 'HEAD failed: %s' % str(e)[:150]


def _public_paths(deck_id, deck_dir, public_dir, public_url):
    """Copy deck files to the public autopost dir with SHORT names.

    The rachel-shop demo route only serves filenames whose base is <=40 chars
    of [a-z0-9_-] and extension in (html|jpg|png|webp|mp4|pdf). Use a short
    hash so names always fit.
    """
    import hashlib
    os.makedirs(public_dir, exist_ok=True)
    tag = hashlib.md5(deck_id.encode()).hexdigest()[:8]
    mapping = {'slide1.png': 'car-%s-s1.png' % tag, 'slide2.png': 'car-%s-s2.png' % tag,
               'slide3.png': 'car-%s-s3.png' % tag, 'slide4.png': 'car-%s-s4.png' % tag,
               'deck.pdf': 'car-%s.pdf' % tag}
    urls = {}
    for name, fn in mapping.items():
        src = os.path.join(deck_dir, name)
        dst = os.path.join(public_dir, fn)
        if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
            shutil.copyfile(src, dst)
        urls[name] = public_url + fn
    return urls


def build_carousel_package(deck_id, topic, caption_linkedin, pdf_url, png_urls):
    return {
        'content_format': 'carousel', 'enabled_formats': ['li_pdf'],
        'topic': (topic or 'Carousel').strip().rstrip('.')[:120] or 'Carousel',
        'language': 'en', 'source': 'rachel-shop-carousel',
        'captions': {'linkedin': (caption_linkedin or '')[:3000], 'instagram': (caption_linkedin or '')[:2200]},
        'media_outputs': {'pdf_url': pdf_url},
        'slides': [{'image_url': u} for u in png_urls],
        'approval': {'source_ref': 'rachel-shop-carousel:%s' % deck_id,
                     'approved_by': 'owner rule (carousel deck approved)',
                     'approved_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                     'publish_state': 'queued', 'blockers': []},
    }


def carousel_blockers(cfg, pkg, status='approved'):
    """Python copy of the n8n Gate for the carousel family (li_pdf only)."""
    b = []
    key = str((cfg.get('security') or {}).get('webhook_api_key') or '')
    if len(key) < 16:
        b.append('rachel_config.security.webhook_api_key missing/short')
    if status != 'approved':
        b.append('package status is %s, not approved' % status)
    if (pkg.get('approval') or {}).get('publish_state') == 'published':
        b.append('package already published')
    if not (cfg.get('publishing') or {}).get('auto_post_enabled'):
        b.append('rachel_config.publishing.auto_post_enabled=false')
    sel = list(dict.fromkeys(x for x in pkg.get('enabled_formats') or [] if isinstance(x, str)))
    if not sel:
        b.append('no formats selected')
    if pkg.get('content_format') != 'carousel' or any(f not in ('ig_carousel', 'fb_carousel', 'li_pdf') for f in sel):
        b.append('formats do not match the carousel family')
    if any(f.startswith('li_') for f in sel) and not ((cfg.get('platforms') or {}).get('linkedin') or {}).get('enabled'):
        b.append('linkedin: platform disabled in rachel_config')
    if not (pkg.get('media_outputs') or {}).get('pdf_url'):
        b.append('pdf_url missing')
    return b


def check_deck(deck_dir):
    import n8n_publish
    manifest = json.load(open(os.path.join(deck_dir, 'manifest.json'), encoding='utf-8'))
    deck_id = manifest['id']
    public_dir = os.environ.get('RACHEL_PUBLIC_MEDIA_DIR') or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', 'web', 'demo', 'autopost')
    public_url = 'https://rachel.pethalvoid.com/mulai/demo/autopost/'
    urls = _public_paths(deck_id, deck_dir, public_dir, public_url)
    out = {'deck_id': deck_id, 'urls': urls, 'head': {}, 'blockers': []}
    for name, url in urls.items():
        ok, msg = _head_ok(url)
        out['head'][name] = {'ok': ok, 'msg': msg}
        if not ok:
            out['blockers'].append('%s not reachable: %s' % (name, msg))
    pkg = build_carousel_package(deck_id, manifest['topic'], manifest['caption_linkedin'], urls['deck.pdf'],
                                 [urls['slide%d.png' % i] for i in range(1, 5)])
    c = n8n_publish.pg()
    cfg = n8n_publish.load_cfg(c)
    out['blockers'] += carousel_blockers(cfg, pkg)
    out['gate_pass'] = not out['blockers']
    return out


def _find_carousel(c, deck_id):
    import n8n_publish
    rows = n8n_publish._q(c, "SELECT id, status, package FROM rachel.rachel_packages WHERE package->'approval'->>'source_ref'=%s ORDER BY id LIMIT 1",
                          ('rachel-shop-carousel:%s' % deck_id,))
    if not rows:
        return None
    pid, status, pkg = rows[0]
    return {'id': pid, 'status': status, 'package': json.loads(pkg) if isinstance(pkg, str) else pkg}


def _ensure_carousel(c, deck_id, pkg):
    import n8n_publish
    cur = _find_carousel(c, deck_id)
    if cur:
        return cur, False
    rows = n8n_publish._q(c, "INSERT INTO rachel.rachel_packages(thesis, package, status) VALUES(%s, %s::jsonb, 'approved') RETURNING id",
                          (pkg['topic'], json.dumps(pkg, ensure_ascii=False)))
    return {'id': rows[0][0], 'status': 'approved', 'package': pkg}, True


def publish_deck(deck_dir, live=False, skip_linkedin=False):
    import n8n_publish
    import social_post
    manifest = json.load(open(os.path.join(deck_dir, 'manifest.json'), encoding='utf-8'))
    deck_id = manifest['id']
    public_dir = os.environ.get('RACHEL_PUBLIC_MEDIA_DIR') or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', 'web', 'demo', 'autopost')
    public_url = 'https://rachel.pethalvoid.com/mulai/demo/autopost/'
    urls = _public_paths(deck_id, deck_dir, public_dir, public_url)
    for name, url in urls.items():
        if skip_linkedin and name == 'deck.pdf':
            continue
        ok, msg = _head_ok(url)
        if not ok:
            raise RuntimeError('%s not reachable: %s' % (name, msg))
    if skip_linkedin:
        if not live:
            return {'dry_run': True, 'deck_id': deck_id, 'urls': urls, 'skip_linkedin': True, 'gate_pass': True}
        x_urls = [urls['slide%d.png' % i] for i in range(1, 5)]
        x_res = social_post.Buffer().post('carousel', x_urls, manifest['x_caption'], services=('twitter',))
        return {'deck_id': deck_id, 'urls': urls, 'linkedin_skipped': True, 'x': x_res}
    pkg = build_carousel_package(deck_id, manifest['topic'], manifest['caption_linkedin'], urls['deck.pdf'],
                                 [urls['slide%d.png' % i] for i in range(1, 5)])
    c = n8n_publish.pg()
    cfg = n8n_publish.load_cfg(c)
    bl = carousel_blockers(cfg, pkg)
    if bl:
        raise RuntimeError('gate blockers: %s' % ('; '.join(bl)))
    if not live:
        return {'dry_run': True, 'deck_id': deck_id, 'urls': urls, 'gate_pass': True}
    # LinkedIn via n8n (carousel package, source_ref rachel-shop-carousel:<deck_id>)
    cur, created = _ensure_carousel(c, deck_id, pkg)
    pid = cur['id']
    key = str((cfg.get('security') or {}).get('webhook_api_key') or '')
    n8n_publish.dispatch(c, pid, key)
    # X via Buffer (carousel, 4 images)
    x_urls = [urls['slide%d.png' % i] for i in range(1, 5)]
    x_res = social_post.Buffer().post('carousel', x_urls, manifest['x_caption'], services=('twitter',))
    state, got, blk = n8n_publish.wait(c, pid, ['linkedin'])
    return {'deck_id': deck_id, 'package_id': pid, 'created': created, 'urls': urls,
            'linkedin_state': state, 'linkedin': got, 'linkedin_blockers': blk, 'x': x_res}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == 'generate':
        brief, out = argv[2], argv[3] if len(argv) > 3 else None
        if out is None:
            print('usage: generate <brief.json> --out <dir>')
            return 2
        if out == '--out':
            out = argv[4]
        m = generate(brief, out)
        print(json.dumps({'ok': True, 'manifest': m}, indent=2, ensure_ascii=False))
        return 0
    if cmd == 'check':
        out = check_deck(argv[2])
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out['gate_pass'] else 1
    if cmd == 'publish':
        live = '--live' in argv
        skip_linkedin = '--skip-linkedin' in argv
        deck_dir = argv[2]
        if live and os.environ.get('AUTOPOST_LIVE', '0').strip() != '1':
            print('refusing live post: AUTOPOST_LIVE is not 1')
            return 2
        out = publish_deck(deck_dir, live=live, skip_linkedin=skip_linkedin)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
