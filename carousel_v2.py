"""Rachel v2 carousel renderer (11 Dec 2026): 4 typographic slides, 1080x1350 (4:5), in the customer's brand accent.

Same proven pattern as the Pethalvoid decks (tools/carousel_deck.py): hook -> the usual way fails -> how it works -> lesson + soft CTA.
Text is rendered with PIL so it is exact (no AI text artefacts) and no image-generation calls are needed (cost ~ one LLM call).
The brand's own clean photo (if any) heads the hook slide. Outputs: slide1..4.png (X 4 images / IG carousel) + one PDF (LinkedIn document post).
"""
import os, re
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1350
M = 92
F_HEAD = os.path.join(HERE, 'fonts', 'Bricolage.ttf')
F_BODY = os.path.join(HERE, 'fonts', 'Inter.ttf')
_FC = {}


def _font(path, size, weight=700):
    key = (path, size, weight)
    if key in _FC:
        return _FC[key]
    f = ImageFont.truetype(path, size)
    try:
        axes = f.get_variation_axes()
        vals = []
        for a in axes:
            name = (a.get('name') or b'').decode() if isinstance(a.get('name'), bytes) else str(a.get('name') or '')
            if 'eight' in name or name.lower().startswith('wght'):
                vals.append(max(a['minimum'], min(a['maximum'], weight)))
            elif 'idth' in name or name.lower().startswith('wdth'):
                vals.append(a.get('default', a['maximum']))
            else:
                vals.append(a.get('default', a['minimum']))
        f.set_variation_by_axes(vals)
    except Exception:
        pass
    _FC[key] = f
    return f


def _rgb(hx):
    if isinstance(hx, (tuple, list)) and len(hx) >= 3:
        return tuple(int(v) for v in hx[:3])
    hx = (hx or '#3B82F6').lstrip('#')
    if len(hx) == 3:
        hx = ''.join(c * 2 for c in hx)
    try:
        return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (59, 130, 246)


def _lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def palette(accent_hex):
    acc = _rgb(accent_hex)
    bg = _mix((10, 16, 30), acc, 0.10)
    k = 0
    while _contrast(acc, bg) < 4.0 and k < 12:
        acc = _mix(acc, (255, 255, 255), 0.18)
        k += 1
    on_acc = (12, 16, 28) if _lum(acc) > 0.35 else (255, 255, 255)
    return {'bg': bg, 'bg2': _mix(bg, (255, 255, 255), 0.05), 'acc': acc, 'on_acc': on_acc, 'text': (244, 246, 251),
            'muted': (170, 180, 199), 'line': _mix(bg, (255, 255, 255), 0.14)}


def _bg(P):
    im = Image.new('RGB', (W, H), P['bg'])
    glow = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(glow)
    d.ellipse((W - 520, -380, W + 380, 520), fill=90)
    d.ellipse((-420, H - 420, 420, H + 380), fill=50)
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    im.paste(Image.new('RGB', (W, H), _mix(P['bg'], P['acc'], 0.55)), (0, 0), glow)
    return im


def _wrap_words(d, words, font, maxw):
    lines, cur = [], []
    for w in words:
        t = ' '.join(cur + [w])
        if cur and d.textlength(t, font=font) > maxw:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def _rich(d, text, font, x, y, maxw, color, hl='', hl_color=None, gap=1.12, draw=True):
    """Word-wrapped text; the highlight word is drawn in the accent colour. -> bottom y."""
    words = text.split()
    lines = _wrap_words(d, words, font, maxw)
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * gap)
    hlw = re.sub(r'\W', '', hl or '').lower()
    for ln in lines:
        cx = x
        for w in ln:
            if draw:
                d.text((cx, y), w, font=font, fill=hl_color if (hlw and re.sub(r'\W', '', w).lower() == hlw) else color)
            cx += d.textlength(w + ' ', font=font)
        y += lh
    return y


def _fit(d, text, path, maxw, maxh, start, minimum, weight=700, gap=1.08):
    s = start
    while s > minimum:
        f = _font(path, s, weight)
        if _rich(d, text, f, 0, 0, maxw, None, gap=gap, draw=False) <= maxh:
            return f
        s -= 4
    return _font(path, minimum, weight)


def _chrome(im, P, k, n, brand, label=None):
    d = ImageDraw.Draw(im)
    f = _font(F_BODY, 28, 600)
    d.text((M, 64), (brand or '').upper()[:34], font=f, fill=P['muted'])
    pg = '%d / %d' % (k, n)
    d.text((W - M - d.textlength(pg, font=f), 64), pg, font=f, fill=P['muted'])
    d.line((M, 116, W - M, 116), fill=P['line'], width=2)
    for i in range(n):
        x0 = M + i * 34
        d.rounded_rectangle((x0, H - 78, x0 + 24, H - 70), 4, fill=P['acc'] if i + 1 == k else P['line'])
    if label:
        lf = _font(F_BODY, 26, 700)
        tw = d.textlength(label, font=lf)
        d.rounded_rectangle((M, 160, M + tw + 40, 208), 24, fill=P['acc'])
        d.text((M + 20, 168), label, font=lf, fill=P['on_acc'])
    return d


def _photo_band(im, P, photo, h=560):
    try:
        ph = ImageOps.fit(Image.open(photo).convert('RGB'), (W, h), Image.LANCZOS)
    except Exception:
        return 0
    im.paste(ph, (0, 0))
    grad = Image.new('L', (1, h))
    for y in range(h):
        grad.putpixel((0, y), int(255 * min(1, max(0, (y - h * 0.35) / (h * 0.65))) ** 1.3))
    im.paste(Image.new('RGB', (W, h), P['bg']), (0, 0), grad.resize((W, h)))
    top = Image.new('L', (1, 180))
    for y in range(180):
        top.putpixel((0, y), int(170 * (1 - y / 180)))
    im.paste(Image.new('RGB', (W, 180), P['bg']), (0, 0), top.resize((W, 180)))
    return h


def slide_hook(s, P, brand, k, n, photo=None):
    im = _bg(P)
    top = _photo_band(im, P, photo) if photo else 0
    d = _chrome(im, P, k, n, brand)
    y = max(250, top - 60) if top else 300
    kick = (s.get('kicker') or '').upper()[:28]
    if kick:
        lf = _font(F_BODY, 28, 700)
        tw = d.textlength(kick, font=lf)
        d.rounded_rectangle((M, y, M + tw + 44, y + 52), 26, fill=P['acc'])
        d.text((M + 22, y + 10), kick, font=lf, fill=P['on_acc'])
        y += 90
    maxh = (H - 330) - y
    f = _fit(d, s.get('text', ''), F_HEAD, W - 2 * M, maxh - 120, 104 if not top else 88, 52, 800)
    y = _rich(d, s.get('text', ''), f, M, y, W - 2 * M, P['text'], s.get('highlight'), P['acc'], gap=1.06) + 26
    if s.get('sub'):
        _rich(d, s['sub'], _font(F_BODY, 38, 500), M, y, W - 2 * M, P['muted'], gap=1.3)
    sf = _font(F_BODY, 30, 700)
    d.text((W - M - d.textlength('Swipe  →', font=sf), H - 92), 'Swipe  →', font=sf, fill=P['acc'])
    return im


def _marker(d, P, x, y, kind, i):
    r = 26
    if kind == 'x':
        d.ellipse((x, y, x + 2 * r, y + 2 * r), outline=P['muted'], width=3)
        o = 17
        d.line((x + o, y + o, x + 2 * r - o, y + 2 * r - o), fill=P['muted'], width=4)
        d.line((x + 2 * r - o, y + o, x + o, y + 2 * r - o), fill=P['muted'], width=4)
    else:
        d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=P['acc'])
        f = _font(F_BODY, 28, 800)
        t = str(i)
        d.text((x + r - d.textlength(t, font=f) / 2, y + 9), t, font=f, fill=P['on_acc'])


def slide_list(s, P, brand, k, n, kind):
    im = _bg(P)
    label = 'THE USUAL WAY' if kind == 'fail' else 'HOW IT WORKS'
    d = _chrome(im, P, k, n, brand, label)
    y = 250
    hf = _fit(d, s.get('heading', ''), F_HEAD, W - 2 * M, 230, 76, 48, 800)
    y = _rich(d, s.get('heading', ''), hf, M, y, W - 2 * M, P['text'], gap=1.05) + 34
    lines = [x for x in (s.get('lines') or []) if str(x).strip()][:4]
    avail = H - 150 - y
    size = 52 if kind == 'fail' else 48
    while size > 28:
        bf = _font(F_BODY, size, 500)
        need = sum(_rich(d, str(t), bf, 0, 0, W - 2 * M - 90, None, gap=1.28, draw=False) + 34 for t in lines)
        if need <= avail:
            break
        size -= 2
    bf = _font(F_BODY, size, 500)
    for i, t in enumerate(lines, 1):
        d.line((M, y - 16, W - M, y - 16), fill=P['line'], width=1) if i > 1 else None
        _marker(d, P, M, y - 4, 'x' if kind == 'fail' else 'n', i)
        y = _rich(d, str(t), bf, M + 90, y, W - 2 * M - 90, P['text'] if kind != 'fail' else (214, 220, 232), gap=1.28) + 34
    return im


def slide_lesson(s, P, brand, k, n, site=''):
    im = _bg(P)
    d = _chrome(im, P, k, n, brand, 'THE LESSON')
    qf = _font(F_HEAD, 200, 800)
    d.text((M - 8, 190), '“', font=qf, fill=P['acc'])
    y = 400
    f = _fit(d, s.get('text', ''), F_HEAD, W - 2 * M, 440, 84, 48, 800)
    y = _rich(d, s.get('text', ''), f, M, y, W - 2 * M, P['text'], gap=1.08) + 50
    d.line((M, y, M + 160, y), fill=P['acc'], width=6)
    y += 50
    cta = (s.get('cta') or '').strip()
    if cta:
        cf = _font(F_BODY, 38, 700)
        tw = min(W - 2 * M, d.textlength(cta, font=cf))
        d.rounded_rectangle((M, y, M + tw + 70, y + 84), 42, fill=P['acc'])
        d.text((M + 35, y + 20), cta, font=cf, fill=P['on_acc'])
        y += 120
    if site:
        sf = _font(F_BODY, 32, 600)
        d.text((M, H - 140), site[:44], font=sf, fill=P['muted'])
    return im


def _screenshot_frame(photo, max_w, max_h):
    """Fit a product screenshot inside a clean frame without stretching or covering UI text."""
    try:
        src = Image.open(photo).convert('RGB')
    except Exception:
        return None
    src.thumbnail((max_w, max_h), Image.LANCZOS)
    frame = Image.new('RGB', (src.width + 24, src.height + 48), (18, 24, 40))
    d = ImageDraw.Draw(frame)
    d.rounded_rectangle((0, 0, frame.width - 1, frame.height - 1), 16, outline=(90, 104, 132), width=2)
    for i, col in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse((16 + i * 18, 14, 28 + i * 18, 26), fill=col)
    frame.paste(src, (12, 36))
    return frame


def render(copy, accent_hex, brand, out_dir, photo=None, site='', screenshot=False, review=''):
    """copy = {"hook":{kicker,text,highlight,sub}, "fail":{heading,lines}, "system":{heading,lines}, "lesson":{text,cta}}.
    screenshot=True frames a product UI shot on the solution slide without distorting the interface.
    review, when supplied by the customer, is drawn as a quote on the lesson slide. Never invent review text.
    -> (png_paths, pdf_path)."""
    os.makedirs(out_dir, exist_ok=True)
    P = palette(accent_hex)
    n = 4
    hook_photo = None if screenshot else photo
    ims = [slide_hook(copy.get('hook') or {}, P, brand, 1, n, hook_photo),
           slide_list(copy.get('fail') or {}, P, brand, 2, n, 'fail'),
           slide_list(copy.get('system') or {}, P, brand, 3, n, 'system'),
           slide_lesson(copy.get('lesson') or {}, P, brand, 4, n, site)]
    quote = re.sub(r'\s+', ' ', str(review or '')).strip()[:180]
    if quote:
        im = ims[1]
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((M, 1048, W - M, 1248), 18, outline=P['acc'], width=2)
        d.text((M + 28, 1064), 'Customer review', font=_font(F_BODY, 22, 600), fill=P['acc'])
        words, line, y = quote.split(), '', 1100
        font = _font(F_BODY, 26, 500)
        for w in words:
            trial = (line + ' ' + w).strip()
            if d.textlength(trial, font=font) > W - 2 * M - 56:
                d.text((M + 28, y), line, font=font, fill=P['text'])
                y += 34
                line = w
                if y > 1210:
                    break
            else:
                line = trial
        if line and y <= 1210:
            d.text((M + 28, y), line, font=font, fill=P['text'])
    if screenshot and photo:
        framed = _screenshot_frame(photo, W - 2 * M, 420)
        if framed:
            im = ims[2]
            x = (W - framed.width) // 2
            y = min(H - framed.height - 100, 760)
            im.paste(framed, (max(M, x), max(220, y)))
    paths = []
    for i, im in enumerate(ims, 1):
        p = os.path.join(out_dir, 'slide%d.png' % i)
        im.save(p, 'PNG', optimize=True)
        paths.append(p)
    pdf = out_dir.rstrip('/') + '.pdf'
    ims[0].save(pdf, 'PDF', resolution=150.0, save_all=True, append_images=ims[1:])
    return paths, pdf


def _contain(photo, max_w, max_h):
    try:
        src = Image.open(photo).convert('RGB')
    except Exception:
        return None
    src.thumbnail((max_w, max_h), Image.LANCZOS)
    return src


def render_static(headline, sub, brand, out_path, photo=None, accent_hex='#3B82F6', site=''):
    """One static ad, 1080x1350. Not a copy of a carousel slide."""
    P = palette(accent_hex)
    im = _bg(P)
    d = ImageDraw.Draw(im)
    d.text((M, 72), (brand or 'Sahira')[:32], font=_font(F_BODY, 28, 600), fill=P['muted'])
    y = 140
    shot = _contain(photo, W - 2 * M, 620) if photo else None
    if shot:
        im.paste(shot, ((W - shot.width) // 2, y))
        y += shot.height + 36
    else:
        y = 280
    hf = _fit(d, headline or brand, F_HEAD, W - 2 * M, 280, 72, 40, 800)
    y = _rich(d, headline or brand, hf, M, y, W - 2 * M, P['text'], gap=1.05) + 24
    if sub:
        sf = _font(F_BODY, 32, 500)
        y = _rich(d, sub, sf, M, y, W - 2 * M, P['muted'], gap=1.2)
    if site:
        d.text((M, H - 120), site[:44], font=_font(F_BODY, 28, 600), fill=P['muted'])
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    im.save(out_path, 'PNG', optimize=True)
    return out_path


def render_review(quotes, brand, out_dir, accent_hex='#3B82F6'):
    """Review showcase slides. quotes must be customer-supplied text. Never invents a review."""
    P = palette(accent_hex)
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    clean = [re.sub(r'\s+', ' ', str(q)).strip()[:280] for q in (quotes or []) if str(q).strip()][:3]
    for i, quote in enumerate(clean, 1):
        im = _bg(P)
        d = ImageDraw.Draw(im)
        d.text((M, 80), (brand or '')[:32], font=_font(F_BODY, 28, 600), fill=P['muted'])
        d.text((M, 220), 'Customer review', font=_font(F_BODY, 28, 700), fill=P['acc'])
        qf = _font(F_HEAD, 140, 800)
        d.text((M - 6, 270), '“', font=qf, fill=P['acc'])
        body = _fit(d, quote, F_HEAD, W - 2 * M, 620, 64, 36, 600)
        _rich(d, quote, body, M, 430, W - 2 * M, P['text'], gap=1.12)
        d.text((M, H - 140), 'Quoted from a review this business supplied.', font=_font(F_BODY, 26, 500), fill=P['muted'])
        path = os.path.join(out_dir, 'review%d.png' % i)
        im.save(path, 'PNG', optimize=True)
        paths.append(path)
    return paths


def render_screenshots(photos, brand, out_dir, accent_hex='#3B82F6', captions=None):
    """Screenshot showcase. Wide images are framed as product UI. Tall photos are shown as photos, not fake dashboards."""
    P = palette(accent_hex)
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    captions = captions or []
    for i, photo in enumerate(photos or [], 1):
        try:
            src = Image.open(photo)
            wide = src.width >= src.height
        except Exception:
            continue
        im = _bg(P)
        d = ImageDraw.Draw(im)
        d.text((M, 72), (brand or '')[:32], font=_font(F_BODY, 28, 600), fill=P['muted'])
        d.text((M, 130), 'Product screenshot' if wide or (captions and 'screenshot' in str(captions[0]).lower()) else 'Product photo', font=_font(F_BODY, 26, 700), fill=P['acc'])
        framed = _screenshot_frame(photo, W - 2 * M, 780) if wide else None
        shot = framed or _contain(photo, W - 2 * M, 820)
        if not shot:
            continue
        im.paste(shot, ((W - shot.width) // 2, 200))
        cap = str(captions[i - 1] if i - 1 < len(captions) else '').strip()[:80]
        if cap:
            d.text((M, H - 150), cap, font=_font(F_BODY, 28, 500), fill=P['text'])
        path = os.path.join(out_dir, 'screenshot%d.png' % i)
        im.save(path, 'PNG', optimize=True)
        paths.append(path)
    return paths
