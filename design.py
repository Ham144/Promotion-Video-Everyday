"""Pillow typography for feed posts, carousel slides, video scenes and the preview watermark."""
import os, re, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageEnhance

HERE = os.path.dirname(os.path.abspath(__file__))
F_HEAD = os.path.join(HERE, 'fonts', 'Bricolage.ttf')
F_BODY = os.path.join(HERE, 'fonts', 'Inter.ttf')
WATERMARK = 'PREVIEW · sahira.pethalvoid.com'

def font(path, size, weight='Bold'):
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f

def hex_rgb(h, default=(255, 46, 136)):
    m = re.match(r'^#?([0-9a-fA-F]{6})$', (h or '').strip())
    if not m:
        return default
    v = m.group(1)
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))

def palette(colors):
    out = []
    for c in colors or []:
        for h in re.findall(r'#[0-9a-fA-F]{6}', str(c)):
            out.append(hex_rgb(h))
    if not out:
        out = [(255, 46, 136), (38, 6, 15)]
    accent = max(out, key=lambda c: max(c) - min(c))
    return accent

def cover(im, w, h):
    return ImageOps.fit(im.convert('RGB'), (w, h), Image.LANCZOS, centering=(0.5, 0.45))

EMOJI_RE = re.compile('[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE0F\U0000200D\U00002B00-\U00002BFF]+')

def clean(t):
    return re.sub(r'\s{2,}', ' ', EMOJI_RE.sub('', str(t or ''))).strip()

def short_contact(c):
    c = str(c or '')
    m = re.search(r'(?:\+?62|0)8[\d\s.-]{7,14}\d', c)
    if m:
        num = re.sub(r'[\s.-]', '', m.group(0))
        return 'WA ' + num
    m = re.search(r'(wa\.me/\S+|@[\w.]{2,30}|https?://\S+)', c)
    return (m.group(1) if m else clean(c))[:40]

def wrap(draw, text, fnt, max_w):
    words, lines, cur = clean(text).split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if draw.textlength(t.replace('*', ''), font=fnt) <= max_w:
            cur = t
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    return lines

def fit_text(draw, text, path, max_w, max_h, start, minimum, weight='ExtraBold', spacing=1.08):
    size = start
    while size >= minimum:
        f = font(path, size, weight)
        lines = wrap(draw, text, f, max_w)
        h = len(lines) * size * spacing
        if h <= max_h:
            return f, lines, size
        size -= 4
    f = font(path, minimum, weight)
    return f, wrap(draw, text, f, max_w), minimum

def draw_marked(draw, xy, line, fnt, base, accent):
    """*kata* -> accent colour."""
    x, y = xy
    parts = re.split(r'(\*[^*]+\*)', line)
    for p in parts:
        if not p: continue
        col = accent if p.startswith('*') else base
        t = p.strip('*')
        draw.text((x, y), t, font=fnt, fill=col)
        x += draw.textlength(t, font=fnt)

def _balance_marks(lines):
    out, open_ = [], False
    for ln in lines:
        s = ('*' if open_ else '') + ln
        nxt = (int(open_) + ln.count('*')) % 2 == 1
        if nxt:
            s += '*'
        out.append(s)
        open_ = nxt
    return out

def feed_post(bg_path, headline, handle, accent, out, size=(1080, 1350), watermark=False, kicker=''):
    W, H = size
    im = cover(Image.open(bg_path), W, H)
    # top gradient for the headline
    grad = Image.new('L', (1, H))
    for y in range(H):
        a = int(max(0, 215 * (1 - y / (H * 0.55))) ) if y < H * 0.55 else 0
        grad.putpixel((0, y), a)
    shade = Image.new('RGB', (W, H), (20, 6, 12))
    im = Image.composite(shade, im, grad.resize((W, H)))
    d = ImageDraw.Draw(im)
    pad = 78
    y = 86
    if kicker:
        kf = font(F_BODY, 30, 'Bold')
        kw = d.textlength(kicker.upper(), font=kf)
        d.rounded_rectangle((pad, y, pad + kw + 40, y + 52), radius=26, fill=accent)
        d.text((pad + 20, y + 9), kicker.upper(), font=kf, fill=(255, 255, 255))
        y += 80
    f, lines, sz = fit_text(d, headline, F_HEAD, W - 2 * pad, 330, 96, 52)
    lines = _balance_marks(lines)
    for ln in lines:
        draw_marked(d, (pad, y), ln, f, (255, 255, 255), lighten(accent))
        y += int(sz * 1.08)
    # footer pill with handle
    if handle:
        hf = font(F_BODY, 30, 'SemiBold')
        tw = d.textlength(handle, font=hf)
        d.rounded_rectangle((pad, H - 110, pad + tw + 44, H - 56), radius=27, fill=(255, 255, 255))
        d.text((pad + 22, H - 102), handle, font=hf, fill=(38, 6, 15))
    if watermark:
        im = add_watermark(im)
    im.save(out, 'JPEG', quality=92)
    return out

def lighten(c, k=0.35):
    return tuple(int(v + (255 - v) * k) for v in c)

def add_watermark(im):
    im = im.convert('RGBA')
    W, H = im.size
    layer = Image.new('RGBA', (W * 2, H * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(F_HEAD, 58, 'ExtraBold')
    step_y = 230
    for i, y in enumerate(range(0, H * 2, step_y)):
        x0 = -400 + (i % 2) * 300
        x = x0
        while x < W * 2:
            d.text((x, y), WATERMARK, font=f, fill=(255, 255, 255, 78), stroke_width=2, stroke_fill=(0, 0, 0, 50))
            x += d.textlength(WATERMARK, font=f) + 120
    layer = layer.rotate(28, resample=Image.BICUBIC)
    layer = layer.crop((W // 2, H // 2, W // 2 + W, H // 2 + H))
    out = Image.alpha_composite(im, layer)
    d2 = ImageDraw.Draw(out)
    bf = font(F_BODY, 34, 'Bold')
    d2.rectangle((0, H - 64, W, H), fill=(255, 46, 136, 235))
    tw = d2.textlength(WATERMARK, font=bf)
    d2.text(((W - tw) / 2, H - 56), WATERMARK, font=bf, fill=(255, 255, 255, 255))
    return out.convert('RGB')

def carousel_slide(bg_path, role, idx, total, kicker, heading, body, handle, accent, out, size=(1080, 1350), cta_contact='', photo_slides=False):
    W, H = size
    if role == 'hook':
        return feed_post(bg_path, heading, handle, accent, out, size, kicker=kicker)
    if photo_slides:
        return _photo_slide(bg_path, role, idx, total, heading, body, handle, accent, out, size, cta_contact)
    base = cover(Image.open(bg_path), W, H).filter(ImageFilter.GaussianBlur(26))
    base = ImageEnhance.Brightness(base).enhance(0.45)
    im = base.copy()
    d = ImageDraw.Draw(im)
    pad = 90
    card = (pad - 20, 200, W - pad + 20, H - 200)
    d.rounded_rectangle(card, radius=44, fill=(255, 245, 249))
    nf = font(F_HEAD, 120, 'ExtraBold')
    label = '%02d' % idx if role == 'point' else '→'
    d.text((pad + 30, 240), label, font=nf, fill=accent)
    hf, hl, hs = fit_text(d, heading, F_HEAD, W - 2 * pad - 60, 260, 76, 44)
    y = 400
    for ln in _balance_marks(hl):
        draw_marked(d, (pad + 30, y), ln, hf, (38, 6, 15), accent)
        y += int(hs * 1.1)
    y += 24
    bf, bl, bs = fit_text(d, body, F_BODY, W - 2 * pad - 60, H - 260 - y - 60, 44, 28, 'Medium', 1.35)
    for ln in bl:
        d.text((pad + 30, y), ln.replace('*', ''), font=bf, fill=(92, 58, 74))
        y += int(bs * 1.35)
    if role == 'cta' and cta_contact:
        cf = font(F_BODY, 34, 'Bold')
        t = cta_contact[:48]
        tw = d.textlength(t, font=cf)
        d.rounded_rectangle((pad + 30, H - 330, pad + 30 + tw + 50, H - 266), radius=32, fill=accent)
        d.text((pad + 55, H - 320), t, font=cf, fill=(255, 255, 255))
    sf = font(F_BODY, 30, 'SemiBold')
    d.text((pad, H - 150), handle or '', font=sf, fill=(255, 255, 255))
    pg = '%d/%d' % (idx + 1 if role != 'point' else idx + 1, total)
    d.text((W - pad - d.textlength(pg, font=sf), H - 150), pg, font=sf, fill=(255, 255, 255))
    im.save(out, 'JPEG', quality=92)
    return out

def video_scene(bg_path, label, accent, out, size=(1080, 1920), handle='', big=False):
    W, H = size
    source = Image.open(bg_path).convert('RGB')
    # Most website photos are landscape. Cropping them to 9:16 can remove the
    # product or model entirely, so retain the full photo over a soft backdrop.
    if source.width / source.height > (W / H) * 1.25:
        im = ImageEnhance.Brightness(cover(source, W, H).filter(ImageFilter.GaussianBlur(55))).enhance(0.52)
        photo = ImageOps.contain(source, (W, int(H * 0.74)), Image.LANCZOS)
        im.paste(photo, ((W - photo.width) // 2, (H - photo.height) // 2 - 100))
    else:
        im = cover(source, W, H)
    grad = Image.new('L', (1, H))
    for y in range(H):
        t = y / H
        grad.putpixel((0, y), int(200 * max(0, (t - 0.55) / 0.45)) if t > 0.55 else int(120 * max(0, (0.18 - t) / 0.18)))
    im = Image.composite(Image.new('RGB', (W, H), (20, 6, 12)), im, grad.resize((W, H)))
    d = ImageDraw.Draw(im)
    pad = 80
    f, lines, sz = fit_text(d, label, F_HEAD, W - 2 * pad, 420, 112 if big else 92, 56)
    y = H - 360 - len(lines) * sz * 1.08 + (0 if big else 60)
    for ln in _balance_marks(lines):
        draw_marked(d, (pad, y), ln, f, (255, 255, 255), lighten(accent))
        y += int(sz * 1.08)
    if handle:
        hf = font(F_BODY, 34, 'SemiBold')
        tw = d.textlength(handle, font=hf)
        d.rounded_rectangle((pad, H - 230, pad + tw + 48, H - 170), radius=30, fill=accent)
        d.text((pad + 24, H - 222), handle, font=hf, fill=(255, 255, 255))
    im.save(out, 'JPEG', quality=92)
    return out

def soften_bg(src, out, size=(1080, 1350), radius=34, dim=0.42):
    """Background for a photo that carries its own text (site banners, flyers, screenshots): blur it until the text is
    unreadable and dim it, so only the colours/mood stay and nothing competes with the overlay headline (27 Nov 2026)."""
    W, H = size
    im = cover(Image.open(src), W, H)
    small = im.resize((max(1, W // 4), max(1, H // 4)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(2, radius // 4)))
    im = small.resize((W, H), Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius // 2))
    im = Image.blend(im, Image.new('RGB', (W, H), (20, 6, 12)), dim)
    im.save(out, 'JPEG', quality=90)
    return out

def placeholder_bg(accent, out, size=(1080, 1350), seed=0):
    W, H = size
    im = Image.new('RGB', (W, H), lighten(accent, 0.8))
    d = ImageDraw.Draw(im)
    for i in range(7):
        r = 180 + (seed * 37 + i * 91) % 260
        x = (seed * 131 + i * 173) % W
        y = (seed * 71 + i * 227) % H
        d.ellipse((x - r, y - r, x + r, y + r), fill=lighten(accent, 0.45 + 0.07 * (i % 4)))
    im = im.filter(ImageFilter.GaussianBlur(40))
    im.save(out, 'JPEG', quality=90)
    return out

def overlay_png(label, accent, out, size=(1080, 1920), handle=''):
    W, H = size
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    grad = Image.new('RGBA', (W, H), (20, 6, 12, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(int(H * 0.5), H):
        a = int(210 * (y - H * 0.5) / (H * 0.5))
        gd.line([(0, y), (W, y)], fill=(20, 6, 12, a))
    im = Image.alpha_composite(im, grad)
    d = ImageDraw.Draw(im)
    pad = 80
    f, lines, sz = fit_text(d, label, F_HEAD, W - 2 * pad, 420, 108, 56)
    y = H - 360 - len(lines) * sz * 1.08 + 60
    for ln in _balance_marks(lines):
        draw_marked(d, (pad, y), ln, f, (255, 255, 255, 255), lighten(accent) + (255,))
        y += int(sz * 1.08)
    if handle:
        hf = font(F_BODY, 34, 'SemiBold')
        tw = d.textlength(handle, font=hf)
        d.rounded_rectangle((pad, H - 230, pad + tw + 48, H - 170), radius=30, fill=accent + (255,))
        d.text((pad + 24, H - 222), handle, font=hf, fill=(255, 255, 255, 255))
    im.save(out, 'PNG')
    return out

def end_card(accent, cta, contact, handle, out, size=(1080, 1920)):
    W, H = size
    im = Image.new('RGB', (W, H), accent)
    d = ImageDraw.Draw(im)
    for i in range(5):
        r = 300 + i * 120
        d.ellipse((W - r // 2 - 200, -r // 2, W + r // 2 - 200, r // 2), outline=lighten(accent, 0.25 + i * 0.1), width=6)
    pad = 90
    f, lines, sz = fit_text(d, cta, F_HEAD, W - 2 * pad, 600, 120, 60)
    y = H * 0.36
    for ln in lines:
        d.text((pad, y), ln.replace('*', ''), font=f, fill=(255, 255, 255))
        y += int(sz * 1.08)
    y += 50
    if contact:
        cf = font(F_BODY, 44, 'Bold')
        t = contact[:40]
        tw = d.textlength(t, font=cf)
        d.rounded_rectangle((pad, y, pad + tw + 64, y + 90), radius=45, fill=(255, 255, 255))
        d.text((pad + 32, y + 18), t, font=cf, fill=(38, 6, 15))
        y += 130
    if handle:
        hf = font(F_BODY, 40, 'SemiBold')
        d.text((pad, y), handle, font=hf, fill=(255, 255, 255))
    im.save(out, 'JPEG', quality=92)
    return out

def dominant_accent(paths):
    """Most saturated frequent colour across brand photos/logo (used when the profile has no brand colours)."""
    import colorsys
    best, score = None, 0
    counts = {}
    for p in paths[:6]:
        try:
            im = Image.open(p).convert('RGB'); im.thumbnail((80, 80))
        except Exception:
            continue
        for (r, g, b) in im.getdata():
            h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            if s < 0.35 or l < 0.18 or l > 0.78:
                continue
            k = (r // 32, g // 32, b // 32)
            counts[k] = counts.get(k, 0) + s
    if not counts:
        return None
    k = max(counts, key=counts.get)
    return (k[0] * 32 + 16, k[1] * 32 + 16, k[2] * 32 + 16)

def _photo_slide(bg_path, role, idx, total, heading, body, handle, accent, out, size, cta_contact):
    W, H = size
    im = cover(Image.open(bg_path), W, H)
    grad = Image.new('L', (1, H))
    for y in range(H):
        t = y / H
        grad.putpixel((0, y), int(235 * min(1, (t - 0.38) / 0.4)) if t > 0.38 else 0)
    im = Image.composite(Image.new('RGB', (W, H), (20, 6, 12)), im, grad.resize((W, H)))
    d = ImageDraw.Draw(im)
    pad = 80
    bf, bl, bs = fit_text(d, body or '', F_BODY, W - 2 * pad, 250, 40, 28, 'Medium', 1.35) if body else (None, [], 0)
    hf, hl, hs = fit_text(d, heading or '', F_HEAD, W - 2 * pad, 250, 76, 46)
    block = len(hl) * hs * 1.1 + 24 + len(bl) * bs * 1.35 + (90 if role == 'cta' and cta_contact else 0)
    y = H - 150 - block
    nf = font(F_HEAD, 64, 'ExtraBold')
    lab = '%02d' % idx if role == 'point' else '→'
    d.rounded_rectangle((pad, y - 100, pad + d.textlength(lab, font=nf) + 40, y - 18), radius=22, fill=accent)
    d.text((pad + 20, y - 98), lab, font=nf, fill=(255, 255, 255))
    for ln in _balance_marks(hl):
        draw_marked(d, (pad, y), ln, hf, (255, 255, 255), lighten(accent))
        y += int(hs * 1.1)
    y += 24
    for ln in bl:
        d.text((pad, y), ln.replace('*', ''), font=bf, fill=(245, 230, 236))
        y += int(bs * 1.35)
    if role == 'cta' and cta_contact:
        cf = font(F_BODY, 34, 'Bold')
        tw = d.textlength(cta_contact, font=cf)
        d.rounded_rectangle((pad, y + 14, pad + tw + 50, y + 78), radius=32, fill=accent)
        d.text((pad + 25, y + 24), cta_contact, font=cf, fill=(255, 255, 255))
    sf = font(F_BODY, 28, 'SemiBold')
    d.text((pad, H - 90), handle or '', font=sf, fill=(255, 255, 255))
    pg = '%d/%d' % (idx + 1, total)
    d.text((W - pad - d.textlength(pg, font=sf), H - 90), pg, font=sf, fill=(255, 255, 255))
    im.save(out, 'JPEG', quality=95)
    return out


def storyboard_frame(bg_path, n, total, role, text, vo, accent, out, size=(720, 1280), handle='', domain='', name=''):
    """Free-preview storyboard still (27 Nov 2026): one 9:16 frame of the promo video in the motion-graphics look
    (brand-colour backdrop, photo card, big kinetic headline with one accent word), with the scene number, the
    on-screen text and the voice-over line, watermarked. No video render."""
    W, H = size
    k = W / 1080.0
    S = lambda v: int(round(v * k))
    bg = Image.new('RGB', (W, H), lighten(accent, 0.86))
    d0 = ImageDraw.Draw(bg)
    for i in range(6):  # soft brand blobs, like the renderer's 'blobs' background
        r = S(220 + (n * 53 + i * 97) % 260)
        x = (n * 151 + i * 233) % W
        y = (n * 89 + i * 311) % H
        d0.ellipse((x - r, y - r, x + r, y + r), fill=lighten(accent, 0.45 + 0.08 * (i % 4)))
    im = bg.filter(ImageFilter.GaussianBlur(S(60)))
    d = ImageDraw.Draw(im)
    dark = (24, 10, 20)
    pad = S(72)
    # scene chip
    chip = ('SCENE %d/%d · %s' % (n, total, role.upper())) if role else 'SCENE %d/%d' % (n, total)
    cf = font(F_BODY, S(30), 'Bold')
    cw = d.textlength(chip, font=cf)
    d.rounded_rectangle((pad, S(70), pad + cw + S(40), S(70) + S(54)), radius=S(27), fill=dark)
    d.text((pad + S(20), S(70) + S(10)), chip, font=cf, fill=(255, 255, 255))
    # visual card: a crisp brand photo inside a phone mockup, or a clean motion-graphic composition (never a blurred
    # placeholder, 27 Nov 2026 owner feedback)
    top = S(170)
    card_h = S(860)
    card = motion_visual(W - 2 * pad, card_h, role, text, accent, n, photo=bg_path, domain=domain, name=name)
    sh = Image.new('RGBA', (card.width + S(40), card.height + S(40)), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((S(20), S(28), card.width + S(20), card.height + S(20)), radius=S(44), fill=(0, 0, 0, 60))
    sh = sh.filter(ImageFilter.GaussianBlur(S(16)))
    im.paste(sh, (pad - S(20), top - S(20)), sh)
    im.paste(card, (pad, top), card)
    d = ImageDraw.Draw(im)
    # headline (on-screen text)
    ty = top + card_h + S(50)
    f, lines, sz = fit_text(d, text or '', F_HEAD, W - 2 * pad, S(330) if card_h else S(700), S(96) if card_h else S(120), S(52))
    for ln in _balance_marks(lines):
        draw_marked(d, (pad, ty), ln, f, dark, accent)
        ty += int(sz * 1.08)
    # VO line panel
    if vo:
        vf = font(F_BODY, S(30), 'Medium')
        vl = wrap(d, '"' + clean(vo).replace('*', '') + '"', vf, W - 2 * pad - S(150))[:4]
        ph_ = S(40) + len(vl) * S(42)
        y0 = min(H - S(110) - ph_, ty + S(36))
        d.rounded_rectangle((pad, y0, W - pad, y0 + ph_), radius=S(24), fill=(255, 255, 255))
        d.text((pad + S(24), y0 + S(20)), 'VO', font=font(F_BODY, S(28), 'Bold'), fill=accent)
        yy = y0 + S(20)
        for ln in vl:
            d.text((pad + S(100), yy), ln, font=vf, fill=dark)
            yy += S(42)
    im = add_watermark(im)
    im.save(out, 'JPEG', quality=90)
    return out


def darken(c, k=0.35):
    return tuple(int(v * (1 - k)) for v in c)


def keyword_of(text):
    m = re.search(r'\*([^*]+)\*', text or '')
    if m:
        return m.group(1).strip()
    ws = sorted(re.findall(r"[\w$.%'-]+", text or ''), key=len, reverse=True)
    return ws[0] if ws else ''


def _star(d, cx, cy, r, fill):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def _check(d, cx, cy, r, bg, fg, w):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    d.line([(cx - r * 0.45, cy), (cx - r * 0.1, cy + r * 0.38), (cx + r * 0.5, cy - r * 0.35)], fill=fg, width=w, joint='curve')


def _cross(d, cx, cy, r, bg, fg, w):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=bg)
    k = r * 0.38
    d.line([(cx - k, cy - k), (cx + k, cy + k)], fill=fg, width=w)
    d.line([(cx - k, cy + k), (cx + k, cy - k)], fill=fg, width=w)


def motion_visual(w, h, role, text, accent, n, photo=None, domain='', name=''):
    """Clean motion-graphic still for a storyboard scene: brand-colour gradient, geometric shapes, big kinetic keyword and a
    role icon (hook: phone mockup, problem: crossed-out pains, solution: checklist phone, proof: stars, cta: browser + button).
    A crisp brand photo (no heavy text) goes inside the phone screen. Returns an RGBA card with rounded corners."""
    k = w / 936.0
    S = lambda v: int(round(v * k))
    a1, a2 = lighten(accent, 0.12), darken(accent, 0.38)
    card = Image.new('RGB', (w, h), a2)
    g = Image.linear_gradient('L').resize((w, h)).rotate(35, expand=False)
    card = Image.composite(Image.new('RGB', (w, h), a2), Image.new('RGB', (w, h), a1), g)
    d = ImageDraw.Draw(card, 'RGBA')
    white, ink = (255, 255, 255), (24, 10, 20)
    # geometric motion shapes (rings, dots, a diagonal band) placed per scene
    rnd = lambda i, m: (n * 131 + i * 977) % m
    d.ellipse((w - S(330), -S(170), w + S(170), S(330)), outline=(255, 255, 255, 70), width=S(26))
    d.ellipse((-S(140), h - S(260), S(220), h + S(100)), fill=(255, 255, 255, 38))
    d.polygon([(0, h * 0.62), (w, h * 0.38), (w, h * 0.38 + S(70)), (0, h * 0.62 + S(70))], fill=(255, 255, 255, 30))
    for i in range(7):
        x, y = S(60) + rnd(i, w - S(120)), S(60) + rnd(i + 3, h - S(120))
        r = S(6 + i % 3 * 4)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 120))
    kw = clean(keyword_of(text)).replace('*', '')[:22] or ' '

    def phone(cx, cy, ph_w, content):
        ph_h = int(ph_w * 2.0)
        x0, y0 = cx - ph_w // 2, cy - ph_h // 2
        d.rounded_rectangle((x0 + S(14), y0 + S(22), x0 + ph_w + S(14), y0 + ph_h + S(22)), radius=S(54), fill=(0, 0, 0, 60))
        d.rounded_rectangle((x0, y0, x0 + ph_w, y0 + ph_h), radius=S(54), fill=ink)
        sx0, sy0, sw, shh = x0 + S(16), y0 + S(16), ph_w - S(32), ph_h - S(32)
        scr = content(sw, shh)
        m = Image.new('L', scr.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, sw, shh), radius=S(40), fill=255)
        card.paste(scr, (sx0, sy0), m)
        d.rounded_rectangle((cx - S(50), y0 + S(26), cx + S(50), y0 + S(46)), radius=S(10), fill=ink)
        return x0, y0, ph_w, ph_h

    def fit1(dr, t, path, max_w, start, weight='ExtraBold'):
        sz = start
        while sz > S(28) and dr.textlength(t, font=font(path, sz, weight)) > max_w:
            sz -= 4
        return font(path, sz, weight), sz

    def screen_photo_or_type(sw, shh, items=None, head=None):
        if photo:
            return cover(Image.open(photo).convert('RGB'), sw, shh)
        sc = Image.new('RGB', (sw, shh), white)
        sd = ImageDraw.Draw(sc)
        sd.rectangle((0, 0, sw, int(shh * 0.42)), fill=lighten(accent, 0.75))
        hd = (head or kw)[:18]
        f, sz = fit1(sd, hd, F_HEAD, sw - S(36), S(90))
        tw = sd.textlength(hd, font=f)
        sd.text(((sw - tw) / 2, int(shh * 0.21) - sz * 0.6), hd, font=f, fill=accent)
        y = int(shh * 0.5)
        for i in range(items or 3):
            _check(sd, S(44), y + S(22), S(22), accent, white, S(6))
            sd.rounded_rectangle((S(84), y + S(10), sw - S(30) - (i * S(40)) % S(90), y + S(34)), radius=S(12), fill=(232, 226, 232))
            y += S(70)
        return sc

    def big_kw(y, max_h, size, color=white, shadow=True):
        f, lines, sz = fit_text(d, kw, F_HEAD, w - S(120), max_h, size, S(48))
        for ln in lines:
            tw = d.textlength(ln, font=f)
            if shadow:
                d.text(((w - tw) / 2 + S(6), y + S(8)), ln, font=f, fill=(0, 0, 0, 70))
            d.text(((w - tw) / 2, y), ln, font=f, fill=color)
            y += int(sz * 1.02)
        return y

    if role == 'hook':
        phone(int(w * 0.75), int(h * 0.5), S(250), lambda sw, shh: screen_photo_or_type(sw, shh, head=name or kw))
        f = font(F_HEAD, S(120), 'ExtraBold')
        words = kw.split()[:3] or [kw]
        y = S(110)
        for i, wd in enumerate(words):
            f, sz = fit1(d, wd, F_HEAD, int(w * 0.5), S(130))
            d.text((S(56) + S(6), y + S(8)), wd, font=f, fill=(0, 0, 0, 70))
            d.text((S(56), y), wd, font=f, fill=white if i % 2 == 0 else lighten(accent, 0.7))
            y += int(sz * 1.05)
        # play badge
        cx, cy, r = S(150), h - S(170), S(70)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=white)
        d.polygon([(cx - r * 0.3, cy - r * 0.42), (cx - r * 0.3, cy + r * 0.42), (cx + r * 0.45, cy)], fill=accent)
    elif role == 'problem':
        y = big_kw(S(90), S(300), S(150))
        for i in range(3):
            yy = y + S(40) + i * S(120)
            x0 = S(90) + (i % 2) * S(60)
            d.rounded_rectangle((x0, yy, w - S(90) - ((i + 1) % 2) * S(60), yy + S(92)), radius=S(30), fill=(255, 255, 255, 235))
            _cross(d, x0 + S(52), yy + S(46), S(30), (230, 70, 80), white, S(7))
            d.rounded_rectangle((x0 + S(104), yy + S(34), x0 + S(104) + S(260 + 70 * ((n + i) % 3)), yy + S(58)), radius=S(12), fill=(225, 218, 225))
    elif role == 'solution':
        phone(w // 2, int(h * 0.58), S(260), lambda sw, shh: screen_photo_or_type(sw, shh, head=name or 'Done'))
        f, lines, sz = fit_text(d, kw, F_HEAD, w - S(120), S(130), S(110), S(44))
        tw = d.textlength(lines[0], font=f) if lines else 0
        d.rounded_rectangle(((w - tw) / 2 - S(26), S(40), (w + tw) / 2 + S(26), S(40) + sz + S(34)), radius=S(30), fill=white)
        d.text(((w - tw) / 2, S(52)), lines[0] if lines else '', font=f, fill=accent)
        _check(d, w - S(150), h - S(190), S(62), white, accent, S(14))
    elif role in ('proof', 'offer'):
        y = S(120)
        for i in range(5):
            _star(d, w / 2 + (i - 2) * S(130), y + S(60), S(56), (255, 205, 60))
        y = big_kw(y + S(180), S(300), S(170))
        d.rounded_rectangle((S(140), y + S(40), w - S(140), y + S(150)), radius=S(55), fill=white)
        f = font(F_BODY, S(44), 'Bold')
        lab = 'REAL RESULTS' if role == 'proof' and not re.search(r'[\d$%]', kw) else 'THE OFFER'
        tw = d.textlength(lab, font=f)
        d.text(((w - tw) / 2, y + S(68)), lab, font=f, fill=accent)
    elif role == 'cta':
        y = big_kw(S(100), S(260), S(150))
        bx0, by0, bx1, by1 = S(80), y + S(50), w - S(80), y + S(150)
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=S(50), fill=white)
        d.ellipse((bx0 + S(32), by0 + S(36), bx0 + S(60), by0 + S(64)), outline=accent, width=S(5))
        f = font(F_BODY, S(40), 'SemiBold')
        dom = (domain or '').strip()[:34]
        if dom:
            d.text((bx0 + S(84), by0 + S(26)), dom, font=f, fill=ink)
        b2y = by1 + S(60)
        d.rounded_rectangle((S(190), b2y, w - S(190), b2y + S(110)), radius=S(55), fill=ink)
        f2 = font(F_BODY, S(44), 'Bold')
        lab = 'Tap to start'
        tw = d.textlength(lab, font=f2)
        d.text(((w - tw) / 2, b2y + S(28)), lab, font=f2, fill=white)
        cx, cy = w - S(250), b2y + S(80)
        d.polygon([(cx, cy), (cx, cy + S(110)), (cx + S(28), cy + S(84)), (cx + S(50), cy + S(128)), (cx + S(70), cy + S(118)), (cx + S(48), cy + S(76)), (cx + S(84), cy + S(74))], fill=white, outline=ink)
    else:
        big_kw(int(h * 0.36), S(300), S(160))
    out = card.convert('RGBA')
    m = Image.new('L', (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w, h), radius=S(44), fill=255)
    out.putalpha(m)
    return out
