import sys, glob, os
from PIL import Image, ImageDraw
out, items = sys.argv[1], sys.argv[2:]
tiles = []
for it in items:
    pr, b = it.split(':')
    for p in sorted(glob.glob('/tmp/collide/out/%s__b%s__*.png' % (pr, b))):
        im = Image.open(p).convert('RGB'); im.thumbnail((200, 356)); d = ImageDraw.Draw(im); d.text((4, 4), it, fill='red'); tiles.append(im)
cols = 9
S = Image.new('RGB', (cols * 202, ((len(tiles) + cols - 1) // cols) * 358), 'gray')
for i, t in enumerate(tiles):
    S.paste(t, ((i % cols) * 202, (i // cols) * 358))
S.save(out)
