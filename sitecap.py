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


if __name__ == '__main__':
    import sys
    print(json.dumps(capture(sys.argv[1], sys.argv[2]), indent=1, ensure_ascii=False))
