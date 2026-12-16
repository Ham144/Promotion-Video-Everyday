"""Voice-over: ElevenLabs (default for paid) with per-business auto-pick, edge-tts fallback (logged)."""
import ast, asyncio, json, os, re, subprocess, time, urllib.request, urllib.error
import core

RACHEL_MEDIA = os.environ.get('RACHEL_MEDIA_PY', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools', 'rachel-media.py'))
RENDERER_ENV = os.environ.get('RACHEL_RENDERER_ENV', '/home/ubuntu/pethalvoid/renderer.pethalvoid.com/.env')

class TTSError(Exception):
    pass

def _forbidden():
    return set(core.cfg()['tts'].get('forbidden_voice_ids') or []) | {'9LuPK41z9b0j4VQakTKa'}

def eleven_voices():
    """name -> voice_id. Read from rachel-media.py VOICE_PRESETS (no import), plus ELEVENLABS_VOICE_<NAME> env overrides.
    The owner's clone voice is always removed."""
    out = {}
    try:
        tree = ast.parse(open(RACHEL_MEDIA).read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'VOICE_PRESETS' for t in node.targets):
                v = ast.literal_eval(node.value)
                for k, vid in v.items():
                    if isinstance(vid, str) and vid:
                        out[str(k).lower()] = vid
                    elif isinstance(vid, dict) and vid.get('id'):
                        out[str(k).lower()] = vid['id']
    except Exception as e:
        core.log('tts', 'cannot read VOICE_PRESETS from rachel-media: %s' % str(e)[:120], 'warn')
    for k, v in os.environ.items():
        if k.startswith('ELEVENLABS_VOICE_') and v.strip():
            out[k[len('ELEVENLABS_VOICE_'):].lower()] = v.strip()
    for v in core.cfg()['tts'].get('en_voices') or []:  # native American English premade voices (lang=en)
        out['en_' + v['name']] = v['id']
    return {k: v for k, v in out.items() if v not in _forbidden() and k != 'yafizham'}

def eleven_key():
    k = core.secret('ELEVENLABS_API_KEY')
    if k:
        return k
    try:
        for raw in open(RENDERER_ENV):
            key, _, val = raw.strip().partition('=')
            if key in ('ELEVENLABS_API_KEY', 'API_KEY_ELEVENLABS') and val.strip():
                return val.strip().strip('"\'')
    except OSError:
        pass
    return ''

def pick_voice(profile):
    """-> (eleven_voice_name, gender) by business type."""
    t = core.cfg()['tts']
    primary = ' '.join(str(profile.get(k) or '') for k in ('industry', 'business_name')).lower()
    hay = ' '.join(str(profile.get(k) or '') for k in ('industry', 'business_name', 'products_services', 'target_audience', 'recurring_character')).lower()
    for rule in t.get('voice_rules', []):
        if re.search(rule['match'], primary):
            return rule['voice'], rule.get('gender', 'female')
    for rule in t.get('voice_rules', []):
        if re.search(rule['match'], hay):
            return rule['voice'], rule.get('gender', 'female')
    ch = str(profile.get('recurring_character') or '').lower()
    if re.search(r'\b(pria|laki|cowok|bapak|mas|male|man)\b', ch):
        return (t.get('elevenlabs_voice_names_male') or ['bram'])[0], 'male'
    return t.get('default_voice', 'maya'), t.get('default_gender', 'female')

_PRICE_RE = re.compile(r'\$(\d+)(?:\.(\d{2}))?')

def _speak_price(m):
    return '%s dollars %s' % (m.group(1), m.group(2)) if m.group(2) else '%s dollars' % m.group(1)

def _speakable(text):
    """Spell USD prices so ElevenLabs reads "$8.99" as "8 dollars 99" (it misread it on Nov 15 2026). VO only, never captions."""
    return _PRICE_RE.sub(_speak_price, text)

def display_alignment(text, alignment):
    """Map an ElevenLabs alignment of _speakable(text) back onto the original text, so captions show "$8.99" (not
    "8 dollars 99") while keeping the spoken timing (Nov 16 2026). Returns the alignment unchanged if it doesn't line up."""
    if not alignment or not alignment.get('characters'):
        return alignment
    spoken = _speakable(text)
    chars = alignment['characters']
    st, en = alignment.get('character_start_times_seconds') or [], alignment.get('character_end_times_seconds') or []
    if spoken == text or ''.join(chars) != spoken or len(st) != len(chars) or len(en) != len(chars):
        return alignment
    oc, os_, oe, po, ps = [], [], [], 0, 0
    for m in _PRICE_RE.finditer(text):
        n = m.start() - po
        oc += chars[ps:ps + n]; os_ += st[ps:ps + n]; oe += en[ps:ps + n]
        ps += n
        L, orig = len(_speak_price(m)), m.group(0)
        s0, e0 = st[ps], en[ps + L - 1]
        for j, ch in enumerate(orig):
            oc.append(ch); os_.append(round(s0 + (e0 - s0) * j / len(orig), 3)); oe.append(round(s0 + (e0 - s0) * (j + 1) / len(orig), 3))
        ps += L; po = m.end()
    oc += chars[ps:]; os_ += st[ps:]; oe += en[ps:]
    if ''.join(oc) != text:
        return alignment
    return dict(alignment, characters=oc, character_start_times_seconds=os_, character_end_times_seconds=oe)

def _eleven(text, voice_id, out):
    key = eleven_key()
    if not key:
        raise TTSError('ElevenLabs API key tidak ada')
    model = core.cfg()['tts'].get('elevenlabs_model', 'eleven_multilingual_v2')
    body = {'text': _speakable(text), 'model_id': model, 'voice_settings': {'stability': 0.45, 'similarity_boost': 0.8, 'style': 0.2, 'use_speaker_boost': True}}
    req = urllib.request.Request('https://api.elevenlabs.io/v1/text-to-speech/%s?output_format=mp3_44100_128' % voice_id, method='POST',
                                 data=json.dumps(body).encode(), headers={'xi-api-key': key, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors='replace')[:200]
        raise TTSError('ElevenLabs %s %s' % (e.code, 'quota' if 'quota' in msg.lower() else msg))
    except Exception as e:
        raise TTSError('ElevenLabs error %s' % str(e)[:120])
    if len(data) < 1000:
        raise TTSError('ElevenLabs audio kosong')
    open(out, 'wb').write(data)
    return out

def _edge(text, voice, out):
    t = core.cfg()['tts']
    exe = os.environ.get('EDGE_TTS_BIN') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'venv', 'bin', 'edge-tts')
    if not os.path.isfile(exe):
        exe = '/home/ubuntu/rachel-tts-venv/bin/edge-tts'
    # Nov 21 2026: the edge endpoint intermittently returns NoAudioReceived from this VPS -> retry up to 5x with backoff
    for attempt in range(5):
        r = subprocess.run([exe, '--voice', voice, '--rate', t.get('edge_rate', '+5%'), '--text', text, '--write-media', out],
                           capture_output=True, text=True, timeout=120)
        if not r.returncode and os.path.isfile(out) and os.path.getsize(out) >= 1000:
            return out
        time.sleep(2 + 3 * attempt)
    raise TTSError('edge-tts gagal: %s' % (r.stderr or '')[-200:])

def _edge_align(text, marks):
    """Nov 22 2026: map edge-tts WordBoundary marks [(word, start_s, end_s)] onto the script text as an ElevenLabs-style
    character alignment, so word_times()/captions/scene cues follow the real voice (edge had no timing -> proportional guess,
    captions and list reveals drifted off the VO). Returns None if fewer than 60% of the words line up."""
    if not text or not marks:
        return None
    low = text.lower()
    n = len(text)
    st, en = [None] * n, [None] * n
    cur, hit = 0, 0
    for w, s, e in marks:
        wl = str(w or '').lower().strip()
        if not wl:
            continue
        j = low.find(wl, cur, cur + 80 + len(wl))
        if j < 0:
            continue
        L = len(wl)
        for k in range(L):
            st[j + k] = round(s + (e - s) * k / L, 3)
            en[j + k] = round(s + (e - s) * (k + 1) / L, 3)
        cur, hit = j + L, hit + 1
    words = len(text.split())
    if not words or hit < 0.6 * words:
        return None
    nxt = next((x for x in st if x is not None), 0.0)
    last_e = None
    for i in range(n):  # unmatched chars (spaces, punctuation) inherit the neighbouring timing
        if st[i] is None:
            if last_e is None:
                st[i] = en[i] = nxt
            else:
                st[i] = en[i] = last_e
        else:
            last_e = en[i]
    return {'characters': list(text), 'character_start_times_seconds': st, 'character_end_times_seconds': en, 'source': 'edge_wordboundary'}


def _edge_timed(text, voice, out):
    """edge-tts with WordBoundary timestamps (Python API, same retries as _edge). -> alignment dict or None (plain _edge fallback)."""
    try:
        import asyncio
        import edge_tts
    except Exception:
        _edge(text, voice, out)
        return None
    rate = core.cfg()['tts'].get('edge_rate', '+5%')

    async def _run():
        c = edge_tts.Communicate(text, voice, rate=rate, boundary='WordBoundary')
        audio, marks = bytearray(), []
        async for ch in c.stream():
            if ch.get('type') == 'audio':
                audio += ch['data']
            elif ch.get('type') == 'WordBoundary':
                s = ch['offset'] / 1e7
                marks.append((ch.get('text'), s, s + ch['duration'] / 1e7))
        return bytes(audio), marks
    err = ''
    for attempt in range(5):
        try:
            audio, marks = asyncio.run(asyncio.wait_for(_run(), 120))
            if len(audio) >= 1000:
                open(out, 'wb').write(audio)
                return _edge_align(text, marks)
            err = 'audio kosong'
        except Exception as e:
            err = '%s: %s' % (type(e).__name__, str(e)[:160])
        time.sleep(2 + 3 * attempt)
    _edge(text, voice, out)  # last resort: the CLI path (its own retries), untimed
    return None

def synth_lines(lines, profile, provider, workdir, ref):
    """-> (paths, info). Never downgrade a premium voice without the buyer choosing it."""
    t = core.cfg()['tts']
    name, gender = pick_voice(profile)
    edge_voice = t['edge_voice_male'] if gender == 'male' else t['edge_voice_female']
    info = {'requested': provider, 'used': provider, 'voice': None, 'fallback_reason': None}
    paths = []
    if provider == 'elevenlabs':
        voices = eleven_voices()
        vid = voices.get(name)
        if not vid and profile.get('content_language') == 'en':
            pool = ['en_' + v['name'] for v in t.get('en_voices') or [] if v.get('gender') == gender] or ['en_' + v['name'] for v in t.get('en_voices') or []]
            name, vid = next(((n, voices[n]) for n in pool if voices.get(n)), (name, None))
        if not vid:
            pool = t['elevenlabs_voice_names_male' if gender == 'male' else 'elevenlabs_voice_names_female']
            vid = next((voices[n] for n in pool if voices.get(n)), None)
        try:
            if not vid:
                raise TTSError('voice ElevenLabs "%s" tidak ditemukan di rachel-media VOICE_PRESETS' % name)
            if vid in _forbidden():
                raise TTSError('voice terlarang')
            for i, ln in enumerate(lines):
                paths.append(_eleven(ln, vid, os.path.join(workdir, 'vo%d.mp3' % i)))
            info['voice'] = 'elevenlabs:' + name
            return paths, info
        except TTSError as e:
            core.log(ref, 'ElevenLabs voice failed; render will retry: %s' % e, 'error')
            raise
    for i, ln in enumerate(lines):
        paths.append(_edge(ln, edge_voice, os.path.join(workdir, 'vo%d.mp3' % i)))
    info['voice'] = 'edge:' + edge_voice
    return paths, info


def _eleven_timed(text, voice_id, out):
    """ElevenLabs with character timestamps (for synced captions). -> alignment dict or None (plain fallback)."""
    import base64
    key = eleven_key()
    if not key:
        raise TTSError('ElevenLabs API key tidak ada')
    model = core.cfg()['tts'].get('elevenlabs_model', 'eleven_multilingual_v2')
    body = {'text': _speakable(text), 'model_id': model, 'voice_settings': {'stability': 0.45, 'similarity_boost': 0.8, 'style': 0.2, 'use_speaker_boost': True}}
    req = urllib.request.Request('https://api.elevenlabs.io/v1/text-to-speech/%s/with-timestamps?output_format=mp3_44100_128' % voice_id, method='POST',
                                 data=json.dumps(body).encode(), headers={'xi-api-key': key, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode())
        data = base64.b64decode(d.get('audio_base64') or '')
        if len(data) < 1000:
            raise TTSError('ElevenLabs audio kosong')
        open(out, 'wb').write(data)
        return display_alignment(text, d.get('alignment') or d.get('normalized_alignment'))
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors='replace')[:200]
        if e.code in (401, 402, 429) or 'quota' in msg.lower():
            raise TTSError('ElevenLabs %s %s' % (e.code, 'quota' if 'quota' in msg.lower() else msg))
    except TTSError:
        raise
    except Exception:
        pass
    _eleven(text, voice_id, out)
    return None


def synth_lines_timed(lines, profile, provider, workdir, ref, voice_name=None, prefix='mvo'):
    """Like synth_lines but returns per-line character alignment (None when unavailable) and allows a voice preset choice.
    -> (paths, info, alignments). Never downgrades a premium voice silently."""
    t = core.cfg()['tts']
    name, gender = pick_voice(profile)
    if voice_name:
        name = voice_name
        gender = 'male' if voice_name in (t.get('elevenlabs_voice_names_male') or []) else gender
        en = {'en_' + v['name']: v for v in t.get('en_voices') or []}
        if voice_name in en:
            gender = en[voice_name].get('gender', gender)
    edge_voice = t['edge_voice_male'] if gender == 'male' else t['edge_voice_female']
    if profile.get('content_language') == 'en':  # Nov 20 2026: English renders on edge use American voices, never id-ID
        edge_voice = t.get('edge_voice_en_male', 'en-US-AndrewNeural') if gender == 'male' else t.get('edge_voice_en_female', 'en-US-AvaNeural')
    info = {'requested': provider, 'used': provider, 'voice': None, 'fallback_reason': None}
    paths, aligns = [], []
    if provider == 'elevenlabs':
        voices = eleven_voices()
        vid = voices.get(name)
        if not vid and profile.get('content_language') == 'en':
            pool = ['en_' + v['name'] for v in t.get('en_voices') or [] if v.get('gender') == gender] or ['en_' + v['name'] for v in t.get('en_voices') or []]
            name, vid = next(((n, voices[n]) for n in pool if voices.get(n)), (name, None))
        if not vid:
            pool = t['elevenlabs_voice_names_male' if gender == 'male' else 'elevenlabs_voice_names_female']
            name, vid = next(((n, voices[n]) for n in pool if voices.get(n)), (name, None))
        try:
            if not vid:
                raise TTSError('voice ElevenLabs "%s" tidak ditemukan di rachel-media VOICE_PRESETS' % name)
            if vid in _forbidden():
                raise TTSError('voice terlarang')
            for i, ln in enumerate(lines):
                out = os.path.join(workdir, '%s%d.mp3' % (prefix, i))
                aligns.append(_eleven_timed(ln, vid, out))
                paths.append(out)
            info['voice'] = 'elevenlabs:' + name
            return paths, info, aligns
        except TTSError as e:
            core.log(ref, 'ElevenLabs voice failed; render will retry: %s' % e, 'error')
            raise
    for i, ln in enumerate(lines):
        out = os.path.join(workdir, '%s%d.mp3' % (prefix, i))
        aligns.append(_edge_timed(ln, edge_voice, out))  # Nov 22 2026: real word timing from edge WordBoundary
        paths.append(out)
    info['voice'] = 'edge:' + edge_voice
    return paths, info, aligns
