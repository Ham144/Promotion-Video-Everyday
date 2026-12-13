"""Collision-test props: every scene type x variant x look, texts full of long Indonesian words.
Writes props_<look>_<chunk>.json + manifest.json (beat -> required words)."""
import json, os, sys
A = 'http://localhost:8777/'
LONG = ['PERSETUJUAN', 'PENGAJUAN', 'OPERASIONAL']
PAL = {"bg": "#121218", "bg2": "#1b1426", "surface": "#ffffff", "surface2": "#f1f0f5", "surfaceText": "#15151c", "surfaceMuted": "#6b6b78",
       "text": "#ffffff", "muted": "#c9c9d6", "accent": "#ff2e88", "onAccent": "#ffffff", "accent2": "#ffc53d", "onAccent2": "#15151c",
       "success": "#1fae66", "danger": "#e5484d", "isDark": True}
BEATS = {
 'hook': (['stack', 'zoom', 'split'], lambda: {'text': 'Proses persetujuan pengajuan operasional bikin pusing?', 'highlight': 'persetujuan', 'eyebrow': 'Pengajuan operasional'}),
 'problem': (['chips', 'strike'], lambda: {'text': 'Persetujuan pengajuan operasional lambat', 'items': ['Persetujuan tertunda', 'Pengajuan menumpuk', 'Operasional berantakan']}),
 'ui_demo': (['phone_form', 'browser', 'steps'], lambda: {'text': 'Pengajuan operasional otomatis', 'steps': ['Isi pengajuan', 'Persetujuan otomatis', 'Operasional lancar'], 'input': 'approva-ai.hexadim.com', 'button': 'Kirim pengajuan', 'result': 'Persetujuan selesai'}),
 'chat': (['whatsapp', 'dm'], lambda: {'text': 'Persetujuan via chat', 'messages': [{'from': 'customer', 'text': 'Pengajuan operasional saya sudah disetujui?'}, {'from': 'brand', 'text': 'Sudah! Persetujuan pengajuan operasional selesai.'}]}),
 'stat': (['big', 'ring', 'badge'], lambda: {'value': 99000, 'prefix': 'Rp', 'suffix': '', 'label': 'Persetujuan pengajuan operasional', 'text': 'Pengajuan operasional'}),
 'before_after': (['split', 'swipe'], lambda: {'text': 'Persetujuan operasional', 'before': {'title': 'Manual', 'points': ['Pengajuan menumpuk', 'Persetujuan lambat']}, 'after': {'title': 'Otomatis', 'points': ['Persetujuan instan', 'Operasional rapi']}}),
 'benefits': (['list', 'cards', 'chips'], lambda: {'text': 'Persetujuan pengajuan operasional', 'items': ['Persetujuan instan', 'Pengajuan tercatat', 'Operasional transparan'], 'icons': ['check', 'bolt', 'star']}),
 'showcase': (['full', 'frame', 'grid'], lambda: {'text': 'Persetujuan pengajuan operasional', 'photos': ['p1', 'p2', 'p3']}),
 'quote': (['card'], lambda: {'quote': 'Persetujuan pengajuan operasional kami sekarang jauh lebih cepat dan transparan.', 'author': 'Manajer Operasional'}),
 'statement': (['center', 'marquee'], lambda: {'text': 'Persetujuan pengajuan operasional', 'highlight': 'persetujuan', 'sub': 'Pengajuan operasional tercatat rapi'}),
 'footage': (['full', 'framed'], lambda: {'text': 'Persetujuan pengajuan operasional'}),
 'website': (['phone', 'browser'], lambda: {'text': 'Persetujuan pengajuan operasional', 'url': 'approva-ai.hexadim.com'}),
 'cta': (['card', 'button', 'stack'], lambda: {'headline': 'Persetujuan pengajuan operasional', 'action': 'Coba persetujuan', 'url': 'https://approva-ai.hexadim.com/'}),
}
FR = 150
def words(n):
    return [['x', 4 + i * 9] for i in range(n)]
def main(out):
    os.makedirs(out, exist_ok=True)
    manifest = []
    for look in ('device', 'bold', 'editorial'):
        allb = []
        for t, (vs, mk) in BEATS.items():
            for v in vs:
                b = dict(mk(), type=t, variant=v, transition='slide', vo='x ' * 12, frames=FR, lead=4, tail=10, words=words(12), cuts=[40, 80, 115])
                allb.append(b)
        for ci in range(0, len(allb), 8):
            chunk = allb[ci:ci + 8]
            props = {'beats': chunk, 'palette': PAL, 'brand': {'name': 'Approva Operasional', 'site': 'approva-ai.hexadim.com'}, 'captions': [],
                     'backgroundStyle': 'dots', 'look': look, 'seed': 3,
                     'assets': {'photos': {'p1': A + 'img00.jpg', 'p2': A + 'img05.jpg', 'p3': A + 'img07.jpg',
                                           'site_m_full': A + 'site_mobile_full.jpg', 'site_m_hero': A + 'site_mobile_hero.jpg',
                                           'site_d_full': A + 'site_desktop_full.jpg', 'site_d_hero': A + 'site_desktop_hero.jpg'},
                                'clip': A + 'k_clip.mp4', 'clipFrames': 180},
                     'siteMeta': {'m_full': {'id': 'site_m_full', 'w': 780, 'h': 10796}, 'm_hero': {'id': 'site_m_hero', 'w': 780, 'h': 1688},
                                  'd_full': {'id': 'site_d_full', 'w': 1366, 'h': 3926}, 'd_hero': {'id': 'site_d_hero', 'w': 1366, 'h': 854}}}
            name = 'props_%s_%d.json' % (look, ci // 8)
            json.dump(props, open(os.path.join(out, name), 'w'), ensure_ascii=False)
            for j, b in enumerate(chunk):
                manifest.append({'props': name, 'beat': j, 'look': look, 'type': b['type'], 'variant': b['variant']})
    json.dump(manifest, open(os.path.join(out, 'manifest.json'), 'w'), indent=0)
    print(len(manifest), 'beats')
if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '/tmp/collide')
