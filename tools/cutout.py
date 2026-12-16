"""Motion v2 product cutouts (run with the tools venv: ~/rachel-tools-venv/bin/python tools/cutout.py in.jpg out.png).

Only for product shots on a plain background (motion_v2.plain_background decides); writes a transparent PNG trimmed to the
subject. Exit code 0 = written, 2 = cutout rejected (subject too small / too big / empty mask).
"""
import sys

from PIL import Image
from rembg import new_session, remove


def main(src, dst):
    im = Image.open(src).convert('RGB')
    im.thumbnail((1400, 1400))
    out = remove(im, session=new_session('u2netp'))
    a = out.split()[-1]
    box = a.point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box:
        sys.exit(2)
    cover = (box[2] - box[0]) * (box[3] - box[1]) / float(im.size[0] * im.size[1])
    if cover < 0.06 or cover > 0.92:
        sys.exit(2)
    out.crop(box).save(dst)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
