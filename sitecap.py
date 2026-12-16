"""Website visuals for website-input orders (v8): real screenshots + real images from the customer's own site.

capture(url, outdir) -> {'shots': [...], 'images': [...], 'og_image': path|None, 'title', 'error'}
  shots : mobile hero (390x844 @2x), mobile full page (capped), desktop hero (1366x854), desktop full page (capped)
  images: og:image + the largest on-page <img> (>= 480px, not svg/icon/logo), downloaded through the page
Read-only page visits with headless Chromium (Playwright); one page load per viewport; hard timeouts; never raises.
"""
import json, os, re, time

MOBILE = {'viewport': {'width': 390, 'height': 844}, 'device_scale_factor': 2, 'is_mobile': True, 'has_touch': True,
          'user_agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1'}
DESKTOP = {'viewport': {'width': 1366, 'height': 854}, 'device_scale_factor': 2}  # 2x so focal zoom on 1080x1920 stays sharp
MAX_FULL_H = {'mobile': 5200, 'desktop': 3600}   # css px; long pages are cut (the hero + first sections matter)
IMG_JS = """() => {
  const out = []; const seen = new Set();
  for (const im of Array.from(document.images)) {
    const src = im.currentSrc || im.src || '';
    if (!src || seen.has(src) || /\\.svg(\\?|$)/i.test(src) || src.startsWith('data:')) continue;
    const w = im.naturalWidth || 0, h = im.naturalHeight || 0;
    const r = im.getBoundingClientRect();
    const hint = ((im.alt || '') + ' ' + (im.className || '') + ' ' + src).toLowerCase();
    if (w < 480 || h < 320 || /logo|icon|avatar|favicon|sprite|badge|payment|flag/.test(hint)) continue;
    seen.add(src); out.push({src, w, h, alt: (im.alt || '').slice(0, 120), top: r.top + window.scrollY});
  }
  const og = (document.querySelector('meta[property="og:image"],meta[name="og:image"],meta[name="twitter:image"]') || {}).content || '';
  return {imgs: out.sort((a, b) => b.w * b.h - a.w * a.h).slice(0, 8), og, title: document.title || ''};
}"""


# The shop worker unit runs with TasksMax=64 / MemoryMax=1500M: multi-process Chromium crashes there
# ('Target crashed'), so run it single-process (one renderer, few threads).
LAUNCH_ARGS = ['--no-sandbox', '--disable-dev-shm-usage', '--single-process', '--no-zygote', '--disable-gpu']

def _settle(page):
    try:
        page.wait_for_load_state('networkidle', timeout=8000)
    except Exception:
        pass
    # trigger lazy images / scroll-reveal animations, then go back to the top
    try:
        page.evaluate("""async () => { const H = Math.min(document.body.scrollHeight, 6000);
          for (let y = 0; y < H; y += 700) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); }
          window.scrollTo(0, 0); await new Promise(r => setTimeout(r, 400)); }""")
    except Exception:
        pass
    # hide cookie banners / chat bubbles that would cover the hero
    try:
        page.add_style_tag(content="[id*=cookie],[class*=cookie],[class*=consent],[id*=consent],iframe[src*=chat],[class*=whatsapp-float],[class*=crisp],[id*=tawk]{display:none!important}")
    except Exception:
        pass


SCROLLER_JS = """() => {
  const vh = window.innerHeight;
  const se = document.scrollingElement || document.documentElement;
  if (se.scrollHeight > vh * 1.3) return {inner: false, h: se.scrollHeight};
  let best = null;
  for (const el of document.querySelectorAll('body *')) {
    const st = getComputedStyle(el);
    if (!/(auto|scroll)/.test(st.overflowY) || el.scrollHeight < el.clientHeight * 1.3 || el.clientHeight < vh * 0.6) continue;
    if (!best || el.scrollHeight > best.scrollHeight) best = el;
  }
  if (!best) return {inner: false, h: se.scrollHeight};
  best.setAttribute('data-rachel-scroller', '1');
  return {inner: true, h: best.scrollHeight};
}"""
SCROLL_TO_JS = """(y) => { const el = document.querySelector('[data-rachel-scroller]'); if (el) el.scrollTop = y; else window.scrollTo(0, y);
  return el ? el.scrollTop : window.scrollY; }"""
HIDE_FIXED_JS = """() => { for (const el of document.querySelectorAll('body *')) { const p = getComputedStyle(el).position;
  if (p === 'fixed' || p === 'sticky') el.style.visibility = 'hidden'; } }"""


def _scroll_stitch(page, outdir, name, opts):
    """Tall 'scrolling' screenshot: viewport shots while scrolling the real scroller (window or an inner SPA container),
    stitched; fixed/sticky bars are kept only in the first tile. Works for pages where full_page screenshots are 1 screen."""
    try:
        from PIL import Image
        info = page.evaluate(SCROLLER_JS)
        vh = opts['viewport']['height']
        total = min(int(info.get('h') or 0), MAX_FULL_H[name])
        if total < vh * 1.3:
            return None
        tiles, y, last = [], 0, -1
        while y < total and len(tiles) < 8:
            got = page.evaluate(SCROLL_TO_JS, y)
            if got == last:
                break
            page.wait_for_timeout(250)
            tp = os.path.join(outdir, '_tile_%s_%d.png' % (name, len(tiles)))
            page.screenshot(path=tp)
            tiles.append((tp, got))
            if len(tiles) == 1:
                page.evaluate(HIDE_FIXED_JS)
            last = got
            y += int(vh * 0.9)
        page.evaluate(SCROLL_TO_JS, 0)
        if len(tiles) < 2:
            return None
        sf = opts.get('device_scale_factor', 1)
        ims = [(Image.open(p).convert('RGB'), off) for p, off in tiles]
        H = int((tiles[-1][1] + vh) * sf)
        canvas = Image.new('RGB', (ims[0][0].width, H), 'white')
        for im, off in ims:  # later tiles paste over earlier ones; first tile last so its header stays on top
            canvas.paste(im, (0, int(off * sf)))
        canvas.paste(ims[0][0], (0, 0))
        out = os.path.join(outdir, 'site_%s_full.jpg' % name)
        canvas.save(out, quality=82)
        for p, _ in tiles:
            os.remove(p)
        return out
    except Exception:
        return None


def _desktop_sharp(meta):
    """Cached desktop heroes from before 2x capture are too soft for a focal zoom."""
    shots = [s for s in (meta.get('shots') or []) if s.get('device') == 'desktop' and s.get('kind') == 'hero']
    if not shots:
        return bool(meta.get('shots') or meta.get('error'))
    try:
        from PIL import Image
        with Image.open(shots[0]['path']) as im:
            return im.size[0] >= 2000
    except Exception:
        return False


def capture(url, outdir, timeout_s=45):
    """Thread-safe entry: Playwright's sync API refuses to run inside a running asyncio loop -> use a worker thread then."""
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _capture(url, outdir, timeout_s)
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(_capture, url, outdir, timeout_s).result(timeout=timeout_s + 60)


def _capture(url, outdir, timeout_s=45):
    os.makedirs(outdir, exist_ok=True)
    meta_p = os.path.join(outdir, 'sitecap.json')
    if os.path.isfile(meta_p):
        try:
            cached = json.load(open(meta_p))
        except ValueError:
            cached = None
        if cached and _desktop_sharp(cached) and cached.get('scrolls'):
            return cached
    res = {'url': url, 'shots': [], 'images': [], 'og_image': None, 'title': '', 'error': None, 'secs': None, 'scrolls': True}
    t0 = time.monotonic()
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # playwright missing -> no site visuals, pipeline continues with typography
        res['error'] = 'playwright unavailable: %s' % type(e).__name__
        return res
    try:
        with sync_playwright() as pw:
            # single-process Chromium dies with its last context, so use one browser per device
            for name, opts in (('mobile', MOBILE), ('desktop', DESKTOP)):
                if time.monotonic() - t0 > timeout_s:
                    break
                br = pw.chromium.launch(headless=True, args=LAUNCH_ARGS)
                try:
                    ctx = br.new_context(**opts, locale='id-ID')
                    page = ctx.new_page()
                    page.set_default_timeout(20000)
                    try:
                        page.goto(url, wait_until='domcontentloaded', timeout=25000)
                        _settle(page)
                        page.wait_for_timeout(1200)  # let a hero carousel finish its swipe before the first frame
                        hero = os.path.join(outdir, 'site_%s_hero.jpg' % name)
                        page.screenshot(path=hero, type='jpeg', quality=88)
                        res['shots'].append({'path': hero, 'kind': 'hero', 'device': name})
                        if name == 'mobile':
                            # Later beats need later real screens. A full-page stitch is too tall for a 9:16 crop.
                            for step in range(1, 4):
                                page.evaluate(SCROLL_TO_JS, step * opts['viewport']['height'])
                                page.wait_for_timeout(350)
                                shot = os.path.join(outdir, 'site_mobile_s%d.jpg' % step)
                                page.screenshot(path=shot, type='jpeg', quality=88)
                                res['shots'].append({'path': shot, 'kind': 'scroll', 'device': 'mobile', 'index': step})
                            page.evaluate(SCROLL_TO_JS, 0)
                            page.wait_for_timeout(200)
                        full = _scroll_stitch(page, outdir, name, opts)
                        if full:
                            res['shots'].append({'path': full, 'kind': 'full', 'device': name})
                        if name == 'mobile':
                            info = page.evaluate(IMG_JS)
                            res['title'] = info.get('title', '')[:160]
                            cands = ([{'src': info['og'], 'alt': 'og:image', 'og': True}] if info.get('og') else []) + info.get('imgs', [])
                            for i, im in enumerate(cands[:7]):
                                try:
                                    r = ctx.request.get(im['src'], timeout=10000)
                                    ct = r.headers.get('content-type', '')
                                    if not r.ok or not re.match(r'image/(jpeg|png|webp)', ct):
                                        continue
                                    ext = {'image/png': '.png', 'image/webp': '.webp'}.get(ct.split(';')[0], '.jpg')
                                    p = os.path.join(outdir, 'site_img%02d%s' % (i, ext))
                                    open(p, 'wb').write(r.body())
                                    row = {'path': p, 'src': im['src'][:300], 'alt': im.get('alt', '')}
                                    if im.get('og'):
                                        res['og_image'] = p
                                    res['images'].append(row)
                                except Exception:
                                    continue
                    except Exception as e:
                        res['error'] = '%s: %s %s' % (name, type(e).__name__, str(e)[:160])
                    finally:
                        try:
                            ctx.close()
                        except Exception:
                            pass
                finally:
                    try:
                        br.close()
                    except Exception:
                        pass
    except Exception as e:
        res['error'] = 'browser: %s %s' % (type(e).__name__, str(e)[:160])
    res['secs'] = round(time.monotonic() - t0, 1)
    if res['shots']:
        json.dump(res, open(meta_p, 'w'), ensure_ascii=False)
    return res



# ----------------------------------------------------------------------------------------------- motion v2: real UI parts
# Motion v2 (16 Dec 2026): the site's real UI pieces (logo, primary CTA button, cards, pricing tiers, reviews) as separate
# element screenshots, plus the brand style (page bg/text colours, heading/body font families). The renderer animates each
# piece on its own (assemble / exploded view / cursor tap) instead of zooming one whole-page screenshot.
PARTS_JS = """() => {
  const css = (el) => getComputedStyle(el);
  const clear = (c) => !c || c === 'transparent' || /rgba\\([^)]*,\\s*0(\\.0+)?\\)$/.test(c);
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = css(el);
    return r.width > 8 && r.height > 8 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0.6; };
  const top = (el) => el.getBoundingClientRect().top + window.scrollY;
  const txt = (el) => (el.innerText || '').trim().replace(/\\s+/g, ' ');
  let bg = css(document.body).backgroundColor;
  if (clear(bg)) bg = css(document.documentElement).backgroundColor;
  if (clear(bg)) bg = 'rgb(255, 255, 255)';
  const parts = []; let k = 0;
  const mark = (el, kind, extra) => { const r = el.getBoundingClientRect(); el.setAttribute('data-sp', String(k));
    parts.push(Object.assign({i: k, kind, w: Math.round(r.width), h: Math.round(r.height), top: Math.round(top(el)), text: txt(el).slice(0, 160),
      radius: parseFloat(css(el).borderTopLeftRadius) || 0}, extra || {})); k++; };
  const heads = Array.from(document.querySelectorAll('h1, h2')).filter((h) => vis(h) && txt(h).length > 3);
  const h1 = heads[0];
  const logoOk = (el) => { const r = el.getBoundingClientRect(); return vis(el) && r.top < 200 && r.left < 700 && r.width >= 24 && r.width < 420 && r.height >= 14 && r.height < 160; };
  const home = Array.from(document.querySelectorAll('a[href="/"], a[href="' + location.origin + '"], a[href="' + location.origin + '/"]')).find((el) => {
    const r = el.getBoundingClientRect(); return vis(el) && r.top < 200 && r.width >= 40 && r.width < 420 && r.height >= 16 && r.height < 160 && el.querySelector('img, svg'); });
  const logo = home || Array.from(document.querySelectorAll('header img, header svg, nav img, nav svg, a[href="/"] img, a[href="/"] svg, [class*=logo] img, [class*=logo] svg, img[alt*=logo i]')).find(logoOk)
    || Array.from(document.querySelectorAll('img, svg')).filter(logoOk).sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left)[0];
  if (logo) mark(logo, 'logo');
  const btns = Array.from(document.querySelectorAll('a, button')).filter((el) => { if (!vis(el)) return false;
    const s = css(el), r = el.getBoundingClientRect(), t = txt(el);
    return t.length >= 2 && t.length <= 48 && !clear(s.backgroundColor) && s.backgroundColor !== bg && r.width >= 80 && r.width <= 440 && r.height >= 30 && r.height <= 96 && top(el) < 1500; });
  const VERB = /^(start|get|try|sign ?up|book|shop|buy|order|join|create|explore|subscribe|download|see|reserve|schedule|claim|discover|request|launch|build|find)/i;
  const sat = (c) => { const m = (c || '').match(/\\d+(\\.\\d+)?/g) || []; const [r, g, b] = m.map(Number); return (Math.max(r, g, b) - Math.min(r, g, b)) / 255; };
  const cscore = (el) => (VERB.test(txt(el)) ? 4 : 0) + (top(el) < 900 ? 2 : 0) + (el.tagName === 'BUTTON' || /btn|button|cta/i.test(el.className || '') ? 1 : 0) + sat(css(el).backgroundColor);
  btns.sort((a, b) => cscore(b) - cscore(a) || top(a) - top(b));
  const cta = btns.find((el) => !/log ?in|sign ?in|menu|cookie|accept/i.test(txt(el)) && (VERB.test(txt(el)) || (el.tagName === 'BUTTON' && top(el) < 900)));
  let ctaStyle = null;
  if (cta) { const s = css(cta); ctaStyle = {bg: s.backgroundColor, color: s.color, radius: parseFloat(s.borderTopLeftRadius) || 0, text: txt(cta).slice(0, 48)}; mark(cta, 'cta', ctaStyle); }
  const cands = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.hasAttribute('data-sp') || el.closest('[data-sp]')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 220 || r.width > 780 || r.height < 110 || r.height > 820) continue;
    if (!vis(el)) continue;
    const s = css(el);
    const rad = parseFloat(s.borderTopLeftRadius) || 0;
    const hasBg = !clear(s.backgroundColor) && s.backgroundColor !== bg;
    const hasShadow = s.boxShadow && s.boxShadow !== 'none';
    const hasBorder = parseFloat(s.borderTopWidth) > 0 && !clear(s.borderTopColor);
    const hasImg = !!el.querySelector('img, video, svg, canvas');
    const t = txt(el);
    if (!(rad >= 6 && (hasBg || hasShadow || hasBorder))) continue;
    if (t.length < 14 && !hasImg) continue;
    if (el.querySelector('input, textarea, select, iframe')) continue;
    if (/cookie|consent|newsletter signup|subscribe to/i.test(t.slice(0, 80))) continue;
    const price = /[$\\u20ac\\u00a3]\\s?\\d/.test(t);
    const review = /\\u2605|\\u2b50|5 stars|rated/i.test(t);
    cands.push({el, price, review, score: (hasShadow ? 2 : 0) + (hasBg ? 1 : 0) + (hasBorder ? 1 : 0) + (hasImg ? 1 : 0) + (price ? 2 : 0) + (review ? 1 : 0) + (t.length > 40 ? 1 : 0)});
  }
  cands.sort((a, b) => b.score - a.score || top(a.el) - top(b.el));
  const chosen = [];
  for (const c of cands) {
    if (chosen.some((o) => o.el.contains(c.el) || c.el.contains(o.el))) continue;
    chosen.push(c); if (chosen.length >= 7) break;
  }
  chosen.sort((a, b) => top(a.el) - top(b.el));
  for (const c of chosen) mark(c.el, c.price ? 'price' : c.review ? 'review' : 'card');
  const shots = [];
  for (const im of document.querySelectorAll('img, picture, video')) {
    if (im.closest('[data-sp]') || !vis(im)) continue;
    const r = im.getBoundingClientRect(); const a = r.width / Math.max(1, r.height);
    const hint = ((im.alt || '') + ' ' + (im.className || '') + ' ' + (im.currentSrc || im.src || '')).toLowerCase();
    if (r.width < 300 || r.height < 180 || r.width > 1340 || a < 0.45 || a > 2.6 || top(im) > 9000) continue;
    if (/logo|icon|avatar|favicon|sprite|badge|payment|flag|emoji/.test(hint)) continue;
    const key = (im.currentSrc || im.src || '').split('?')[0];
    if (key && shots.some((s) => s.key === key)) continue;
    shots.push({im, key, area: r.width * r.height});
  }
  shots.sort((a, b) => b.area - a.area);
  const keptShots = [];
  for (const s of shots) { if (keptShots.some((o) => o.contains(s.im) || s.im.contains(o))) continue; keptShots.push(s.im); if (keptShots.length >= 4) break; }
  for (const im of keptShots) mark(im, 'shot', {alt: (im.alt || '').slice(0, 120)});
  const sub = h1 ? (h1.parentElement ? Array.from(h1.parentElement.querySelectorAll('p')).map(txt).find((t) => t.length > 20) : '') : '';
  return {bg, text: css(document.body).color, font_head: h1 ? css(h1).fontFamily : '', weight_head: h1 ? css(h1).fontWeight : '',
          font_body: css(document.body).fontFamily, headline: h1 ? txt(h1).slice(0, 140) : '', subhead: (sub || '').slice(0, 200), cta: ctaStyle, parts};
}"""


HIDE_OVERLAP_JS = r"""(i) => {
  const el = document.querySelector('[data-sp="' + i + '"]'); if (!el) return 0;
  const r = el.getBoundingClientRect(); let n = 0; const seen = new Set();
  if (r.left < -2 || r.right > window.innerWidth + 2) return -1;  // off-screen carousel slide: only a slice would paint
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const tn = w.currentNode; if (!tn.nodeValue || !tn.nodeValue.trim()) continue;
    const pe = tn.parentElement; if (!pe || seen.has(pe) || el.contains(pe) || pe.contains(el)) continue;
    const q = pe.getBoundingClientRect(); if (q.width < 1 || q.height < 1) continue;
    if (q.right <= r.left || q.left >= r.right || q.bottom <= r.top || q.top >= r.bottom) continue;
    if (q.left >= r.left - 2 && q.right <= r.right + 2 && q.top >= r.top - 2 && q.bottom <= r.bottom + 2) continue;  // text inside the element (banner copy) is part of it
    seen.add(pe); pe.setAttribute('data-sp-hid', pe.style.visibility || '_'); pe.style.visibility = 'hidden'; n++;
  }
  return n;
}"""
UNHIDE_JS = r"""() => { document.querySelectorAll('[data-sp-hid]').forEach((e) => { const v = e.getAttribute('data-sp-hid'); e.style.visibility = v === '_' ? '' : v; e.removeAttribute('data-sp-hid'); }); }"""


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _clean_parts(parts):
    """Trim flat empty margins off element shots, drop mis-painted ones (an off-screen carousel slide paints as a tiny
    page in a grey box) and near-duplicates, so the renderer never shows a big blank card or a clipped half-slide."""
    try:
        from PIL import Image, ImageChops
    except Exception:
        return parts
    out, thumbs = [], []
    for p in parts:
        if p.get('kind') in ('logo', 'cta'):
            out.append(p)
            continue
        try:
            with Image.open(p['path']) as im0:
                im = im0.convert('RGB')
            W, H = im.size
            cs = [im.getpixel(xy) for xy in ((0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1))]
            bgc = max(cs, key=lambda c: sum(1 for d in cs if max(abs(c[j] - d[j]) for j in range(3)) <= 10))
            same = sum(1 for d in cs if max(abs(bgc[j] - d[j]) for j in range(3)) <= 10)
            bb = None
            if same >= 2:
                diff = ImageChops.difference(im, Image.new('RGB', im.size, bgc)).convert('L').point(lambda v: 255 if v > 18 else 0)
                bb = diff.getbbox()
                if bb is None:
                    _rm(p['path'])
                    continue
            area = ((bb[2] - bb[0]) * (bb[3] - bb[1]) / float(W * H)) if bb else 1.0
            if p.get('kind') == 'shot' and area < 0.55:
                _rm(p['path'])
                continue
            if bb and area < 0.94:
                pad = int(0.03 * max(W, H))
                bb = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(W, bb[2] + pad), min(H, bb[3] + pad))
                im = im.crop(bb)
                im.save(p['path'])
                sx, sy = (p.get('w') or W) / float(W), (p.get('h') or H) / float(H)
                p = dict(p, w=int(round(im.size[0] * sx)), h=int(round(im.size[1] * sy)))
            th = list(im.resize((12, 12)).convert('L').getdata())
            if any(sum(abs(a - b) for a, b in zip(th, o)) / 144.0 < 6 for o in thumbs):
                _rm(p['path'])
                continue
            thumbs.append(th)
            out.append(p)
        except Exception:
            out.append(p)
    return out


def capture_parts(url, outdir, timeout_s=40):
    """-> {'brand': {...}, 'parts': [{id, kind, path, w, h, text, radius}], 'error'}. Cached as parts.json. Never raises."""
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _capture_parts(url, outdir, timeout_s)
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        return ex.submit(_capture_parts, url, outdir, timeout_s).result(timeout=timeout_s + 60)


def _capture_parts(url, outdir, timeout_s=40):
    os.makedirs(outdir, exist_ok=True)
    meta_p = os.path.join(outdir, 'parts.json')
    if os.path.isfile(meta_p):
        try:
            return json.load(open(meta_p))
        except ValueError:
            pass
    res = {'url': url, 'brand': {}, 'parts': [], 'error': None}
    t0 = time.monotonic()
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        res['error'] = 'playwright unavailable: %s' % type(e).__name__
        return res
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True, args=LAUNCH_ARGS)
            try:
                ctx = br.new_context(**DESKTOP, locale='en-US')
                page = ctx.new_page()
                page.set_default_timeout(15000)
                page.goto(url, wait_until='domcontentloaded', timeout=25000)
                _settle(page)
                page.wait_for_timeout(600)
                info = page.evaluate(PARTS_JS)
                try:  # freeze sliders/transitions so an autoplay carousel is never caught mid-slide
                    page.add_style_tag(content='*,*::before,*::after{transition:none!important;animation-play-state:paused!important;scroll-behavior:auto!important}')
                except Exception:
                    pass
                res['brand'] = {k: info.get(k) for k in ('bg', 'text', 'font_head', 'weight_head', 'font_body', 'headline', 'subhead', 'cta')}
                for p in info.get('parts') or []:
                    if time.monotonic() - t0 > timeout_s:
                        break
                    path = os.path.join(outdir, 'part_%02d_%s.png' % (p['i'], p['kind']))
                    loc = page.locator('[data-sp="%d"]' % p['i']).first
                    hid = 0
                    try:
                        if p['kind'] not in ('logo', 'cta'):
                            loc.scroll_into_view_if_needed(timeout=4000)
                            hid = page.evaluate(HIDE_OVERLAP_JS, p['i'])  # page text laid over the element (e.g. a hero headline over its illustration)
                            page.wait_for_timeout(450)  # let a scroll-triggered slider finish its slide
                        if hid == -1:
                            hid = 0
                            continue
                        loc.screenshot(path=path, type='png', timeout=6000, animations='disabled', omit_background=p['kind'] == 'logo')
                    except Exception:
                        continue
                    finally:
                        if hid and hid > 0:
                            try:
                                page.evaluate(UNHIDE_JS)
                            except Exception:
                                pass
                    if os.path.getsize(path) < 1500:  # blank / failed paint
                        os.remove(path)
                        continue
                    res['parts'].append(dict(p, path=path))
                res['parts'] = _clean_parts(res['parts'])
            finally:
                try:
                    br.close()
                except Exception:
                    pass
    except Exception as e:
        res['error'] = 'parts: %s %s' % (type(e).__name__, str(e)[:160])
    res['secs'] = round(time.monotonic() - t0, 1)
    if res['parts'] or res['brand']:
        json.dump(res, open(meta_p, 'w'), ensure_ascii=False)
    return res

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 3 and sys.argv[3] == 'parts':
        print(json.dumps(capture_parts(sys.argv[1], sys.argv[2]), indent=1, ensure_ascii=False))
    else:
        print(json.dumps(capture(sys.argv[1], sys.argv[2]), indent=1, ensure_ascii=False))
