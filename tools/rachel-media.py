"""Rachel media helper: builds PDFs and attaches Remotion-rendered 9:16 shorts.

The legacy attach-video endpoint remains for existing n8n executions. This
service listens on the Docker gateway, not the public internet.
"""
import asyncio, json, os, re, subprocess, tempfile, importlib.util, hmac, glob, hashlib, struct, shutil
from aiohttp import web
import aiohttp
import asyncpg
from PIL import Image

_BOT_PATH = os.environ.get('RACHEL_CONFIG_BOT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rachel-config-bot.py')
if not os.path.isfile(_BOT_PATH):
    _BOT_PATH = '/home/ubuntu/rachel-shop/tools/rachel-config-bot.py'
spec = importlib.util.spec_from_file_location('bot', _BOT_PATH)
bot = importlib.util.module_from_spec(spec); spec.loader.exec_module(bot)
ASSETS = '/home/ubuntu/rachel-web/assets'
EDGE_TTS = '/home/ubuntu/rachel-tts-venv/bin/edge-tts'
MUSIC_DIR = '/home/ubuntu/rachel-music'
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
RENDERER_DIR = '/home/ubuntu/pethalvoid/renderer.pethalvoid.com'
HOST = os.environ.get('RACHEL_MEDIA_HOST', '172.18.0.1')
PORT = int(os.environ.get('RACHEL_MEDIA_PORT', '8095'))
SAFE = re.compile(r'^/assets/(pkg-[\w.-]+\.(?:jpg|jpeg|png|webp|mp4))$')
# ElevenLabs voices (eleven_multilingual_v2). Stock = native-Indonesian voices from the
# ElevenLabs Voice Library, usable by ID on the current plan. The owner's cloned voice
# is ONLY used when explicitly chosen ('owner_custom'); it is never a default.
VOICE_PRESETS = {
    'maya':     {'id': 'U3dExJoUNcmTY5H6GMuG', 'label': 'Perempuan hangat & lembut (Maya)'},
    'honeypie': {'id': '3AwU3nHsI4YWeBJbz6yn', 'label': 'Perempuan ceria / muda (Honeypie)'},
    'arunika':  {'id': 'o5s6XRBkPSTD4syv6mZg', 'label': 'Perempuan profesional, gaya TV (Arunika)'},
    'citra':    {'id': 'RbNgJzKAV7jpYJNtCBpj', 'label': 'Perempuan muda, bercerita (Citra)'},
    'bian':     {'id': '1k39YpzqXZn52BgyLyGO', 'label': 'Laki-laki tenang (Bian)'},
    'bram':     {'id': 'X8n8hOy3e8VLQnHTUcc5', 'label': 'Laki-laki hangat (Bram)'},
    'pratama':  {'id': 'q8qwd1jY2jS3AWOBeq25', 'label': 'Laki-laki energik / muda (Pratama)'},
    'owner_custom': {'id': '9LuPK41z9b0j4VQakTKa', 'label': 'Suara pemilik (custom)'},
}
VOICE_DEFAULT = 'arunika'          # neutral fallback when the business gives no signal
VOICE_AUTO_ALIASES = {'', 'auto', 'yafizham', 'account_default'}   # legacy values = old forced default -> auto

def _auto_voice(profile):
    """Pick a stock voice that fits the business vibe (industry/audience/voice/character)."""
    p = profile if isinstance(profile, dict) else {}
    blob = ' '.join(str(p.get(k) or '') for k in ('industry', 'target_audience', 'brand_voice', 'usp', 'products_services', 'business_name')).lower()
    ch = str(p.get('recurring_character') or '').lower()
    has = lambda pat, txt=blob: re.search(pat, txt) is not None
    if ch:
        if has(r'\b(pria|laki|cowok|bapak|pak|mas|om|male|man|guy)\b', ch) and not has(r'\b(wanita|perempuan|cewek|ibu|mbak|hijab|female|woman|girl)\b', ch):
            return 'bram'
    if has(r'otomotif|bengkel|motor|mobil|gym|fitness|olahraga|sport|futsal|game|gaming|esport|barbershop|pangkas'):
        return 'pratama'
    if has(r'wedding|pernikahan|pengantin|kebaya|bridal|kecantikan|beauty|skincare|kosmetik|salon|\bspa\b|makeup|make up|\bmua\b|hijab|gamis|busana muslim|florist|bunga|bayi|baby|ibu hamil|parenting|perhiasan|jewel'):
        return 'maya'
    if has(r'anak|kids|mainan|toy|remaja|gen ?z|kekinian|viral|snack|camilan|boba|minuman|dessert|kue|cake|bakery|roti|es krim|kafe|cafe|coffee|kopi|fashion|thrift'):
        return 'honeypie'
    if has(r'properti|property|keuangan|finance|asuransi|hukum|legal|notaris|konsultan|consult|akuntan|pajak|b2b|kontraktor|konstruksi|industri|teknologi|software|it service|logistik|ekspedisi'):
        return 'bian'
    if has(r'klinik|kesehatan|dokter|apotek|pendidikan|kursus|\bles\b|sekolah|bimbel|edukasi|travel|umroh|hotel'):
        return 'arunika'
    if has(r'santai|akrab|ceria|fun|jenaka|playful|seru'):
        return 'citra'
    return VOICE_DEFAULT

def resolve_voice(profile, tts):
    """-> (key, voice_id, label, auto?)"""
    key = str((tts or {}).get('voice') or '').strip().lower()
    auto = key in VOICE_AUTO_ALIASES
    if auto:
        key = _auto_voice(profile)
    if key not in VOICE_PRESETS:
        raise ValueError('Pilihan suara voice-over tidak dikenal: ' + key[:40])
    v = VOICE_PRESETS[key]
    return key, v['id'], v['label'], auto

def _local(url):
    m = SAFE.match(str(url or ''))
    if not m: return None
    p = os.path.join(ASSETS, m.group(1))
    return p if os.path.isfile(p) else None

def build_pdf(images, out):
    pages = [Image.open(p).convert('RGB') for p in images]
    pages[0].save(out, 'PDF', resolution=150, save_all=True, append_images=pages[1:])

def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=width,height:format=duration', '-of', 'json', path], capture_output=True, text=True)
    j = json.loads(r.stdout or '{}'); s = (j.get('streams') or [{}])[0]
    return {'width': s.get('width'), 'height': s.get('height'), 'duration': round(float((j.get('format') or {}).get('duration') or 0), 2)}

def _audio_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'default=noprint_wrappers=1:nokey=1', path], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())

def _speech_text(slide):
    # Match the spoken copy to the visual scene. Never read the URL/phone aloud
    # merely because the CTA contact appears below the final sentence.
    if slide['type'] == 'hook':
        return str(slide.get('heading') or '').strip()
    return str(slide.get('body') or '').split('\n', 1)[0].strip()

def _voice_name(profile, tts):
    if tts.get('voice'):
        return str(tts['voice'])
    character = str(profile.get('recurring_character') or '').lower()
    male = re.search(r'\b(pria|laki|cowok|bapak|pak|mas|om|male|man|guy)\b', character)
    female = re.search(r'\b(wanita|perempuan|cewek|ibu|bu|mbak|hijab|female|woman|girl)\b', character)
    return 'id-ID-ArdiNeural' if male and not female else 'id-ID-GadisNeural'

def _prepare_voice(slides, profile, tts, workdir):
    provider = str(tts.get('provider') or 'elevenlabs').lower()
    if provider == 'none' or str(tts.get('voice') or '').lower() == 'none':
        return []
    if provider not in ('none', 'elevenlabs'):
        raise ValueError('TTS provider tidak didukung: ' + provider)
    voice = _voice_name(profile, tts)
    rate = str(tts.get('rate') or '+5%')
    if not re.fullmatch(r'[+-]\d{1,2}%', rate):
        rate = '+5%'
    language = 'english' if str(tts.get('language') or '').lower().startswith('en') else 'indonesia'
    node_bin = shutil.which('node') or '/usr/bin/node'
    voice_key, voice_id, voice_label, voice_auto = resolve_voice(profile, tts)
    print('render-short voice', voice_key, 'auto' if voice_auto else 'chosen', flush=True)
    node_script = ("const {synthesizeToFile}=require('./lib/elevenlabs'); "
                   "synthesizeToFile(process.argv[1],process.argv[2],{language:process.argv[3],voiceId:process.argv[4]})"
                   ".then(x=>process.stdout.write(JSON.stringify(x)))"
                   ".catch(e=>{console.error(e.message);process.exit(1)});")
    child_env = os.environ.copy()
    dotenv = os.path.join(RENDERER_DIR, '.env')
    if os.path.isfile(dotenv):
        with open(dotenv, encoding='utf-8') as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, _, value = line.partition('=')
                if key in ('API_KEY_ELEVENLABS', 'ELEVENLABS_API_KEY', 'ELEVENLABS_VOICE_ID_ID',
                           'ELEVENLABS_VOICE_ID_EN', 'ELEVENLABS_MODEL_ID', 'ELEVENLABS_MODEL_ID_ID',
                           'ELEVENLABS_MODEL_ID_EN'):
                    child_env.setdefault(key, value.strip().strip('"\\'''))
    clips = []
    for i, slide in enumerate(slides):
        spoken = _speech_text(slide)
        if not spoken:
            continue
        path = os.path.join(workdir, f'voice-{i}.mp3')
        r = subprocess.run([node_bin, '-e', node_script, spoken, path, language, voice_id], cwd=RENDERER_DIR,
                           env=child_env, capture_output=True, text=True, timeout=120)
        if r.returncode or not os.path.isfile(path):
            raise RuntimeError('TTS gagal pada adegan %d: %s' % (i + 1, (r.stderr or 'no output')[-160:]))
        clips.append((i, path, _audio_duration(path)))
    if not clips:
        raise RuntimeError('Tidak ada teks voice-over yang dapat dibacakan')
    return clips

def _voice_envelope(path):
    decoded = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', '8000',
                              '-f', 's16le', 'pipe:1'], capture_output=True, timeout=30, check=True).stdout
    samples = [abs(x) for (x,) in struct.iter_unpack('<h', decoded)]
    levels = [sum(samples[i:i + 800]) / max(1, len(samples[i:i + 800]))
              for i in range(0, len(samples), 800)]
    peak = max(levels or [1])
    return [round(min(1, level / peak), 2) for level in levels]

def _pick_music(pkg):
    mood = {'tips': 'warm', 'bts': 'warm', 'showcase': 'upbeat', 'problem': 'warm'}.get(pkg.get('series'), 'warm')
    files = sorted(glob.glob(os.path.join(MUSIC_DIR, mood, '*.mp3')))
    if not files:
        raise RuntimeError('Pustaka musik Rachel kosong untuk mood ' + mood)
    # Keep the mood stable, but vary the soundtrack between generated packages.
    # The package id makes repeated renders of the same package reproducible.
    seed_material = f"{pkg.get('topic') or ''}|package:{pkg.get('id') or pkg.get('package_id') or ''}"
    seed = int.from_bytes(hashlib.sha256(seed_material.encode()).digest()[:4], 'big')
    return files[seed % len(files)]

def _mix_short_audio(video, out, clips, music, seconds, scene_frames):
    args = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', video]
    filters, voices = [], []
    for n, (slide_index, path, _) in enumerate(clips, 1):
        args += ['-i', path]
        delay = int(((sum(scene_frames[:slide_index]) - slide_index * 12) / 30 + 0.12) * 1000)
        filters.append(f'[{n}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={delay}|{delay},volume=1.15[v{n}]')
        voices.append(f'[v{n}]')
    audio_parts = []
    if voices:
        filters.append(''.join(voices) + f'amix=inputs={len(voices)}:normalize=0:duration=longest,apad=whole_dur={seconds:.3f}[vo]')
        audio_parts.append('[vo]')
    if music:
        idx = len(clips) + 1
        args += ['-stream_loop', '-1', '-i', music]
        filters.append(f'[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,atrim=0:{seconds:.3f},volume={0.38 if voices else 0.9},afade=t=in:d=0.4,afade=t=out:st={max(0, seconds-1):.3f}:d=1[m]')
        audio_parts.append('[m]')
    if not audio_parts:
        raise RuntimeError('Tidak ada voice-over atau musik untuk di-mix')
    filters.append(''.join(audio_parts) + f'amix=inputs={len(audio_parts)}:normalize=0:duration=longest,atrim=0:{seconds:.3f},loudnorm=I=-16:TP=-1.5:LRA=11[aout]')
    args += ['-filter_complex', ';'.join(filters), '-map', '0:v:0', '-map', '[aout]',
             '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '44100', '-movflags', '+faststart', out]
    r = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError('Audio mix gagal: ' + r.stderr[-250:])

async def render(req):
    conn = await asyncpg.connect(**bot._get_db())
    try:
        cfgv = await conn.fetchval("SELECT value FROM rachel.rachel_config WHERE key='active'")
        cfg = json.loads(cfgv) if isinstance(cfgv, str) else (cfgv or {})
        exp = str((cfg.get('security') or {}).get('webhook_api_key') or '')
        got = req.headers.get('X-Rachel-Key', '')
        if len(exp) < 16 or not hmac.compare_digest(got, exp):
            return web.json_response({'ok': False, 'error': 'unauthorized'}, status=401)
        try:
            data = await req.json(); pid = int(data.get('package_id'))
        except Exception:
            return web.json_response({'ok': False, 'error': 'package_id required'}, status=400)
        want_pdf = bool(data.get('pdf'))
        row = await conn.fetchrow('SELECT package FROM rachel.rachel_packages WHERE id=$1', pid)
        if not row:
            return web.json_response({'ok': False, 'error': 'package not found'}, status=404)
        pkg = json.loads(row['package']) if isinstance(row['package'], str) else dict(row['package'])
        slides = pkg.get('slides') or []
        imgs, texts = [], []
        for s in slides:
            p = _local(s.get('image_url'))
            if p: imgs.append(p); texts.append(s.get('heading') or '')
        if not imgs and _local(pkg.get('image_url')):
            imgs = [_local(pkg['image_url'])]; texts = [pkg.get('topic') or pkg.get('thesis') or '']
        if want_pdf and not imgs:
            return web.json_response({'ok': False, 'error': 'no source images'}, status=422)
        base = ('pkg-%d-' % pid + re.sub(r'-slide-\d+\.\w+$', '', os.path.basename(imgs[0]))[4:]) if imgs else 'pkg-%d' % pid
        media, errors = dict(pkg.get('media_outputs') or {}), []
        loop = asyncio.get_running_loop()
        if want_pdf:
            if len(imgs) >= 2:
                out = os.path.join(ASSETS, base + '-carousel.pdf')
                await loop.run_in_executor(None, build_pdf, imgs, out)
                media['pdf_url'] = '/assets/' + os.path.basename(out); media['pdf_pages'] = len(imgs)
            else:
                errors.append('pdf needs >=2 slides')
        vf = str(data.get('video_file') or '')
        if vf:
            vp = _local('/assets/' + os.path.basename(vf)) if re.match(r'^pkg-[\w.-]+\.mp4$', os.path.basename(vf)) else None
            if vp:
                media['video_url'] = '/assets/' + os.path.basename(vp); media['video'] = probe(vp)
                media['video_source'] = str(data.get('video_source') or 'ai')
                if data.get('video_model'): media['video_model'] = str(data['video_model'])[:80]
                if re.fullmatch(r'pkg-[\w.-]+-ai-video\.mp4', os.path.basename(vp)):
                    media['ai_clip_url'] = _public_asset(media['video_url'])
                    # A newly generated clip becomes the reusable asset only
                    # for the same persisted business and source image. An
                    # unsaved preview of another business must not overwrite
                    # the active buyer's Rachel clip.
                    if media['video_source'] == 'ai':
                        current = await conn.fetchval('SELECT profile FROM rachel.business_profile WHERE key=$1', bot.CFG_KEY)
                        current = json.loads(current) if isinstance(current, str) else (current or {})
                        if _clip_profile_matches(current, data.get('business_name'), data.get('source_image_url')):
                            current_assets = dict(current.get('assets') or {})
                            pool = current_assets.get('animatedClipPool')
                            pool = list(pool) if isinstance(pool, list) else []
                            pool = [str(url).strip() for url in pool if str(url).strip()]
                            if media['ai_clip_url'] not in pool:
                                pool.append(media['ai_clip_url'])
                            current_assets['animatedClipPool'] = pool[-7:]
                            # Keep the legacy field populated for old workflow versions.
                            if not current_assets.get('animatedClipUrl'):
                                current_assets['animatedClipUrl'] = media['ai_clip_url']
                            current['assets'] = current_assets
                            await conn.execute('UPDATE rachel.business_profile SET profile=$1::jsonb, updated_at=NOW() WHERE key=$2',
                                               json.dumps(current), bot.CFG_KEY)
            else:
                errors.append('video file not found: ' + os.path.basename(vf))
        pkg['media_outputs'] = media
        # Keep the dry-run publish plan honest: point li_pdf / video entries at the real files.
        plan = pkg.get('publish_plan') or []
        pdf_url, video_url = media.get('pdf_url'), media.get('video_url')
        if plan and (pdf_url or video_url):
            for e in plan:
                if not isinstance(e, dict):
                    continue
                fmt = e.get('format')
                if fmt == 'li_pdf' and pdf_url:
                    e['asset'] = 'B -> ' + pdf_url
                elif fmt in ('ig_reels', 'fb_reels', 'li_video', 'yt_shorts') and video_url:
                    e['asset'] = 'C ' + video_url
            pkg['publish_plan'] = plan
        await conn.execute('UPDATE rachel.rachel_packages SET package=$1::jsonb WHERE id=$2', json.dumps(pkg), pid)
        return web.json_response({'ok': not errors, 'package_id': pid, 'media': media, 'errors': errors})
    finally:
        await conn.close()

async def health(req):
    return web.json_response({'ok': True})

def _public_asset(url):
    url = str(url or '').strip()
    if url.startswith('/assets/'):
        return 'https://rachel.pethalvoid.com' + url
    return url if url.startswith('https://') else ''

def _clip_profile_matches(profile, business_name, source_image_url):
    if not isinstance(profile, dict) or not business_name:
        return False
    if str(profile.get('business_name') or '').strip().casefold() != str(business_name).strip().casefold():
        return False
    frame = str(source_image_url or '').strip()
    if not frame:
        return True
    assets = profile.get('assets') or {}
    allowed = [assets.get('mascotUrl'), profile.get('character_image')]
    allowed.extend(x.get('url') for x in (assets.get('mediaLibrary') or []) if isinstance(x, dict))
    allowed.extend(x.get('url') for x in (assets.get('productPhotos') or []) if isinstance(x, dict))
    if isinstance(profile.get('product_images'), list):
        allowed.extend(profile['product_images'])
    return frame in {_public_asset(x) for x in allowed if x}

def _renderer_key():
    path = '/home/ubuntu/pethalvoid/renderer.pethalvoid.com/.env'
    with open(path, encoding='utf-8') as f:
        for line in f:
            if line.startswith('API_KEY='):
                return line.partition('=')[2].strip().strip('"\'')
    raise RuntimeError('renderer API key unavailable')

def _short_payload(pkg, profile, settings=None, tts=None):
    settings = settings if isinstance(settings, dict) else {}
    tts = tts if isinstance(tts, dict) else {}
    script = pkg.get('short_script') or {}
    if pkg.get('content_format') != 'video' or not script.get('hook'):
        raise ValueError('package is not a video short')
    raw = profile.get('assets') or {}
    photos = raw.get('productPhotos') or []
    if not photos and profile.get('product_images'):
        photos = [{'url': u, 'caption': ''} for u in profile['product_images']]
    # A pricing card is reference material, not a product photograph. It often
    # already contains dense copy and a price, so the product scene's own
    # caption/price overlays would make it unreadable.
    pricing_card = _public_asset(raw.get('pricingCardUrl'))
    photos = [p for p in photos if isinstance(p, dict) and _public_asset(p.get('url')) != pricing_card]
    library = [dict(url=_public_asset(p.get('url')), name=str(p.get('name') or '').strip()[:100],
                    note=str(p.get('note') or '').strip()[:220])
               for p in (raw.get('mediaLibrary') or []) if isinstance(p, dict) and _public_asset(p.get('url'))]
    if not library:
        library = [dict(url=_public_asset(p.get('url')), name=str(p.get('caption') or 'Foto bisnis')[:100], note='')
                   for p in photos if isinstance(p, dict) and _public_asset(p.get('url'))]
    library = list({item['url']: item for item in library}.values())[:24]
    media = pkg.get('media_outputs') or {}
    clip_pool = raw.get('animatedClipPool') if isinstance(raw.get('animatedClipPool'), list) else []
    valid_pool = []
    for candidate in clip_pool[:7]:
        candidate_name = os.path.basename(str(candidate or ''))
        if (re.fullmatch(r'pkg-[\w.-]+-ai-video\.mp4', candidate_name)
                and os.path.isfile(os.path.join(ASSETS, candidate_name))):
            valid_pool.append(_public_asset('/assets/' + candidate_name))
    if not valid_pool and raw.get('animatedClipUrl'):
        valid_pool = [str(raw.get('animatedClipUrl'))]
    if valid_pool:
        clip_choice_key = '|'.join(str(pkg.get(key) or '') for key in ('generatedAt', 'batch_id', 'topic', 'series'))
        clip_choice = int.from_bytes(hashlib.sha256(clip_choice_key.encode()).digest()[:4], 'big') % len(valid_pool)
        profile_clip = valid_pool[clip_choice]
    else:
        profile_clip = ''
    clip_ref = str(profile_clip or media.get('ai_clip_url') or (media.get('video_url') if str(media.get('video_source') or '').startswith('ai') else '') or '')
    clip_name = os.path.basename(clip_ref)
    clip_url = _public_asset(clip_ref) if re.fullmatch(r'pkg-[\w.-]+-ai-video\.mp4', clip_name) and os.path.isfile(os.path.join(ASSETS, clip_name)) else ''
    reused_clip = bool(clip_url and profile_clip and _public_asset(profile_clip) == clip_url)
    assets = {
        'logoUrl': _public_asset(raw.get('logoUrl') or profile.get('logo_image')),
        'mascotUrl': _public_asset(raw.get('mascotUrl') or profile.get('character_image')),
        'clipUrl': clip_url,
        'mediaLibrary': library[:8],
        'productPhotos': [dict(url=_public_asset(p.get('url')), caption=str(p.get('caption') or '')[:100], price=str(p.get('price') or '')[:50]) for p in photos if isinstance(p, dict) and _public_asset(p.get('url'))][:3],
    }
    brand = str(profile.get('business_name') or '').strip()
    if not brand:
        raise ValueError('business_name missing in Rachel configuration')
    # Reuse a visually inspected, mouth-still Rachel mascot clip for the
    # curated self-showcase when the daily AI-video budget guard skips Veo.
    # Never apply this brand-specific footage to another business.
    if not clip_url and brand.lower() == 'rachel' and script.get('script_source') == 'curated_rachel_showcase':
        reusable = 'pkg-1792324093992-ai-video.mp4'
        if os.path.isfile(os.path.join(ASSETS, reusable)):
            clip_url = _public_asset('/assets/' + reusable)
            assets['clipUrl'] = clip_url
    lines = [str(x).strip()[:160] for x in (script.get('vo_lines') or []) if str(x).strip()]
    labels = [str(x).strip()[:40] for x in (script.get('onscreen') or [])]
    def words(value):
        return set(re.findall(r'[a-z0-9]{4,}', str(value).lower()))
    if labels and len(words(labels[0]) & words(script['hook'])) >= 2:
        labels = labels[1:]
    slides = [{'type': 'hook', 'heading': str(script['hook'])[:90], 'body': brand}]
    style_key = '|'.join(str(pkg.get(key) or '') for key in ('generatedAt', 'batch_id', 'topic', 'series')) + '|' + brand
    style_seed = int.from_bytes(hashlib.sha256(style_key.encode()).digest()[:4], 'big')
    style_variant = style_seed % 7
    hook_modes = ('footage', 'mascot', 'asset', 'text', 'mascot', 'asset', 'footage')
    hook_mode = hook_modes[style_variant]
    if hook_mode == 'footage' and clip_url:
        slides[0]['hookStyle'] = 'footage'
    elif hook_mode == 'mascot' and assets.get('mascotUrl'):
        slides[0]['hookStyle'] = 'mascot'
    elif hook_mode == 'asset' and library:
        slides[0]['hookStyle'] = 'asset'
        slides[0]['heroAsset'] = library[style_seed % len(library)]
    else:
        slides[0]['hookStyle'] = 'mascot' if assets.get('mascotUrl') else ('footage' if clip_url else 'text')
    # Keep the final AI sentence for the CTA; show every earlier point, including
    # the third one that previously disappeared from four-line scripts.
    points = lines[:-1] if len(lines) > 1 else lines
    # Use named image semantics, then rotate layout positions. At least one
    # point remains motion typography so the short is not just a slideshow.
    orders = ([0, 2, 1, 3], [1, 2, 0, 3], [2, 0, 3, 1], [1, 3, 0, 2],
              [3, 1, 0, 2], [2, 3, 1, 0], [0, 3, 2, 1])
    available = [i for i in orders[style_variant] if i < len(points) and not (clip_url and style_variant in (1, 3, 5) and i == 0)]
    asset_slots = set(available[:min(len(library), max(0, len(points) - 1), 2)])
    used_asset_urls = set()
    def pick_asset(line, index):
        candidates = [item for item in library if item['url'] not in used_asset_urls] or library
        context = words(line + ' ' + str(pkg.get('topic') or ''))
        scored = [(len(context & words(item['name'] + ' ' + item['note'])), item) for item in candidates]
        best = max(score for score, _ in scored)
        finalists = [item for score, item in scored if score == best]
        chosen = finalists[(style_seed + index) % len(finalists)]
        used_asset_urls.add(chosen['url'])
        return chosen
    for i, line in enumerate(points):
        label = labels[i] if i < len(labels) else ''
        if label and not (words(label) & words(line)):
            label = ''
        platforms = re.findall(r'instagram|facebook|linkedin|youtube|tiktok', line, re.I)
        kind = ('platforms' if len(set(x.lower() for x in platforms)) >= 2 else
                'price' if re.search(r'\b(ribu|rupiah|harga|rp\s?\d)', line, re.I) else
                'review' if re.search(r'telegram|tinjau|review|setuju', line, re.I) else
                'content' if re.search(r'\b(ide|visual|caption|aset konten)\b', line, re.I) else
                'profile' if re.search(r'profil|produk|bisnis', line, re.I) else
                'problem')
        # Rachel's bespoke process metaphors contain Rachel-specific copy.
        # Other businesses get motion cards derived from their own script.
        if brand.lower() != 'rachel':
            kind = 'generic'
        if not label:
            label = 'Konten lintas platform' if kind == 'platforms' else re.sub(r'[.!?]+$', '', line)
        label = label[:75]
        if clip_url and style_variant in (1, 3, 5) and i == 0:
            slides.append({'type': 'footage', 'heading': label, 'body': line})
        elif i in asset_slots and library:
            chosen = pick_asset(line, i)
            slides.append({'type': 'asset', 'heading': label, 'body': line, 'asset': chosen,
                           'layoutVariant': ['poster', 'split', 'frame', 'spotlight'][(style_variant + i) % 4]})
        elif not library and i == 1 and assets['productPhotos']:
            topic_words = set(re.findall(r'[\w]{4,}', str(pkg.get('topic') or '').lower()))
            photo = max(assets['productPhotos'], key=lambda p: len(topic_words & set(re.findall(r'[\w]{4,}', p['caption'].lower()))))
            slides.append({'type': 'product', 'heading': photo['caption'] or 'Produk kami', 'body': line, 'product': photo})
        else:
            slides.append({'type': 'point', 'heading': label, 'body': line, 'visualKind': kind, 'platforms': [x.title() for x in platforms]})
    cta = str(script.get('cta') or 'Hubungi kami')[:90]
    contact = str(profile.get('cta_contact') or '').strip()[:100]
    cta_body = '\n'.join(x for x in (lines[-1] if len(lines) > 1 else '', contact) if x)
    handle = str(pkg.get('handle') or '').strip()
    if handle.startswith('@') and re.fullmatch(r'@[\w.-]+\.[a-z]{2,}', handle, re.I):
        handle = handle[1:]
    # Rachel's public CTA should be a single legible action, not an AI-generated
    # mix of an @-domain, phone number and a different call to action.
    if brand.lower() == 'rachel' and 'Rp299rb/bulan per bisnis' in str(profile.get('products_services') or ''):
        cta = 'Coba demo Rachel'
        cta_body = 'Rp299rb/bulan per bisnis'
        handle = 'rachel.pethalvoid.com'
    slides.append({'type': 'cta', 'heading': cta, 'body': cta_body or brand})
    point_number = 0
    for slide in slides:
        if slide['type'] in ('point', 'asset', 'footage', 'product'):
            point_number += 1
            slide['slideNumber'] = point_number
            slide['heading'] = re.sub(r'^\s*\d+[.)]\s*', '', slide['heading'])
    pace = settings.get('pace', 'balanced')
    accent = str(settings.get('accent') or '#ff6b4a')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', accent):
        accent = '#ff6b4a'
    brand_hexes = re.findall(r'#[0-9a-fA-F]{6}\b', str(profile.get('brand_colors') or ''))
    def brightness(h):
        rgb = [int(h[i:i+2], 16) for i in (1, 3, 5)]
        return sum(rgb) / 3
    dark_colors = [h for h in brand_hexes if brightness(h) < 80]
    background = dark_colors[0] if dark_colors else '#161616'
    # Four spoken lines + hook = five scenes. Balanced aims at ~28-30 seconds
    # after transitions; actual narration may extend it slightly.
    target_frames = {'fast': 840, 'balanced': 900, 'detailed': 1020}.get(pace, 900)
    per_scene = round(target_frames / len(slides))
    for slide in slides:
        slide['durationFrames'] = per_scene
    return {'slides': slides, 'brandName': brand, 'handle': handle, 'reusedClip': reused_clip,
            'styleSeed': style_seed,
            'assets': assets, 'bgm': False, 'voiceover': False,
            'language': 'english' if str(tts.get('language') or '').lower().startswith('en') else 'indonesia',
            'accentColor': accent, 'backgroundColor': background}

async def render_short(req):
    conn = await asyncpg.connect(**bot._get_db())
    try:
        cfgv = await conn.fetchval("SELECT value FROM rachel.rachel_config WHERE key='active'")
        cfg = json.loads(cfgv) if isinstance(cfgv, str) else (cfgv or {})
        exp = str((cfg.get('security') or {}).get('webhook_api_key') or '')
        if len(exp) < 16 or not hmac.compare_digest(req.headers.get('X-Rachel-Key', ''), exp):
            return web.json_response({'ok': False, 'error': 'unauthorized'}, status=401)
        try:
            data = await req.json()
            pid = int(data.get('package_id'))
        except (ValueError, TypeError, AttributeError):
            return web.json_response({'ok': False, 'error': 'package_id required'}, status=400)
        row = await conn.fetchrow('SELECT package FROM rachel.rachel_packages WHERE id=$1', pid)
        if not row:
            return web.json_response({'ok': False, 'error': 'package not found'}, status=404)
        pkg = json.loads(row['package']) if isinstance(row['package'], str) else dict(row['package'])
        # Always render from the profile/settings snapshot carried by this
        # execution. The active buyer can change between generation and a retry;
        # falling back to the current profile would mix two brands in one video.
        if not all(isinstance(data.get(k), dict) for k in ('profile', 'settings', 'tts')):
            return web.json_response({'ok': False, 'error': 'profile, settings and tts snapshot required'}, status=422)
        profile = data['profile']
        try:
            settings, tts = data['settings'], data['tts']
            payload = _short_payload(pkg, profile, settings, tts)
        except ValueError as e:
            return web.json_response({'ok': False, 'error': str(e)}, status=422)
        timeout = aiohttp.ClientTimeout(total=360)
        try:
            with tempfile.TemporaryDirectory(dir=ASSETS, prefix=f'pkg-{pid}-work-') as workdir:
                clips = await asyncio.to_thread(_prepare_voice, payload['slides'], profile, tts, workdir)
                envelopes = [[] for _ in payload['slides']]
                for i, path, _ in clips:
                    envelopes[i] = await asyncio.to_thread(_voice_envelope, path)
                payload['voiceEnvelopes'] = envelopes
                for i, _, duration in clips:
                    payload['slides'][i]['durationFrames'] = max(payload['slides'][i]['durationFrames'], int((duration + 0.45) * 30 + 0.999))
                scene_frames = [s['durationFrames'] for s in payload['slides']]
                total_frames = sum(scene_frames) - (len(scene_frames) - 1) * 12
                if total_frames > 1350:
                    raise RuntimeError('Narasi terlalu panjang untuk short 45 detik; persingkat teks atau naikkan kecepatan suara')
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post('http://127.0.0.1:3005/render/video', json=payload, headers={'x-api-key': _renderer_key()}) as r:
                        result = await r.json()
                        if r.status != 200 or not result.get('url'):
                            raise RuntimeError('renderer failed: ' + str(result.get('error') or r.status)[:200])
                    url = result['url']
                    if not url.startswith('https://api-renderer.pethalvoid.com/output/'):
                        raise RuntimeError('unexpected renderer output URL')
                    local_url = url.replace('https://api-renderer.pethalvoid.com', 'http://127.0.0.1:3005', 1)
                    silent = os.path.join(workdir, 'visual.mp4')
                    async with session.get(local_url) as r:
                        if r.status != 200:
                            raise RuntimeError('rendered video download failed')
                        size = 0
                        with open(silent, 'wb') as tmp:
                            async for chunk in r.content.iter_chunked(1024 * 1024):
                                size += len(chunk)
                                if size > 100 * 1024 * 1024:
                                    raise RuntimeError('rendered video too large')
                                tmp.write(chunk)
                visual_info = probe(silent)
                if visual_info['width'] != 1080 or visual_info['height'] != 1920 or not 0 < visual_info['duration'] <= 45:
                    raise RuntimeError('video dimensions or duration invalid: ' + str(visual_info))
                music = _pick_music(pkg) if settings.get('music') is not False else None
                mixed = os.path.join(workdir, 'final.mp4')
                if clips or music:
                    await asyncio.to_thread(_mix_short_audio, silent, mixed, clips, music,
                                            visual_info['duration'], scene_frames)
                else:
                    mixed = silent
                info = probe(mixed)
                out = os.path.join(ASSETS, f'pkg-{pid}-remotion-short.mp4')
                os.replace(mixed, out)
        except Exception as e:
            return web.json_response({'ok': False, 'error': str(e)}, status=502)
        media = dict(pkg.get('media_outputs') or {})
        for stale in ('short_v2', 'video_model', 'video_cover_url'):
            media.pop(stale, None)
        clip_url = payload.get('assets', {}).get('clipUrl')
        if clip_url:
            media['ai_clip_url'] = clip_url
        media['reused_clip'] = bool(payload.get('reusedClip'))
        media.update(video_url='/assets/' + os.path.basename(out), video=info, video_source='remotion+ai-clip' if clip_url else 'remotion',
                     voiceover=bool(clips), music=bool(music))
        if clips:
            vk, _, vl, va = resolve_voice(profile, tts)
            media['voice'] = {'key': vk, 'label': vl, 'auto': va}
        else:
            media.pop('voice', None)
        pkg['media_outputs'] = media
        pkg['reuse_plan'] = {'asset': 'Remotion short (brand assets + MOFU/BOFU copy)', 'targets': ['instagram_reels', 'facebook_reels', 'linkedin_video', 'youtube_shorts']}
        for entry in pkg.get('publish_plan') or []:
            if isinstance(entry, dict) and entry.get('format') in ('ig_reels', 'fb_reels', 'li_video', 'yt_shorts'):
                entry['asset'] = 'C ' + media['video_url']
        await conn.execute('UPDATE rachel.rachel_packages SET package=$1::jsonb WHERE id=$2', json.dumps(pkg), pid)
        return web.json_response({'ok': True, 'package_id': pid, 'media': media})
    finally:
        await conn.close()

app = web.Application(client_max_size=1024 * 64)
app.router.add_post('/render', render)
app.router.add_post('/render-short', render_short)
app.router.add_get('/health', health)
web.run_app(app, host=HOST, port=PORT, print=lambda *a: print('rachel-media up', HOST, PORT, flush=True))
