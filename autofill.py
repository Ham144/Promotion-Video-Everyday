"""Autofill reuse: imports the EXISTING IG (Apify) + website autofill functions from rachel-config-bot.py (read-only),
cached per URL for N days in SQLite. The config bot file is never modified."""
import asyncio, html, importlib.util, json, os, re, time, unicodedata
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
import core
import brandbrief

_SKIP_ASSET = re.compile(r'(?:logo|favicon|sprite|badge|icon|placeholder|qr[-_ ]?code|payment|'
                         r'\bsale\b|\bpromo\b|\bdiscount\b|\boff\b|repost|giveaway|'
                         r'road[-_ ]?to[-_ ]?\d|save[-_ ]?up[-_ ]?to|ig[-_ +]?post)', re.I)
_PHOTO_ASSET = re.compile(r'(?:product|produk|lookbook|model|collection|koleksi|hero|campaign|'
                          r'studio|clinic|klinik|room|ruang|service|layanan|gallery|galeri)', re.I)

_BOT = None

def _bot():
    global _BOT
    if _BOT is None:
        path = os.environ.get('RACHEL_CONFIG_BOT', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'rachel-config-bot.py'))
        spec = importlib.util.spec_from_file_location('rachel_cfg_bot_ro', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        async def _cfg():  # autofill LLM call needs only the webhook key; never touch the config bot's DB from here
            return {'security': {'webhook_api_key': core.proxy_key()}}
        mod.get_config = _cfg
        mod._af_ig_apify = _ig_apify_rich   # same request/output as the bot's, but keeps the raw item for the brand brief
        _BOT = mod
    return _BOT

class AutofillError(Exception):
    pass

_IG_RAW = {}   # handle -> raw Apify profile item (this process only; used right after the scrape)

async def _ig_apify_rich(handle, token):
    """Copy of rachel-config-bot._af_ig_apify (same actor, input, errors and return shape) that also keeps the raw item
    so the brand brief can use likes, dates, pinned flags and carousel images. The config bot file is not modified."""
    import aiohttp
    bot = _BOT
    url = 'https://api.apify.com/v2/acts/apify~instagram-profile-scraper/run-sync-get-dataset-items?timeout=%d' % (bot._AF_IG_TIMEOUT + 25)
    st, d, last = None, None, None
    for attempt in (1, 2):   # one retry: Apify run-sync sometimes drops the connection / times out on a cold actor start
        try:
            async with aiohttp.ClientSession() as sess:
                async with sess.post(url, json={'usernames': [handle], 'includeAboutSection': False},
                                     headers={'Authorization': 'Bearer ' + token},
                                     timeout=aiohttp.ClientTimeout(total=bot._AF_IG_TIMEOUT + 30)) as resp:
                    st = resp.status
                    d = await resp.json(content_type=None)
            if st in (408, 500, 502, 503, 504) and attempt == 1:
                last = 'status %s' % st
                continue
            break
        except Exception as e:
            last = type(e).__name__ + (': ' + str(e)[:120] if str(e) else '')
            core.log('ig:' + handle, 'apify attempt %d failed: %s' % (attempt, last), 'warn')
            if attempt == 2:
                if isinstance(e, asyncio.TimeoutError):
                    raise bot._AFError('pembaca Instagram (Apify) waktu habis, coba lagi sebentar lagi')
                raise bot._AFError('pembaca Instagram (Apify) tidak bisa dihubungi')
            await asyncio.sleep(3)
    if st == 408:
        raise bot._AFError('pembaca Instagram (Apify) waktu habis, coba lagi sebentar lagi')
    if st in (401, 403):
        raise bot._AFError('token Apify tidak valid atau kuota habis')
    if st >= 400 or not isinstance(d, list):
        raise bot._AFError('pembaca Instagram (Apify) gagal (status %s)' % st)
    it = next((x for x in d if isinstance(x, dict)), None)
    if not it or it.get('error') or not (it.get('username') or it.get('fullName') or it.get('biography')):
        raise bot._AFError('akun Instagram @%s tidak ditemukan' % handle)
    if it.get('private'):
        raise bot._AFError('akun Instagram @%s privat, jadi isinya tidak bisa dibaca. Buat akun publik/bisnis dulu atau isi manual' % handle)
    _IG_RAW[(it.get('username') or handle).lower()] = it
    posts = []
    for p in (it.get('latestPosts') or [])[:12]:
        if isinstance(p, dict):
            posts.append({'caption': (p.get('caption') or '')[:1200], 'hashtags': [str(h) for h in (p.get('hashtags') or [])][:15],
                          'image': p.get('displayUrl') or '', 'alt': p.get('alt') or '', 'url': p.get('url') or '', 'type': p.get('type') or ''})
    links = [bot._af_unshim(it.get('externalUrl') or '')] + [bot._af_unshim((x or {}).get('url') or '') for x in (it.get('externalUrls') or []) if isinstance(x, dict)]
    ba = it.get('businessAddress') or {}
    addr = ''
    if isinstance(ba, dict):
        addr = ', '.join(str(ba.get(k)) for k in ('street_address', 'city_name', 'region_name') if ba.get(k))
    return {'source': 'apify', 'handle': (it.get('username') or handle).lower(), 'full_name': it.get('fullName') or '', 'bio': it.get('biography') or '',
            'category': it.get('businessCategoryName') or '', 'followers': it.get('followersCount'), 'posts_count': it.get('postsCount'),
            'links': [l for l in dict.fromkeys(links) if l], 'profile_pic': it.get('profilePicUrlHD') or it.get('profilePicUrl') or '',
            'posts': posts, 'highlights': [], 'address': addr,
            'phone': str(it.get('businessPhoneNumber') or it.get('contactPhoneNumber') or ''), 'email': str(it.get('businessEmail') or it.get('publicEmail') or '')}


async def _brief_llm(system, user, max_tokens=1400):
    """One JSON call through the same autofill proxy (budget-capped); -> (dict, usage)."""
    import aiohttp
    bot = _bot()
    key = core.proxy_key()
    if len(key or '') < 16:
        raise RuntimeError('proxy key missing')
    d = None
    for attempt in (1, 2):
        try:
            async with aiohttp.ClientSession() as sess:
                async with sess.post(bot._AF_LLM_WEBHOOK, json={'system': system, 'user': user, 'max_tokens': max_tokens},
                                     headers={'x-rachel-key': key, 'User-Agent': bot._TEST_UA}, timeout=aiohttp.ClientTimeout(total=100)) as resp:
                    d = await resp.json(content_type=None)
            if isinstance(d, dict) and d.get('ok') and d.get('content'):
                break
        except Exception as e:
            if attempt == 2:
                raise RuntimeError('brief llm %s' % type(e).__name__)
    if not isinstance(d, dict) or not d.get('ok') or not d.get('content'):
        raise RuntimeError('brief llm unavailable: ' + str((d or {}).get('error') or (d or {}).get('status') or '?')[:120])
    s = re.sub(r'^```(?:json)?|```$', '', d['content'].strip(), flags=re.M).strip()
    m = re.search(r'\{.*\}', s, re.S)
    out = json.loads(m.group(0) if m else s)
    u = d.get('usage') or {}
    return (out if isinstance(out, dict) else {}), {'prompt_tokens': u.get('prompt_tokens'), 'completion_tokens': u.get('completion_tokens'), 'cost_usd': u.get('cost')}


def _brand_words(item):
    return set(re.findall(r'[a-z0-9]+', brandbrief.norm('%s %s' % (item.get('username') or '', item.get('fullName') or ''))))


async def build_brand_brief(item, ex, key, llm=None):
    """Raw IG item (+ link-in-bio text in ex) -> (brief dict, posts, usage). Facts are validated against the source."""
    import datetime
    posts = brandbrief.posts_from_apify(item)
    offers = brandbrief.extract_offers(posts, datetime.date.today())
    links = [x for x in [item.get('externalUrl')] if x]
    channels = brandbrief.cta_channels(item.get('biography') or '', posts, links, str(item.get('businessPhoneNumber') or ''))
    tone = brandbrief.tone_profile(posts, _brand_words(item))
    link_text = '\n'.join(s.get('text', '') for s in ex.get('subtexts', []) if str(s.get('title', '')).startswith('Link di bio'))
    user = brandbrief.llm_payload(item, posts, offers, channels, tone, link_text)
    raw, usage = await (llm or _brief_llm)(brandbrief.BRIEF_SYS, user)
    source = '\n'.join([json.dumps(item.get('businessAddress') or {}, ensure_ascii=False), item.get('fullName') or '', item.get('biography') or '',
                        item.get('businessCategoryName') or '', str(item.get('followersCount') or ''), ' '.join(links), link_text]
                       + [p['caption'] for p in posts])
    b = brandbrief.validate_brief(raw, source, offers, channels)
    b['hashtags'] = tone.get('top_hashtags', [])[:6]
    b['detected'] = {'offers': offers[:12], 'channels': channels, 'tone': tone}
    b['followers'] = item.get('followersCount')
    return b, posts, usage


async def select_ig_photos(posts, bdir, brief, max_keep=10, max_try=16):
    """Download IG post photos (carousel children too), score quality/relevance, skip text-heavy & memes -> ranked list."""
    import motion
    terms = brandbrief.product_terms(brief)
    cands = brandbrief.photo_candidates(posts, limit=40)
    picked, signatures, tried = [], [], 0
    for i, c in enumerate(cands):
        if tried >= max_try:
            break
        try:
            p = await asyncio.to_thread(_download, c['url'], os.path.join(bdir, 'ig%02d.jpg' % i))
            tried += 1
            sig = _photo_signature(p)
            if any((sig ^ old).bit_count() <= 4 for old in signatures):
                continue
            signatures.append(sig)
            words = await asyncio.to_thread(motion._ocr_words, p)
            q = brandbrief.image_quality(p, words)
            sc = brandbrief.photo_score(c, q, terms)
            picked.append({'path': p, 'url': c['url'], 'label': c['label'], 'score': sc, 'q': q, 'post': c['post']})
        except Exception:
            continue
    picked.sort(key=lambda r: -r['score'])
    good = [r for r in picked if not r['q']['meme'] and r['score'] > 0][:max_keep]
    if len(good) < 4:  # rank, don't starve: top up with the best remaining (non-meme first)
        rest = sorted([r for r in picked if r not in good], key=lambda r: (r['q']['meme'], -r['score']))
        good += rest[:4 - len(good)]
    return good, picked

def _download(url, dest, max_bytes=8 * 1024 * 1024):
    import urllib.request
    from PIL import Image
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (rachel-shop)'})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError('too big')
    import io
    im = Image.open(io.BytesIO(data)).convert('RGB')
    if min(im.size) < 240:
        raise ValueError('too small')
    im.thumbnail((1600, 1600))
    im.save(dest, 'JPEG', quality=90)
    return dest


def rank_image_candidates(items):
    """Prefer content photos over navigation artwork without guessing business facts."""
    ranked = []
    for i, item in enumerate(items):
        label = str(item.get('label') or '')
        url = str(item.get('url') or '')
        combined = unicodedata.normalize('NFKC', html.unescape(label + ' ' + url))
        if _SKIP_ASSET.search(combined):
            continue
        score = (3 if _PHOTO_ASSET.search(combined) else 0)
        score += (1 if re.search(r'\.(?:jpe?g|webp)(?:[?#]|$)', url, re.I) else 0)
        score += (1 if item.get('kind') == 'utama' else 0)
        score -= (3 if len(label) > 70 else 0)  # social captions are weak photo descriptions
        score -= i / 100  # preserve page order for ties
        ranked.append((score, i, item))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    return [item for _, _, item in ranked]


def _photo_signature(path):
    from PIL import Image, ImageStat
    with Image.open(path) as im:
        w, h = im.size
        if w / h < 0.3 or w / h > 4:
            raise ValueError('extreme aspect ratio')
        grey = im.convert('L')
        if ImageStat.Stat(grey).stddev[0] < 11:
            raise ValueError('blank or near-uniform image')
        pixels = list(grey.resize((9, 8)).getdata())
        bits = sum((1 << (y * 8 + x)) for y in range(8) for x in range(8)
                   if pixels[y * 9 + x] > pixels[y * 9 + x + 1])
        return bits


def _extra_media_images(page_url, page_html):
    """Collect lazy-loaded photos and video posters missed by the older HTML parser."""
    found = []

    class MediaParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            label = (a.get('alt') or a.get('title') or ('Video poster' if tag == 'video' else '')).strip()[:120]
            urls = []
            if tag == 'img':
                urls += [a.get(k) for k in ('data-src', 'data-lazy-src', 'data-original')]
            plain_src = urlsplit(urljoin(page_url, a.get('src') or '')).path
            if tag in ('img', 'source') and a.get('srcset') and not re.search(r'\.(?:png|jpe?g|webp)$', plain_src, re.I):
                options = [part.strip().split()[0] for part in a['srcset'].split(',') if part.strip()]
                if options:
                    urls.append(options[-1])
            if tag == 'video':
                urls.append(a.get('poster'))
            for raw in urls:
                if not raw:
                    continue
                url = urljoin(page_url, raw)
                parsed = urlsplit(url)
                if parsed.scheme in ('http', 'https') and re.search(r'\.(?:png|jpe?g|webp)$', parsed.path, re.I):
                    found.append({'url': url, 'label': label or os.path.basename(parsed.path), 'kind': 'gambar'})

    parser = MediaParser()
    parser.feed(page_html)
    unique = {row['url']: row for row in found}
    return list(unique.values())[:24]

def detect_source_language(text):
    """Conservative ID/EN choice from visible source text, not from the translated profile."""
    words = re.findall(r'[a-zA-Z]+', str(text or '').lower()[:16000])
    en = {'the', 'and', 'your', 'with', 'our', 'for', 'you', 'from', 'shop', 'about', 'discover', 'products', 'services'}
    id_ = {'dan', 'yang', 'untuk', 'dengan', 'kami', 'anda', 'dari', 'produk', 'tentang', 'beli', 'layanan', 'kamu'}
    en_score = sum(w in en for w in words)
    id_score = sum(w in id_ for w in words)
    return 'en' if en_score >= 8 and en_score > id_score * 1.5 else 'id'


# 27 Nov 2026: v4 = profiles grounded in the site's CURRENT content (ground_profile); older cached profiles are re-scraped.
AF_VERSION = 5
_PHONE = re.compile(r'\+?\d[\d\s().-]{7,}\d')


def _norm_phone(x):
    d = re.sub(r'\D', '', x)
    return d[2:] if d.startswith('62') else d.lstrip('0')


def ground_profile(fields, ex):
    """Drop profile data the site does not currently show: phone/WhatsApp numbers that are not on the scraped pages
    (stale or invented) and Rupiah amounts when the site has no Rupiah prices (e.g. "Rp4.99" for a $4.99 site)."""
    txt = ' '.join([str(ex.get('alltext') or ''), str(ex.get('text') or '')] + [json.dumps(a, ensure_ascii=False) if not isinstance(a, str) else a for a in (ex.get('anchors') or [])])
    site_phones = {_norm_phone(m.group(0)) for m in _PHONE.finditer(txt)} | {_norm_phone(m) for m in re.findall(r'wa\.me/(\d+)', txt)}
    site_rp = bool(re.search(r'\b(Rp|IDR)\s?\d', txt, re.I))
    out = dict(fields)
    for k, v in fields.items():
        if not isinstance(v, str) or not v:
            continue
        nv = v
        for m in _PHONE.finditer(v):
            if _norm_phone(m.group(0)) not in site_phones:
                nv = nv.replace(m.group(0), '')
        if not site_rp:
            nv = re.sub(r'\b(?:Rp|IDR)\s?(?=\d)', '$', nv, flags=re.I)
        nv = re.sub(r'\s*\b(?:Rp|IDR)\s*(?:\.{2,}|…)', '', nv, flags=re.I)
        nv = re.sub(r'\s{2,}', ' ', nv).strip(' ,;:-')
        if k == 'cta_contact' and not re.search(r'\d|@|\.\w{2,}', nv):
            nv = ''  # only "Order via WhatsApp" left: no real contact
        out[k] = nv
    u = str(ex.get('url') or '')
    if u and not ex.get('ig') and not u.startswith('@') and 'instagram.com' not in u:
        # website source: the CTA is the website; a (verified) chat/phone line is kept only as a secondary contact
        dom = re.sub(r'^(https?://)?(www\.)?', '', u).split('/')[0].lower()
        if out.get('cta_contact') and dom not in out['cta_contact'].lower():
            out['contact_other'] = out['cta_contact']
        out['cta_contact'] = dom
    return out


async def collect(url, sem=asyncio.Semaphore(1)):
    """-> dict(profile, images[local paths], source, usage, cached)"""
    key = core.source_key(url)
    ttl = core.cfg()['autofill_cache_days'] * 86400
    row = core.db().execute('SELECT data, created_at FROM autofill_cache WHERE source_key=?', (key,)).fetchone()
    if row and core.now() - row['created_at'] < ttl:
        d = json.loads(row['data'])
        ver = d.get('asset_selection_version') or 0
        if ver >= AF_VERSION and all(os.path.isfile(p) for p in d.get('images', [])):
            d['cached'] = True
            return d
    async with sem:
        bot = _bot()
        ig = bot._af_ig_handle(url) if bot._af_is_ig_input(url) else None
        if bot._af_is_ig_input(url) and not ig:
            raise AutofillError('Username/link Instagram tidak valid. Contoh: @namatoko')
        t0 = time.monotonic()
        try:
            if ig:
                ex, _ = await bot._af_ig_collect(ig)
            else:
                bot._af_check_url(url)
                final_url, html = await bot._af_fetch(url)
                home = bot._af_extract(final_url, html)
                home['images'] = _extra_media_images(final_url, html) + home['images']
                pages = bot._af_pick_pages(final_url, home.get('anchors', []))
                subs = []
                if pages:
                    res = await asyncio.gather(*[bot._af_fetch_soft(u) for u in pages])
                    subs = [bot._af_extract(u2, h2) for x in res if x for (u2, h2) in [x] if bot._af_same_site(u2, final_url)]
                    for sub, fetched in zip(subs, [x for x in res if x and bot._af_same_site(x[0], final_url)]):
                        sub['images'] = _extra_media_images(fetched[0], fetched[1]) + sub['images']
                ex = bot._af_merge(home, subs)
        except bot._AFError as e:
            raise AutofillError(str(e))
        heur = bot._af_heuristic(ex)
        fields, sug, usage, source = {}, {}, None, 'heuristic'
        try:
            llm, usage = await bot._af_llm(ex)
            fields, sug = bot._af_validate(llm, ex)
            source = 'llm'
        except Exception as e:
            core.log(key, 'autofill llm fallback: %s' % str(e)[:160], 'warn')
        for k, v in heur.items():
            if v and not fields.get(k):
                fields[k] = v
        if ex.get('ig'):
            fields['handle'] = '@' + ex['ig']['handle']
        if usage and usage.get('cost_usd'):
            core.add_spend('preview', key, 'autofill', usage['cost_usd'])
        if not fields.get('business_name') and not fields.get('products_services'):
            raise AutofillError('Info bisnis tidak terbaca dari alamat itu. Coba alamat lain (IG bisnis publik atau website).')
        # download brand photos now (IG CDN links expire)
        bdir = os.path.join(core.FILES_DIR, 'brand', re.sub(r'[^a-z0-9]+', '_', key)[:60])
        os.makedirs(bdir, exist_ok=True)
        imgs, image_sources, signatures = [], [], []
        brief, photo_log = None, None
        item = _IG_RAW.pop((ex.get('ig') or {}).get('handle', ''), None) if ex.get('ig') else None
        if item and (core.cfg().get('brand_brief') or {}).get('enabled', True):
            try:
                brief, posts, busage = await build_brand_brief(item, ex, key)
                if busage and busage.get('cost_usd'):
                    core.add_spend('preview', key, 'brand_brief', busage['cost_usd'])
                good, photo_log = await select_ig_photos(posts, bdir, brief)
                for r in good:
                    imgs.append(r['path'])
                    signatures.append(_photo_signature(r['path']))
                    image_sources.append({'path': r['path'], 'url': r['url'], 'label': r['label'], 'score': r['score']})
                fields['brand_brief_text'] = brandbrief.brief_text(brief, fields.get('handle', ''), len(posts))
            except Exception as e:
                core.log(key, 'brand brief fallback: %r' % e, 'warn')
                brief = None
        cands = rank_image_candidates(ex.get('images', [])) if len(imgs) < 4 else []
        for i, im in enumerate(cands[:20]):
            try:
                p = await asyncio.to_thread(_download, im['url'], os.path.join(bdir, 'img%02d.jpg' % i))
                sig = _photo_signature(p)
                if any((sig ^ old).bit_count() <= 4 for old in signatures):
                    continue
                signatures.append(sig)
                imgs.append(p)
                image_sources.append({'path': p, 'url': im['url'], 'label': im.get('label', '')})
            except Exception:
                continue
            if len(imgs) >= 10:
                break
        captions = []
        for s in ex.get('subtexts', [])[:1]:
            captions = [c.strip() for c in s.get('text', '').split('\n---\n') if c.strip()][:6]
        fields = ground_profile(fields, ex)
        fields['source_language'] = detect_source_language(ex.get('alltext') or ex.get('text') or '')  # info only
        fields['content_language'] = 'en'  # 27 Nov 2026 (owner): English-only output, whatever the site language
        d = {'profile': fields, 'suggestions': sug, 'images': imgs, 'image_sources': image_sources, 'brand_brief': brief,
             'photo_log': [{k: r[k] for k in ('path', 'score', 'q', 'post')} for r in (photo_log or [])][:20],
             'asset_selection_version': AF_VERSION, 'source': source, 'source_url': ex.get('url') or url,
             'colors': ex.get('colors') or [], 'sample_captions': captions, 'usage': usage, 'secs': round(time.monotonic() - t0, 1),
             'source_text': str(ex.get('alltext') or ex.get('text') or '')[:6000]}  # v2 context map grounding (11 Dec 2026)
        core.db().execute('INSERT OR REPLACE INTO autofill_cache(source_key,data,created_at) VALUES(?,?,?)', (key, json.dumps(d, ensure_ascii=False), core.now()))
        d['cached'] = False
        return d
