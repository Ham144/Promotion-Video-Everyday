"""Motion v2 (16 Dec 2026): real-asset parts, beat-synced cuts, cue-driven choreography and an SFX layer for RachelMotion look "v2".

motion.render_short() calls into this module; the renderer (src/rachel/v2/*) reads the same cue frames, so every pop / click /
impact in the audio mix lands on the frame where its element moves. Style guide: see src/rachel/v2/STYLE.md in the renderer.
"""
import json, os, re, subprocess, wave, struct

import core

FPS = 30
TOOLS_PY = os.path.expanduser(os.environ.get('RACHEL_TOOLS_PY', '~/rachel-tools-venv/bin/python'))
SFX_V2 = ('whoosh_a', 'whoosh_b', 'swoosh', 'swipe', 'pop_a', 'pop_b', 'click', 'tick', 'riser', 'impact', 'typing', 'ding', 'shimmer')

# ------------------------------------------------------------------------------------------------ brand style / fonts
FONTS = {  # site font family (lowercase, no spaces) -> renderer font key (src/rachel/v2/fonts.js)
    'intertight': 'InterTight', 'inter': 'Inter', 'manrope': 'Manrope', 'dmsans': 'DMSans', 'plusjakartasans': 'PlusJakartaSans',
    'poppins': 'Poppins', 'montserrat': 'Montserrat', 'spacegrotesk': 'SpaceGrotesk', 'sora': 'Sora', 'outfit': 'Outfit',
    'worksans': 'WorkSans', 'figtree': 'Figtree', 'instrumentsans': 'InstrumentSans', 'bricolagegrotesque': 'BricolageGrotesque',
    'playfairdisplay': 'PlayfairDisplay', 'playfair': 'PlayfairDisplay', 'fraunces': 'Fraunces', 'dmserifdisplay': 'DMSerifDisplay',
    'lora': 'Lora', 'cormorantgaramond': 'CormorantGaramond', 'cormorant': 'CormorantGaramond', 'archivo': 'Archivo', 'syne': 'Syne',
    'ibmplexsans': 'IBMPlexSans', 'rubik': 'Rubik', 'nunito': 'Nunito', 'nunitosans': 'Nunito', 'lato': 'Lato', 'raleway': 'Raleway',
    'oswald': 'Oswald', 'bebasneue': 'BebasNeue', 'instrumentserif': 'InstrumentSerif', 'geist': 'Geist', 'onest': 'Onest',
    'unbounded': 'Unbounded', 'lexend': 'Lexend', 'urbanist': 'Urbanist', 'opensans': 'Inter', 'helveticaneue': 'InterTight',
    'helvetica': 'InterTight', 'arial': 'InterTight', 'sfprodisplay': 'InterTight', 'system-ui': 'InterTight', '-apple-system': 'InterTight',
    # close look-alikes for common paid/custom faces
    'recoleta': 'Fraunces', 'cooper': 'Fraunces', 'gtsuper': 'Fraunces', 'canela': 'InstrumentSerif', 'tiempos': 'Lora',
    'gtamerica': 'InterTight', 'graphik': 'InterTight', 'circular': 'Manrope', 'sohne': 'InterTight', 'aeonik': 'Manrope',
    'neuemontreal': 'InterTight', 'gtwalsheim': 'Figtree', 'avenir': 'Figtree', 'proximanova': 'Montserrat', 'futura': 'Outfit',
    'gilroy': 'Urbanist', 'brandongrotesque': 'Raleway', 'autopro': 'BricolageGrotesque',
}
SERIF_FALLBACK, SANS_FALLBACK = 'Fraunces', 'InterTight'


def font_key(family):
    """CSS font-family list -> renderer font key (first face we can match, else a serif/sans fallback by generic family)."""
    fams = [re.sub(r'["\']', '', x).strip() for x in (family or '').split(',') if x.strip()]
    for f in fams:
        k = re.sub(r'[\s_]+', '', f.lower())
        k = re.sub(r'(variable|vf|display|text|pro|web)$', '', k) if k not in FONTS else k
        if k in FONTS:
            return FONTS[k]
    generic = ' '.join(fams).lower()
    return SERIF_FALLBACK if re.search(r'(^|\s)serif', generic) and 'sans' not in generic else SANS_FALLBACK


def _rgb(css):
    m = re.findall(r'[\d.]+', css or '')
    return tuple(int(float(x)) for x in m[:3]) if len(m) >= 3 else None


def _hex(rgb):
    return '#%02x%02x%02x' % rgb


def _lum(rgb):
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _sat(rgb):
    return (max(rgb) - min(rgb)) / 255.0


def _image_accent(paths):
    """Most common saturated colour across a few site images -> (r, g, b) or None."""
    try:
        from PIL import Image
    except ImportError:
        return None
    from collections import Counter
    cnt = Counter()
    for pth in [p for p in paths if p][:5]:
        try:
            with Image.open(pth) as im:
                im = im.convert('RGB')
                im.thumbnail((140, 140))
                for px in im.getdata():
                    if _sat(px) > 0.38 and 0.06 < _lum(px) < 0.8:
                        cnt[(px[0] // 20 * 20 + 10, px[1] // 20 * 20 + 10, px[2] // 20 * 20 + 10)] += 1
        except Exception:
            continue
    if not cnt:
        return None
    c, n = cnt.most_common(1)[0]
    return tuple(min(255, v) for v in c) if n >= 60 else None


def _label(s, n=22):
    """Site CTA text as a button label: whole and short, else '' (the scene uses its own label). Never a mid-word cut."""
    s = ' '.join(str(s or '').split())
    return s if 0 < len(s) <= n else ''


def brand_style(parts_cap, palette, path):
    """-> props.brandStyle: theme (night/studio), accent from the site's real CTA colour, fonts mapped from the site's CSS."""
    b = (parts_cap or {}).get('brand') or {}
    bg = _rgb(b.get('bg')) or (255, 255, 255)
    cta = b.get('cta') or {}
    cta_bg = _rgb(cta.get('bg'))
    accent = palette.get('accent') or '#7c5cff'
    if cta_bg and _sat(cta_bg) > 0.18 and 0.04 < _lum(cta_bg) < 0.85:
        accent = _hex(cta_bg)
    else:  # neutral CTA (grey/black): the brand colour is the most common saturated colour in the site's own imagery
        img_acc = _image_accent([p.get('path') for p in (parts_cap or {}).get('parts') or [] if p.get('kind') in ('shot', 'card', 'cta', 'logo')])
        if img_acc:
            accent = _hex(img_acc)
    site_dark = _lum(bg) < 0.18
    theme = 'night' if (path == 'saas' or site_dark) else 'studio'
    style = {'theme': theme, 'accent': accent, 'siteBg': _hex(bg), 'siteDark': site_dark,
             'fontHead': font_key(b.get('font_head')), 'fontBody': font_key(b.get('font_body')),
             'headWeight': int(b.get('weight_head') or 700) if str(b.get('weight_head') or '').isdigit() else 700,
             'cta': {'bg': _hex(cta_bg) if cta_bg else accent, 'color': _hex(_rgb(cta.get('color')) or (255, 255, 255)),
                     'radius': float(cta.get('radius') or 999), 'text': _label(cta.get('text'))}}
    if style['fontBody'] in ('Fraunces', 'InstrumentSerif', 'Lora', 'PlayfairDisplay', 'DMSerifDisplay', 'CormorantGaramond'):
        style['fontBody'] = 'InterTight'
    return style


# ------------------------------------------------------------------------------------------------ parts
PART_PRIORITY = {'cta': 0, 'logo': 1, 'shot': 2, 'price': 3, 'review': 4, 'card': 5}


def site_parts(url, wd, log=None):
    if not url:
        return {}
    try:
        import sitecap
        cap = sitecap.capture_parts(url, os.path.join(wd, 'site'))
    except Exception as e:
        if log:
            log('parts capture failed: %s' % type(e).__name__, 'warn')
        return {}
    if log:
        kinds = [p['kind'] for p in cap.get('parts') or []]
        log('parts capture: %d parts (%s)%s' % (len(kinds), ','.join(kinds), (' (%s)' % cap['error']) if cap.get('error') else ''))
    return cap


def pick_parts(cap, slots):
    """-> [(id, part)] best parts that fit the free photo slots (renderer route accepts 12 photos)."""
    from PIL import Image
    rows = []
    for p in (cap or {}).get('parts') or []:
        path = p.get('path')
        if not path or not os.path.isfile(path):
            continue
        try:
            with Image.open(path) as im:
                w, h = im.size
        except Exception:
            continue
        if p['kind'] == 'shot' and (w < 500 or h < 300):
            continue
        try:  # lazy-loaded / unpainted elements come out as a flat block -> skip
            from PIL import ImageStat
            with Image.open(path) as im:
                if max(ImageStat.Stat(im.convert('L').resize((64, 64))).stddev) < 14:
                    continue
        except Exception:
            continue
        rows.append(dict(p, pw=w, ph=h))
    rows.sort(key=lambda p: (PART_PRIORITY.get(p['kind'], 9), p.get('top', 0)))
    seen, out = {}, []
    for p in rows:
        if p['kind'] in ('cta', 'logo') and seen.get(p['kind']):
            continue
        if seen.get(p['kind'], 0) >= 3:
            continue
        seen[p['kind']] = seen.get(p['kind'], 0) + 1
        out.append(('part_%d' % len(out), p))
        if len(out) >= slots:
            break
    return out


# ------------------------------------------------------------------------------------------------ product cutouts
def plain_background(path):
    """Product-on-plain-background test: the image border is near-uniform (low variance) -> safe to cut out."""
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            im = im.convert('L').resize((96, 96))
            px = list(im.getdata())
        border = px[:96] + px[-96:] + px[::96] + px[95::96]
        mean = sum(border) / len(border)
        var = sum((x - mean) ** 2 for x in border) / len(border)
        return var ** 0.5 < 14
    except Exception:
        return False


def cutout(path, out_dir):
    """-> transparent PNG path or None. Uses the tools venv (rembg); never raises."""
    if not os.path.isfile(TOOLS_PY) or not plain_background(path):
        return None
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, 'cut_' + os.path.splitext(os.path.basename(path))[0] + '.png')
    if os.path.isfile(dst):
        return dst
    try:
        r = subprocess.run([TOOLS_PY, os.path.join(core.HERE, 'tools', 'cutout.py'), path, dst], capture_output=True, timeout=120)
        return dst if r.returncode == 0 and os.path.isfile(dst) else None
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ music
def pick_music(music_dir, seed, total_seconds, recent=()):
    """v2 uses the driving 'upbeat' tracks only (beat-cut editing needs a clear pulse); avoids recent tracks."""
    import random
    d = os.path.join(music_dir, 'upbeat')
    tracks = sorted(os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(('.mp3', '.m4a', '.wav'))) if os.path.isdir(d) else []
    if not tracks:
        return None, 0.0
    rec = set(recent or ())
    pool = [t for t in tracks if os.path.relpath(t, music_dir) not in rec] or tracks
    rng = random.Random(seed)
    t = rng.choice(pool)
    try:
        import gen
        safe = max(0.0, gen.dur(t) - total_seconds - 2.0)
    except Exception:
        safe = 0.0
    starts = [s for s in (0, 4, 8, 12, 16) if s <= safe]
    return t, float(rng.choice(starts or [0]))


# ------------------------------------------------------------------------------------------------ beat grid + snapping
def beat_grid(music_path):
    """-> {'beats': [s], 'strong': [s], 'bpm'} from <track>.beats.json (tools/beatgrid.py), else a numpy energy-flux estimate."""
    if not music_path:
        return None
    side = music_path + '.beats.json'
    if os.path.isfile(side):
        try:
            return json.load(open(side))
        except ValueError:
            pass
    try:
        import numpy as np
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', music_path, '-t', '90', '-ac', '1', '-ar', '11025', '-f', 's16le', '-'],
                             capture_output=True, timeout=60).stdout
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        hop = 256
        e = np.array([float(np.sum(x[i:i + 1024] ** 2)) for i in range(0, len(x) - 1024, hop)])
        flux = np.maximum(0, np.diff(np.log1p(e * 1000)))
        sr_env = 11025.0 / hop
        ac = np.correlate(flux - flux.mean(), flux - flux.mean(), 'full')[len(flux) - 1:]
        lo, hi = int(sr_env * 60 / 160), int(sr_env * 60 / 80)
        lag = lo + int(np.argmax(ac[lo:hi]))
        T = lag / sr_env
        phase = max(range(lag), key=lambda p: flux[p::lag].sum())
        t0 = phase / sr_env
        beats = [t0 + i * T for i in range(int((len(flux) / sr_env - t0) / T))]
        return {'beats': beats, 'strong': beats[::4], 'bpm': round(60 / T, 1)}
    except Exception:
        return None


def align_offset(grid, offset):
    """Start the music so a beat lands on video frame 2 (the hook's first hit)."""
    if not grid or not grid.get('beats'):
        return offset
    b = min(grid['beats'], key=lambda t: abs(t - offset))
    return max(0.0, b - 2.0 / FPS)


def grid_frames(grid, offset, total_f):
    if not grid:
        return [], []
    f = [int(round((t - offset) * FPS)) for t in grid.get('beats') or [] if t >= offset]
    s = [int(round((t - offset) * FPS)) for t in grid.get('strong') or [] if t >= offset]
    return [x for x in f if 0 <= x <= total_f + 30], [x for x in s if 0 <= x <= total_f + 30]


def snap_cuts(beats, vo_durs, gframes, min_frames, lead=4):
    """Move every cut to the nearest music beat that still leaves the VO line complete (+3f) -> (beats, offsets, total, stats)."""
    if not gframes:
        start, offs = 0, []
        for i, b in enumerate(beats):
            offs.append(start + (2 if i == 0 else lead))
            start += b['frames']
        return beats, offs, start, {'snapped': 0, 'cuts': max(0, len(beats) - 1)}
    start, offs, snapped = 0, [], 0
    for i, b in enumerate(beats):
        ld = 2 if i == 0 else lead
        offs.append(start + ld)
        if i < len(beats) - 1:
            vo_end = start + ld + int(vo_durs[i] * FPS + 0.999)
            lo = max(vo_end + 3, start + min_frames.get(b['type'], 45))
            cut = start + b['frames']
            cands = [g for g in gframes if lo <= g <= max(cut, lo) + 20]  # always reachable: next beat after the VO ends
            if cands:
                new = min(cands, key=lambda g: abs(g - cut))
                b['frames'] = new - start
                snapped += 1
        start += b['frames']
    return beats, offs, start, {'snapped': snapped, 'cuts': max(0, len(beats) - 1)}


def beat_alignment(beats, gframes, tol=2):
    """Share of cuts within tol frames of a music beat (quality bar >= 0.8)."""
    if not gframes or len(beats) < 2:
        return None
    cuts, acc = [], 0
    for b in beats[:-1]:
        acc += b['frames']
        cuts.append(acc)
    return round(sum(1 for c in cuts if min(abs(c - g) for g in gframes) <= tol) / len(cuts), 2)


# ------------------------------------------------------------------------------------------------ cues (shared with renderer)
def _entrances(local_grid, n, first, last, gap=9):
    out, prev = [], first - gap
    for g in local_grid:
        if len(out) >= n:
            break
        if g >= first and g - prev >= gap and g <= last:
            out.append(g)
            prev = g
    step = max(gap, int((last - (out[-1] if out else first)) / max(1, n - len(out) + 1))) if len(out) < n else 0
    while len(out) < n:
        nxt = (out[-1] + step) if out else first
        out.append(min(nxt, last))
    return out


def item_count(b):
    t = b['type']
    if t in ('benefits', 'problem'):
        return len(b.get('items') or [])
    if t == 'ui_demo':
        return len(b.get('steps') or [])
    if t == 'chat':
        return len(b.get('messages') or [])
    if t == 'showcase':
        return max(1, len(b.get('photos') or []))
    if t == 'before_after':
        return len((b.get('before') or {}).get('points') or []) + len((b.get('after') or {}).get('points') or [])
    if t == 'website':
        return len(b.get('parts') or [])
    if t == 'hook':
        return len((b.get('text') or '').split()) if b.get('arch') == 'kinetic' else max(1, len(b.get('parts') or []))
    if t == 'statement':
        return len((b.get('text') or '').split())
    return 1


def add_cues(beats, gframes):
    """beat['cue'] = scene-local frames (0 = the cut): head, items[], click, land. The renderer animates on exactly these frames."""
    start = 0
    for b in beats:
        n, fr = item_count(b), b['frames']
        local = [g - start for g in gframes if start <= g < start + fr]
        t = b['type']
        cue = {'head': 2}
        if t == 'hook':
            arch = b.get('arch') or 'kinetic'
            if arch == 'url':
                ty = min(28, 6 + int(len(b.get('typed') or '') * 1.1))
                cue.update(typeStart=3, typeEnd=3 + ty, click=3 + ty + 5, land=3 + ty + 10, head=3 + ty + 14)
                cue['items'] = _entrances(local, n, cue['land'] + 2, fr - 18, gap=4)
            elif arch == 'kinetic':
                cue['items'] = _entrances([], n, 1, min(fr - 20, 4 + 4 * n), gap=4)  # all words on screen within ~1s
                cue['land'] = 1
            else:
                cue['land'] = 1
                cue['items'] = _entrances(local, n, 6, fr - 20, gap=6)
                cue['head'] = 8
        elif t == 'cta':
            cue['items'] = _entrances(local, 2, 12, fr - 30, gap=10)
            cue['land'] = cue['items'][0]
            cue['click'] = cue['items'][1] + 14
        elif t == 'website':
            cue['land'] = 4
            cue['items'] = _entrances(local, n, 18, fr - 30, gap=8)
            cue['click'] = (cue['items'][-1] if cue['items'] else 30) + 16
        elif t == 'ui_demo':
            ty = min(30, 6 + int(len(b.get('input') or '') * 1.0))
            cue.update(typeStart=12, typeEnd=12 + ty, click=12 + ty + 8, land=12 + ty + 16)
            cue['items'] = _entrances(local, n, 8, fr - 16, gap=8)
        elif t == 'stat':
            cue['land'] = 26
            cue['items'] = [8]
        elif t == 'statement':
            cue['items'] = _entrances(local, n, 2, min(fr - 24, 50), gap=4)
        else:
            cue['items'] = _entrances(local, n, 12, fr - 22, gap=9)
        b['cue'] = cue
        start += fr
    return beats


PRE = 4  # must match PRE in v2/MotionV2.jsx


def sfx_events(beats, sfx, gstrong=()):
    """(path, frame, volume) list from the cues. Whooshes alternate two samples; repeated pops step down in volume (S2);
    min 6 frames apart; whole-frame impacts only on the hook, the strongest middle hit and the CTA (R4)."""
    ev, start, w = [], 0, 0
    for i, b in enumerate(beats):
        c, t = b.get('cue') or {}, b['type']
        st = start - PRE  # renderer shows scene time t+PRE (scenes start entering during the cut)
        if i > 0:
            ev.append((sfx['whoosh_a' if w % 2 == 0 else 'whoosh_b'], start - 4, 0.30, 2))
            w += 1
        items = c.get('items') or []
        if t == 'hook':
            arch = b.get('arch')
            if arch == 'url':
                ev.append((sfx['typing'], st + c['typeStart'], 0.32, 1))
                ev.append((sfx['click'], st + c['click'], 0.5, 1))
                ev.append((sfx['impact'], st + c['land'], 0.42, 1))
            elif arch == 'kinetic':
                for k, f in enumerate(items[:6]):
                    ev.append((sfx['tick'], st + f, 0.26 - 0.02 * k, 3))
                ev.append((sfx['impact'], st + 1, 0.4, 1))
            else:
                ev.append((sfx['impact'], st + 1, 0.45, 1))
                for k, f in enumerate(items[1:4]):
                    ev.append((sfx['swipe'], st + f, 0.22, 3))
        elif t == 'cta':
            ev.append((sfx['riser'], max(0, start - 62), 0.20, 2))
            ev.append((sfx['impact'], st + c['land'], 0.42, 1))
            ev.append((sfx['pop_a'], st + items[1], 0.3, 2))
            ev.append((sfx['click'], st + c['click'], 0.5, 1))
            ev.append((sfx['ding'], st + c['click'] + 6, 0.16, 3))
        elif t == 'website':
            ev.append((sfx['swoosh'], st + 2, 0.24, 2))
            for k, f in enumerate(items):
                ev.append((sfx['pop_a' if k % 2 == 0 else 'pop_b'], st + f, max(0.18, 0.34 - 0.04 * k), 3))
            ev.append((sfx['click'], st + c['click'], 0.48, 1))
        elif t == 'ui_demo':
            ev.append((sfx['typing'], st + c['typeStart'], 0.28, 2))
            ev.append((sfx['click'], st + c['click'], 0.48, 1))
            ev.append((sfx['shimmer'], st + c['land'], 0.18, 3))
        elif t == 'stat':
            for k in range(6):
                ev.append((sfx['tick'], st + 8 + k * 3, 0.14, 4))
            ev.append((sfx['pop_a'], st + c['land'], 0.32, 2))
        elif t == 'chat':
            for k, f in enumerate(items):
                ev.append((sfx['pop_b'], st + f, 0.3 - 0.04 * k, 2))
        elif t == 'showcase':
            for k, f in enumerate(items[:4]):
                ev.append((sfx['swipe'], st + f, 0.24 - 0.03 * k, 3))
        elif t == 'statement':
            for k, f in enumerate(items[:5]):
                ev.append((sfx['tick'], st + f, 0.22 - 0.02 * k, 4))
        else:
            for k, f in enumerate(items):
                ev.append((sfx['pop_a' if k % 2 == 0 else 'pop_b'], st + f, max(0.16, 0.32 - 0.04 * k), 3))
        start += b['frames']
    ev.sort(key=lambda e: (e[1], e[3]))
    out = []
    for p, f, v, pri in ev:
        if not p:
            continue
        f = max(0, f)
        if out and f - out[-1][1] < 6:
            if pri < out[-1][3]:
                out[-1] = (p, f, v, pri)
            continue
        out.append((p, f, v, pri))
    # density cap: <= 1.5 events per second over any 2s window (drop the lowest-priority extras)
    final = []
    for e in out:
        win = [x for x in final if e[1] - x[1] < 60]
        if len(win) >= 3 and e[3] >= 3:
            continue
        final.append(e)
    return [(p, f, round(v, 3)) for p, f, v, _ in final]


def ensure_sfx_v2(sfx_dir):
    """CC0 SFX set (Freesound, see assets/SFX-CREDITS.md) -> {name: path}; missing files fall back to motion.ensure_sfx() synths."""
    out = {}
    for n in SFX_V2:
        p = os.path.join(sfx_dir, 'v2', n + '.wav')
        if os.path.isfile(p):
            out[n] = p
    return out


# ------------------------------------------------------------------------------------------------ CTA guard
FOLLOW = re.compile(r'\b(follow|subscribe|save|like|share|ikuti|simpan)\b', re.I)


def fix_cta(beats, name, host):
    """Never end on follow/save: the CTA is the real next step on the real domain (quality bar)."""
    for b in beats:
        if b.get('type') != 'cta':
            continue
        if FOLLOW.search(b.get('action') or '') or not b.get('action'):
            b['action'] = ('Visit ' + host)[:28] if host else 'Get started'
        if FOLLOW.search(b.get('headline') or ''):
            b['headline'] = ('Try %s today' % name)[:52] if name else 'Start today'
        if host and FOLLOW.search(b.get('url') or b.get('contact') or ''):
            b['url'] = host
    return beats


# ------------------------------------------------------------------------------------------------ hook archetypes
HOOK_ARCHS = ('url', 'pullback', 'slam', 'kinetic', 'deck')


def pick_hook(path, has_site, n_photos, n_parts, recent_archs, rng):
    if path == 'saas' and has_site:
        pool = ['url', 'pullback', 'slam', 'kinetic']
    elif n_photos >= 2:
        pool = ['slam', 'deck', 'kinetic', 'url' if has_site else 'slam']
    elif n_photos == 1 or n_parts:
        pool = ['slam', 'kinetic']
    else:
        pool = ['kinetic']
    fresh = [p for p in pool if p not in (recent_archs or [])[:2]] or pool
    return rng.choice(fresh)
