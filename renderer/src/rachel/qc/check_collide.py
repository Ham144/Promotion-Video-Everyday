"""OCR collision/clipping check over collide.js stills (run where tesseract is installed). Exit 1 on any failure."""
import glob, json, os, sys
sys.path.insert(0, sys.argv[3] if len(sys.argv) > 3 else '.')
import videoqc
from PIL import Image
d = sys.argv[1]
man = json.load(open(os.path.join(d, 'manifest.json')))
fails, rows = 0, []
for m in man:
    props = json.load(open(os.path.join(d, m['props'])))
    beat = props['beats'][m['beat']]
    stills = sorted(glob.glob(os.path.join(sys.argv[2], '%s__b%d__*.png' % (m['props'][:-5], m['beat']))))
    rep = videoqc.beat_text_report([Image.open(p).convert('RGB') for p in stills], videoqc.beat_words(beat) + ['PERSETUJUAN', 'PENGAJUAN', 'OPERASIONAL'])
    bad = {k: rep[k] for k in ('clipped', 'overlap', 'truncated') if rep[k]}
    readable = [w for w in ('persetujuan', 'pengajuan', 'operasional') if videoqc.found(w, rep['read'])]
    if bad:
        fails += 1
    rows.append('%-9s %-12s %-10s %s read=%s %s' % (m['look'], m['type'], m['variant'], 'FAIL' if bad else 'ok', ','.join(readable) or '-', json.dumps(bad) if bad else ''))
print('\n'.join(rows))
print('beats %d fail %d' % (len(man), fails))
sys.exit(1 if fails else 0)
