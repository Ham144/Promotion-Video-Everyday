#!/usr/bin/env python3
"""Grid-friendly Instagram Reel cover (1080x1920 JPEG) for the pethalvoid.com B2B educational posts.

Everything important sits inside the centred 1080x1080 square (y 420-1500), so the profile grid
(1:1, 4:5 or 3:4 crop) always shows the full title.
Restyled 11 Dec 2026 to the imperial navy-gold brand (same look as carousel slide 1, tools/carousel_deck.py):
navy #0E1C2C radial background, thin gold double frame, Cinzel "PETHALVOID" wordmark + bucket eyebrow,
Cormorant Garamond hook in cream with highlighted words in gold, small gold flower mark. No yellow, no crown.
Old black/yellow version: backup-navygold-20261211/tools/ig_cover.py.

Usage:
  venv/bin/python tools/ig_cover.py --item 31            # title from queue item (cover_title or caption line 1)
  venv/bin/python tools/ig_cover.py --title "Stop *chasing* leads" --tag "LEAD GEN" --out /tmp/x.jpg
Highlight words with *asterisks*; otherwise the first number (or the last word) is highlighted.
Prints the output path (and the public URL when written to the autopost folder). Sends nothing.
"""
import argparse, json, os, re, sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
FONTS = os.path.join(ROOT, 'fonts')
PUBLIC_DIR = os.environ.get('RACHEL_PUBLIC_MEDIA_DIR') or os.path.join(ROOT, 'web', 'demo', 'autopost')
PUBLIC_URL = 'https://rachel.pethalvoid.com/mulai/demo/autopost/'
W, H = 1080, 1920
SQ_TOP, SQ_BOT = (H - W) // 2, (H + W) // 2          # 420..1500 : the 1:1 grid crop
BG, PANEL, GRIDC = (8, 8, 8), (18, 18, 18), (30, 30, 30)
YEL, GRN, WHITE, GREY = (245, 230, 66), (34, 197, 94), (245, 245, 245), (140, 140, 140)

# Eyebrow buckets (11 Dec 2026). Order = priority: infra first, then multichannel, then GTM.
BUCKETS = [
    ('COLD EMAIL INFRA', r'\b(domains?|inbox(es)?|deliverability|spam|warm-?up|warmed|dns|spf|dkim|dmarc|mailbox(es)?|cold email infra(structure)?|sending)\b'),
    ('MULTICHANNEL', r'\b(sequences?|linked-?in|follow[- ]?ups?|x|twitter|instagram|ig|whats-?app|multi-?channel|touch(es|points)?|dm|dms)\b'),
    ('GTM ENGINEERING', r'\b(gtm|go-to-market|outbound|systems?|pipelines?|leads?|lists?|signals?|enrich(ment|ed)?|automation|automat\w*|ai|agents?|first lines?|prospects?|icp|crm)\b'),
]
DEFAULT_BUCKET = 'OUTBOUND SYSTEMS'
OLD_LABELS = {'AI AGENTS': 'GTM ENGINEERING', 'LEAD GEN': 'GTM ENGINEERING', 'AUTOMATION': 'GTM ENGINEERING',
              'WEBSITES': 'OUTBOUND SYSTEMS'}


def font(name, size, var):
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    try:
        f.set_variation_by_name(var)
    except Exception:
        pass
    return f


def title_font(size):
    return font('Bricolage.ttf', size, 'ExtraBold')


def auto_tag(text):
    t = (text or '').lower()
    for name, rx in BUCKETS:
        if re.search(rx, t):
            return name
    return DEFAULT_BUCKET


def resolve_tag(tag, title):
    """Eyebrow text: explicit tag (old labels mapped to buckets), else bucket from the title."""
    if tag and tag.strip():
        t = tag.strip().upper()
        return OLD_LABELS.get(t, t)
    return auto_tag(title)


def clean_title(raw, max_chars=64):
    t = (raw or '').strip().split('\n')[0]
    t = re.sub(r'https?://\S+|#\w+', '', t)
    t = re.sub(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', '', t).strip(' .:-–—')
    if len(t) > max_chars:                      # cut at a word boundary
        t = t[:max_chars].rsplit(' ', 1)[0].rstrip(',;:-–—')
    return t or 'Automate the boring parts'


def tokens(title):
    """[(word, highlighted)] ; *word* marks highlights, else first number or last word."""
    words = title.split()
    # multi-word *a b* spans
    out, on = [], False
    for w in words:
        s = w.startswith('*'); e = w.endswith('*') and len(w) > 1
        if s: on = True
        out.append((w.strip('*'), on))
        if e: on = False
    if any(h for _, h in out):
        return out
    idx = next((i for i, (w, _) in enumerate(out) if re.search(r'\d', w)), None)
    if idx is not None:                          # number + the word after it ("5 seconds")
        return [(w, idx <= i <= idx + 1) for i, (w, _) in enumerate(out)]
    return [(w, i == len(out) - 1) for i, (w, _) in enumerate(out)]


def wrap(toks, f, maxw, draw):
    lines, cur = [], []
    for tok in toks:
        test = cur + [tok]
        if cur and draw.textlength(' '.join(w for w, _ in test), font=f) > maxw:
            lines.append(cur); cur = [tok]
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def fit(toks, draw, maxw, maxh):
    for size in range(150, 70, -4):
        f = title_font(size)
        lines = wrap(toks, f, maxw, draw)
        lh = int(size * 1.02)
        if len(lines) <= 5 and lh * len(lines) <= maxh and all(
                draw.textlength(' '.join(w for w, _ in l), font=f) <= maxw for l in lines):
            return f, lines, lh
    f = title_font(72)
    return f, wrap(toks, f, maxw, draw)[:5], 74


def render(title, out, tag=None, number=None):
    """Navy-gold cover. Same signature/return as before; output stays a 1080x1920 JPEG."""
    sys.path.insert(0, HERE)
    import carousel_deck as cd
    from PIL import ImageDraw
    import numpy as np
    title = clean_title(title)
    tag = resolve_tag(tag, title)
    # ---- background: navy radial glow (same palette as carousel), 9:16
    yy, xx = np.mgrid[0:H, 0:W].astype('float32')
    r = np.sqrt(((xx - W * .5) / (W * .95)) ** 2 + ((yy - H * .40) / (H * .62)) ** 2)
    t = np.clip(r, 0, 1)[..., None]
    c0, c1, c2 = (np.array(cd.NAVY_HI, 'float32'), np.array(cd.NAVY, 'float32'), np.array(cd.NAVY_LO, 'float32'))
    arr = np.where(t < .55, c0 + (c1 - c0) * (t / .55), c1 + (c2 - c1) * ((t - .55) / .45))
    im = Image.fromarray(arr.astype('uint8'), 'RGB')
    # full-frame thin gold frame (visible when the Reel is opened)
    cd._rect_alpha(im, (36, 36, W - 37, H - 37), .55, 2)
    # grid-safe square (y 420..1500) gets the carousel double frame
    cd._rect_alpha(im, (40, SQ_TOP + 30, W - 41, SQ_BOT - 30), .75, 2)
    cd._rect_alpha(im, (52, SQ_TOP + 42, W - 53, SQ_BOT - 42), .22, 1)
    d = ImageDraw.Draw(im)
    cx = W // 2
    # top: small mark + PETHALVOID wordmark (inside the square)
    mk = 44
    fw = cd._cinzel(30, 600)
    trk = 30 * .34
    ww = cd._spaced_w(d, 'PETHALVOID', fw, trk)
    total = mk + 18 + ww
    x0 = cx - total / 2
    top_y = SQ_TOP + 92
    cd._logo(im, mk, (int(x0), int(top_y - mk / 2 + 4)))
    cd._text_spaced(d, (x0 + mk + 18, top_y - 16), 'PETHALVOID', fw, cd.GOLD2, trk)
    cd._hline(im, 96, W - 96, SQ_TOP + 150, .8)
    # eyebrow (bucket), no pill
    ey = SQ_TOP + 196
    if tag:
        fe = cd._cinzel(28, 600)
        te = 28 * .42
        we = cd._spaced_w(d, tag, fe, te)
        cd._text_spaced(d, (cx - we / 2, ey), tag, fe, cd.GOLD2, te)
        cd._ornament(im, ey + 64)
    # title
    toks = tokens(title)
    box_top, box_bot = ey + 110, SQ_BOT - 250
    maxw = W - 2 * 120
    size = 190
    while True:
        f = cd._serif(size, 700)
        lines = wrap(toks, f, maxw, d)
        lh = int(size * 1.0)
        if len(lines) <= 6 and lh * len(lines) <= box_bot - box_top and all(
                d.textlength(' '.join(w for w, _ in l), font=f) <= maxw for l in lines):
            break
        if size <= 64:
            break
        size -= 4
    y = box_top + ((box_bot - box_top) - lh * len(lines)) // 2
    sp = d.textlength(' ', font=f)
    for line in lines:
        lw = d.textlength(' '.join(w for w, _ in line), font=f)
        x = cx - lw / 2
        for (w, hl) in line:
            if hl:
                cd._gold_gradient_text(im, (x, y), w, f)
            else:
                d.text((x, y), w, font=f, fill=cd.CREAM)
            x += d.textlength(w, font=f) + sp
        y += lh
    # footer inside the square: thin rule, small mark, PETHALVOID.COM
    cd._hline(im, 96, W - 96, SQ_BOT - 200, .55)
    lg = 96
    cd._logo(im, lg, (cx - lg // 2, SQ_BOT - 190))
    fc = cd._cinzel(30, 600)
    tc = 30 * .3
    site = 'PETHALVOID.COM'
    ws = cd._spaced_w(d, site, fc, tc)
    cd._text_spaced(d, (cx - ws / 2, SQ_BOT - 84), site, fc, cd.GOLD2, tc)
    if number:
        fn = cd._cinzel(24, 500)
        n = '%02d' % int(number)
        cd._text_spaced(d, (W - 110 - cd._spaced_w(d, n, fn, 24 * .22), SQ_TOP + 160), n, fn, cd.GOLD2, 24 * .22)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    im.save(out, 'JPEG', quality=92, optimize=True, progressive=False)
    return out


def item_title(item_id):
    sys.path.insert(0, ROOT)
    import core
    row = core.db().execute('SELECT * FROM autopost_queue WHERE id=?', (item_id,)).fetchone()
    if not row:
        raise SystemExit('queue item %s not found' % item_id)
    keys = row.keys() if hasattr(row, 'keys') else []
    if 'cover_title' in keys and row['cover_title']:
        return row['cover_title']
    return (row['caption'] or '').split('\n')[0]


def cover_for_item(item_id, title=None, tag=None):
    """Used by publish.py: write item<ID>_cover.jpg next to item<ID>.mp4 and return (public_url, path)."""
    fn = 'item%s_cover.jpg' % item_id
    path = render(title or item_title(item_id), os.path.join(PUBLIC_DIR, fn), tag=tag)
    return PUBLIC_URL + fn, path


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--item', type=int); ap.add_argument('--title'); ap.add_argument('--tag')
    ap.add_argument('--number', type=int); ap.add_argument('--out')
    a = ap.parse_args()
    if a.item and not a.out:
        url, p = cover_for_item(a.item, a.title, a.tag); print(p); print(url)
    else:
        t = a.title or (item_title(a.item) if a.item else None)
        if not t or not a.out:
            ap.error('need --title/--item and --out (or --item alone)')
        print(render(t, a.out, tag=a.tag, number=a.number))
