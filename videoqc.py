"""Pre-delivery video QC (v8) + the renderer text-collision test helpers.

Checks on frames sampled from the rendered (silent) video, using the render metadata (beat timeline + on-screen texts):
  blank   : near-uniform frames (failed photo/clip load, empty layout) lasting >= 0.5s
  holds   : same coarse layout for > 2.8s (motion-robust block compare, same metric as the v6 QC script)
  text    : OCR word boxes per beat: clipped at the frame edge, overlapping other words, or a long headline word
            that is only ever read truncated (e.g. 'PERSETU' but never 'PERSETUJUAN')
Never raises; returns a report dict. The pipeline re-renders once with fixes and always delivers (result logged).
"""
import difflib, json, os, re, shutil, subprocess, time

FPS = 30
W, H = 540, 960     # analysis resolution (half of 1080x1920)


def _norm(t):
    return re.sub(r'[^0-9a-z]', '', str(t).lower())


def ocr_boxes(img):
    """PIL image -> [{'t','conf','x','y','w','h'}] (normal + inverted pass, merged). [] without tesseract."""
    exe = shutil.which('tesseract')
    if not exe:
        return []
    import tempfile
    from PIL import ImageOps
    g = img.convert('L')
    out = []
    for k, im in enumerate((g, ImageOps.invert(g))):
        fd, tmp = tempfile.mkstemp(suffix='.png')
        os.close(fd)
        try:
            im.save(tmp)
            r = subprocess.run([exe, tmp, '-', '--psm', '11', 'tsv'], capture_output=True, text=True, timeout=60,
                               env=dict(os.environ, OMP_THREAD_LIMIT='1'))
        except Exception:
            continue
        finally:
            os.remove(tmp)
        for line in r.stdout.splitlines()[1:]:
            p = line.split('\t')
            if len(p) < 12:
                continue
            try:
                conf = float(p[10])
            except ValueError:
                continue
            t = _norm(p[11])
            if conf < 55 or len(t) < 3:
                continue
            box = {'t': t, 'conf': conf, 'x': int(p[6]), 'y': int(p[7]), 'w': int(p[8]), 'h': int(p[9])}
            if not any(b['t'] == t and abs(b['x'] - box['x']) < 6 and abs(b['y'] - box['y']) < 6 for b in out):
                out.append(box)
    return out


def _inter(a, b):
    ix = max(0, min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']))
    iy = max(0, min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']))
    return ix * iy


def frame_text_issues(img, long_words=()):
    """-> {'words': set, 'clipped': [...], 'overlap': [...], 'truncated': [...]} for one frame."""
    boxes = ocr_boxes(img)
    wd, ht = img.size
    counts = {}
    for b in boxes:
        counts[b['t']] = counts.get(b['t'], 0) + 1
    res = {'words': {b['t'] for b in boxes}, 'clipped': [], 'overlap': [], 'truncated': []}
    for b in boxes:
        if counts[b['t']] > 1 or b['h'] < ht * 0.02:   # tickers/marquees repeat on purpose; tiny UI text ignored
            continue
        # ticker/marquee rows repeat their words: an edge fragment whose row also holds the full word is a ticker, not a clip
        row = [o for o in boxes if o is not b and abs((o['y'] + o['h'] / 2) - (b['y'] + b['h'] / 2)) < 0.6 * b['h']]
        if any(b['t'] in o['t'] or o['t'] in b['t'] for o in row):
            continue
        # an edge fragment of a word that is fully readable elsewhere in the same frame = marquee/ticker copy
        if any(o is not b and len(o['t']) > len(b['t']) and (o['t'].startswith(b['t']) or o['t'].endswith(b['t'])) for o in boxes):
            continue
        if (b['x'] <= 2 or b['x'] + b['w'] >= wd - 2) and len(b['t']) >= 4 and b['conf'] >= 70:
            res['clipped'].append(b['t'])
    big = [b for b in boxes if b['conf'] >= 70 and b['h'] >= ht * 0.025 and len(b['t']) >= 4]
    for i, a in enumerate(big):
        for b in big[i + 1:]:
            if a['t'] != b['t'] and _inter(a, b) > 0.5 * min(a['w'] * a['h'], b['w'] * b['h']):
                res['overlap'].append('%s/%s' % (a['t'], b['t']))
    lw = [_norm(w) for w in long_words if len(_norm(w)) >= 7]
    for b in boxes:   # a fragment of a long word at the frame edge or under another word = cut/overlapped text
        edge = b['x'] <= 4 or b['x'] + b['w'] >= wd - 4
        under = any(o is not b and _inter(o, b) > 0.3 * b['w'] * b['h'] for o in boxes)
        for w in lw:
            if b['t'] != w and len(b['t']) >= 5 and (w.startswith(b['t']) or w.endswith(b['t'])) and b['h'] >= ht * 0.025 and (edge or under):
                res['truncated'].append('%s<%s' % (b['t'], w))
    return res


def found(word, words):
    w = _norm(word)
    return any(x == w or (len(x) >= len(w) - 1 and difflib.SequenceMatcher(None, x, w).ratio() >= 0.85) for x in words)


def beat_text_report(frames, long_words):
    """frames: PIL images of one beat. A truncation only counts if that word is never read intact in this beat."""
    rep = {'clipped': [], 'overlap': [], 'truncated': [], 'read': set()}
    for im in frames:
        r = frame_text_issues(im, long_words)
        rep['read'] |= r['words']
        rep['clipped'] += r['clipped']
        rep['overlap'] += r['overlap']
        rep['truncated'] += r['truncated']
    rep['truncated'] = sorted({t for t in rep['truncated'] if not found(t.split('<')[1], rep['read'])})
    rep['clipped'] = sorted(set(rep['clipped']))
    rep['overlap'] = sorted(set(rep['overlap']))
    rep['missing'] = sorted({w for w in long_words if len(_norm(w)) >= 7} - {w for w in long_words if found(w, rep['read'])})
    rep['read'] = sorted(rep['read'])
    rep['ok'] = not (rep['clipped'] or rep['overlap'] or rep['truncated'])
    return rep


# ------------------------------------------------------------------------------------------------ video level
def _iter_frames(path, fps=None, w=270, h=480):
    """Stream small RGB frames from ffmpeg one at a time (constant memory: the worker unit has MemoryHigh=1200M,
    decoding a whole 30 fps clip into one float array needed ~1.5 GB and stalled the worker)."""
    import numpy as np
    vf = ('fps=%d,' % fps if fps else '') + 'scale=%d:%d' % (w, h)
    p = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-i', path, '-vf', vf, '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = w * h * 3
    t0 = time.monotonic()
    try:
        while time.monotonic() - t0 < 300:
            buf = p.stdout.read(size)
            if not buf or len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        try:
            p.kill()
        except Exception:
            pass
        p.wait()


def blank_runs(path, fps=6, min_s=0.5):
    """Runs of near-uniform frames (std < 4 over the whole frame) -> [(start_s, dur_s)]."""
    return _runs_from([float(f.mean(axis=2).std()) for f in _iter_frames(path, fps)], fps, min_s)


def _grids(f):
    import numpy as np
    a = f.astype(np.float32)
    g = a.mean(axis=2)
    gx = np.abs(np.diff(g, axis=1))[:-1, :]
    gy = np.abs(np.diff(g, axis=0))[:, :-1]
    e = ((gx + gy) > 40).astype(np.float32)[:465, :255]
    return g, a.reshape(32, 15, 18, 15, 3).mean(axis=(1, 3)), e.reshape(31, 15, 17, 15).mean(axis=(1, 3))


def _holds_from(cols, eds, limit=2.8, thr=18.0):
    import numpy as np
    n = len(cols)
    if not n:
        return 0.0, []
    col, ed = np.stack(cols), np.stack(eds)
    L = 6
    sc = np.zeros(n)
    for t in range(n - L):
        dc = np.abs(col[t + L] - col[t]).max(axis=2) > 18
        de = np.abs(ed[t + L] - ed[t]) > 0.12
        sc[t + L // 2] = (dc.mean() * 0.5 + de.mean() * 0.5) * 100
    chg = []
    for t in range(1, n - 1):
        if sc[t] >= thr and sc[t] >= sc[t - 1] and sc[t] >= sc[t + 1] and (not chg or t - chg[-1] >= 9):
            chg.append(t)
    bounds = [0] + chg + [n]
    holds = [((bounds[i + 1] - bounds[i]) / FPS, bounds[i] / FPS) for i in range(len(bounds) - 1)]
    return round(max(h for h, _ in holds), 2), [(round(s, 1), round(h, 1)) for h, s in holds if h > limit]


def _runs_from(sd, fps, min_s):
    runs, st = [], None
    for i, v in enumerate(list(sd) + [99]):
        if v < 4 and st is None:
            st = i
        elif v >= 4 and st is not None:
            if (i - st) / fps >= min_s:
                runs.append((round(st / fps, 2), round((i - st) / fps, 2)))
            st = None
    return runs


def layout_holds(path, limit=2.8, thr=18.0):
    """Same metric as the v6 layouthold QC: -> (longest_s, [(start_s, dur_s) > limit]). Streams per frame and keeps only
    the 32x18 colour / 31x17 edge grids (a few KB per frame)."""
    cols, eds = [], []
    for f in _iter_frames(path):
        _, c, e = _grids(f)
        cols.append(c)
        eds.append(e)
    return _holds_from(cols, eds, limit, thr)


def scan_video(path, limit=2.8, min_blank_s=0.5, hold_thr=18.0):
    """One decode pass for both blank runs (every 5th frame = 6 fps) and layout holds -> (blank, (longest, holds))."""
    cols, eds, sd = [], [], []
    step = max(1, FPS // 6)
    for i, f in enumerate(_iter_frames(path)):
        g, c, e = _grids(f)
        cols.append(c)
        eds.append(e)
        if i % step == 0:
            sd.append(float(g.std()))
    return _runs_from(sd, FPS / step, min_blank_s), _holds_from(cols, eds, limit, hold_thr)


def _frame_at(path, t):
    from PIL import Image
    import io
    p = subprocess.run(['ffmpeg', '-loglevel', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d' % (W, H),
                        '-f', 'image2', '-c:v', 'png', '-'], capture_output=True, timeout=60)
    return Image.open(io.BytesIO(p.stdout)).convert('RGB') if p.stdout else None


LONG_MIN = 7


def beat_words(beat):
    txt = ' '.join(str(beat.get(k) or '') for k in ('text', 'headline', 'label', 'sub', 'action'))
    for k in ('items', 'steps'):
        txt += ' ' + ' '.join(str(x) for x in beat.get(k) or [])
    return sorted({w for w in re.findall(r'[A-Za-z]+', txt) if len(w) >= LONG_MIN})


def check_video(path, beats, hold_limit=2.8, hold_thr=18.0):
    """beats: render props beats (with frames). -> report {'ok', 'blank', 'holds', 'longest_hold', 'text': {i: rep}, 'fail_beats'}"""
    rep = {'blank': [], 'holds': [], 'longest_hold': None, 'text': {}, 'fail_beats': [], 'ok': True, 'error': None}
    try:
        from concurrent.futures import ThreadPoolExecutor
        scan_ex = ThreadPoolExecutor(max_workers=1)
        scan = scan_ex.submit(scan_video, path, hold_limit, hold_thr=hold_thr)  # decode/numpy pass runs alongside the OCR threads below
        t0 = 0
        starts, jobs = [], []
        for i, b in enumerate(beats):
            fr = int(b.get('frames') or 90)
            starts.append((t0, fr))
            if b.get('type') not in ('footage',):
                # settled moments: ~0.9s after each shot start (beat start + VO-phrase cuts), max 3 per beat
                pts = sorted({min(fr - 6, int(c) + 26) for c in [0] + list(b.get('cuts') or [])})
                if len(pts) > 3:
                    pts = [pts[0], pts[len(pts) // 2], pts[-1]]
                jobs.append((i, t0, pts, beat_words(b)))
            t0 += fr

        def _one(job):
            i, b0, pts, words = job
            frames = [im for im in (_frame_at(path, (b0 + p) / FPS) for p in pts) if im is not None]
            return i, beat_text_report(frames, words)
        # 2 OCR threads: tesseract is the slow part and the worker unit allows 1.5 CPUs
        with ThreadPoolExecutor(max_workers=int(os.environ.get('RACHEL_QC_THREADS', '2'))) as ex:
            for i, tr in ex.map(_one, jobs):
                rep['text'][i] = tr
                if not tr['ok']:
                    rep['fail_beats'].append(i)
        rep['blank'], (rep['longest_hold'], rep['holds']) = scan.result(timeout=400)
        scan_ex.shutdown()
        for s, d in rep['blank']:
            for i, (b0, fr) in enumerate(starts):
                if b0 / FPS <= s < (b0 + fr) / FPS and i not in rep['fail_beats']:
                    rep['fail_beats'].append(i)
        for s, d in rep['holds']:
            for i, (b0, fr) in enumerate(starts):
                if b0 / FPS <= s + d / 2 < (b0 + fr) / FPS and i not in rep['fail_beats']:
                    rep['fail_beats'].append(i)
        rep['fail_beats'].sort()
        rep['ok'] = not rep['fail_beats']
    except Exception as e:  # QC must never block delivery
        rep['error'] = '%s: %s' % (type(e).__name__, str(e)[:160])
    return rep


def summary(rep):
    bits = ['ok' if rep.get('ok') else 'FAIL beats %s' % [b + 1 for b in rep.get('fail_beats') or []]]  # 1-based like the fix notes
    if rep.get('blank'):
        bits.append('blank %s' % rep['blank'])
    bits.append('longest hold %ss' % rep.get('longest_hold'))
    if rep.get('holds'):
        bits.append('holds>2.8s %s' % rep['holds'])
    for i, t in (rep.get('text') or {}).items():
        issues = [k + '=' + ','.join(t[k][:3]) for k in ('clipped', 'overlap', 'truncated') if t.get(k)]
        if issues:
            bits.append('beat %d %s' % (int(i) + 1, ' '.join(issues)))
    if rep.get('error'):
        bits.append('qc error %s' % rep['error'])
    return '; '.join(bits)



# ----------------------------------------------------------------------------------------------- Motion v2 quality bar
PLACEHOLDER_RE = re.compile(r'unavailable|lorem ipsum|placeholder|tokokamu|yourshop|example\.com|follow (us|for)|save this', re.I)
ASSET_TYPES = {'website', 'showcase', 'footage', 'ui_demo'}


def _frame_gray(path, t, w=108, h=192):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-vf', 'scale=%d:%d,format=gray' % (w, h),
                          '-f', 'rawvideo', '-'], capture_output=True, timeout=60).stdout
    return raw if len(raw) == w * h else None


def loudness(path):
    """Integrated loudness (LUFS) of the final mix via ffmpeg ebur128."""
    try:
        err = subprocess.run(['ffmpeg', '-v', 'info', '-nostats', '-i', path, '-af', 'ebur128', '-f', 'null', '-'], capture_output=True, text=True, timeout=120).stderr
        m = re.findall(r'I:\s*(-?[\d.]+) LUFS', err)
        return float(m[-1]) if m else None
    except Exception:
        return None


def quality_bar(video, beats, props=None, cut_beat_ratio=None):
    """Motion v2 quality bar (logged per video, never blocks delivery):
    motion by frame 3, >= 70% beats carry a real asset, >= 80% cuts on a music beat, no placeholder / follow-save text,
    headline text >= 48px (renderer fits >= 54px by construction), final mix within -14 +/- 2 LUFS."""
    props = props or {}
    out = {}
    try:
        a, b = _frame_gray(video, 0.0), _frame_gray(video, 3.0 / 30)
        out['motion_by_f3'] = bool(a and b and sum(abs(x - y) for x, y in zip(a, b)) / len(a) > 0.6)
    except Exception:
        out['motion_by_f3'] = None
    real = 0
    for bt in beats:
        if bt.get('type') in ASSET_TYPES or bt.get('parts') or bt.get('backdrop') or bt.get('photos') or bt.get('type') == 'cta' and props.get('parts'):
            real += 1
    out['real_asset_ratio'] = round(real / max(1, len(beats)), 2)
    out['cut_beat_ratio'] = cut_beat_ratio
    texts = json.dumps([{k: v for k, v in bt.items() if k in ('text', 'headline', 'items', 'action', 'sub', 'label', 'steps', 'result')} for bt in beats], ensure_ascii=False)
    out['placeholder_text'] = bool(PLACEHOLDER_RE.search(texts))
    out['lufs'] = loudness(video)
    fails = []
    if out['motion_by_f3'] is False:
        fails.append('no motion by frame 3')
    if out['real_asset_ratio'] < 0.7:
        fails.append('real assets %.0f%% < 70%%' % (out['real_asset_ratio'] * 100))
    if cut_beat_ratio is not None and cut_beat_ratio < 0.8:
        fails.append('cuts on beat %.0f%% < 80%%' % (cut_beat_ratio * 100))
    if out['placeholder_text']:
        fails.append('placeholder/follow-save text')
    if out['lufs'] is not None and abs(out['lufs'] + 14) > 2:
        fails.append('loudness %.1f LUFS' % out['lufs'])
    out['fails'] = fails
    out['ok'] = not fails
    return out
