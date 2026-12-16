"""Build an Instagram image carousel about Rachel from a finished Rachel order video, and queue it for approval.

Slides (1080x1350 JPG): hook (frame + video title), 3 real frames of the Rachel-made video, how-to-order, CTA with link.
Usage: venv/bin/python carousel_post.py <order_id> [--times 0.2,0.5,0.8]   -> prints JSON {item_id, dir, slides}; item stays awaiting_approval.
Publish after review: AUTOPOST_LIVE=1 venv/bin/python publish.py <item_id> --approve
Never touches the generation pipeline; it only reads the finished video.
"""
import json
import os
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import core
import daily_post
import publish

W, H = 1080, 1350
BG, FG, ACC, MUTED = (14, 14, 20), (255, 255, 255), (255, 90, 54), (170, 170, 185)
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
SUBDIR = 'carousel_ig'
HOW_TO = ['Paste your Instagram or website link', 'Rachel reads your products, prices & style',
          'See the price before you pay', 'Pay once by card, your video is made automatically']


def font(size, bold=True):
    return ImageFont.truetype(os.path.join(FONT_DIR, 'Bricolage.ttf' if bold else 'Inter.ttf'), size)


def wrap(d, text, f, width):
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def text_block(d, text, f, x, y, width, fill=FG, gap=1.18):
    for ln in wrap(d, text, f, width):
        d.text((x, y), ln, font=f, fill=fill)
        y += int(f.size * gap)
    return y


def footer(d, k, n):
    d.text((80, H - 90), 'sahira.pethalvoid.com', font=font(30, False), fill=MUTED)
    t = '%d/%d' % (k, n)
    d.text((W - 80 - d.textlength(t, font=font(30, False)), H - 90), t, font=font(30, False), fill=MUTED)


def frames(video, out_dir, times=(0.2, 0.5, 0.8)):
    dur = float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', video]).strip())
    paths = []
    for i, t in enumerate(times):
        p = os.path.join(out_dir, '_frame%d.png' % i)
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-ss', '%.2f' % (dur * t), '-frames:v', '1', p], check=True)
        paths.append(p)
    return paths


def frame_slide(frame, caption, k, n):
    im = Image.new('RGB', (W, H), BG)
    fr = Image.open(frame).convert('RGB')
    bg = fr.resize((W, int(fr.height * W / fr.width))).filter(ImageFilter.GaussianBlur(40))
    bg = Image.eval(bg, lambda v: int(v * 0.35))
    im.paste(bg, (0, (H - bg.height) // 2))
    fh = 1000
    fw = int(fr.width * fh / fr.height)
    im.paste(fr.resize((fw, fh), Image.LANCZOS), ((W - fw) // 2, 60))
    d = ImageDraw.Draw(im)
    text_block(d, caption, font(40), 80, 1090, W - 160)
    footer(d, k, n)
    return im


def hook_slide(frame, title, k, n):
    im = Image.new('RGB', (W, H), BG)
    fr = Image.open(frame).convert('RGB')
    bg = fr.resize((W, int(fr.height * W / fr.width))).filter(ImageFilter.GaussianBlur(18))
    bg = Image.eval(bg, lambda v: int(v * 0.3))
    im.paste(bg, (0, (H - bg.height) // 2))
    d = ImageDraw.Draw(im)
    d.text((80, 140), 'DIBUAT OLEH RACHEL', font=font(38), fill=ACC)
    y = text_block(d, title or 'A promo video for your business, from one link', font(96), 80, 230, W - 160)
    text_block(d, 'Motion-graphics promo videos for your business. No filming, no editing. Swipe to see the result.',
               font(42, False), 80, y + 50, W - 160, fill=(225, 225, 235), gap=1.35)
    footer(d, k, n)
    return im


def howto_slide(k, n):
    im = Image.new('RGB', (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((80, 140), 'HOW TO ORDER', font=font(38), fill=ACC)
    y = text_block(d, 'Just 4 steps', font(96), 80, 230, W - 160) + 60
    for i, s in enumerate(HOW_TO, 1):
        d.ellipse((80, y, 156, y + 76), fill=ACC)
        num = str(i)
        d.text((118 - d.textlength(num, font=font(44)) / 2, y + 8), num, font=font(44), fill=FG)
        y = max(text_block(d, s, font(46, False), 190, y + 10, W - 270, gap=1.3), y + 90) + 50
    footer(d, k, n)
    return im


def cta_slide(k, n):
    im = Image.new('RGB', (W, H), ACC)
    d = ImageDraw.Draw(im)
    y = text_block(d, 'Make your promo video now', font(104), 80, 300, W - 160)
    y = text_block(d, 'Send your business link, see the price first, then pay.', font(46, False), 80, y + 50, W - 160, gap=1.35)
    d.rounded_rectangle((80, y + 80, W - 80, y + 210), radius=30, fill=BG)
    t = 'sahira.pethalvoid.com'
    d.text(((W - d.textlength(t, font=font(60))) / 2, y + 110), t, font=font(60), fill=FG)
    d.text((80, H - 90), 'Link is in the caption too', font=font(30, False), fill=FG)
    return im


def carousel_caption(title=''):
    t = (title or '').strip()
    hook = (t + ('' if t[-1:] in '.!?' else '.') + '\n\n') if t else ''
    return (hook + 'Swipe to see clips from videos Rachel made by itself, from one link.\n\n'
            'Want a motion-graphics promo video for your business without filming or editing? Send your Instagram or website link, '
            'see the price before you pay, pay once by card. No subscription.\n\nOrder at %s\n\n%s') % (publish.LINK, publish.HASHTAGS)


def build(oid, out_dir=None, times=(0.2, 0.5, 0.8)):
    rel, title = daily_post.video_of(oid)
    video = os.path.join(core.FILES_DIR, 'orders', oid, 'pack', rel)
    out_dir = out_dir or os.path.join(core.FILES_DIR, 'orders', oid, 'pack', SUBDIR)
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        os.remove(os.path.join(out_dir, f))
    fr = frames(video, out_dir, times)
    n = 6
    caps = ['Real clips from a Rachel video: moving visuals, not a photo slideshow.',
            'Script, voice-over and animation are made automatically from your business info.',
            'Vertical 9:16, ready to post to Reels, TikTok or Stories.']
    slides = [hook_slide(fr[0], title, 1, n)] + [frame_slide(fr[i], caps[i], i + 2, n) for i in range(3)] + \
             [howto_slide(5, n), cta_slide(6, n)]
    paths = []
    for i, im in enumerate(slides, 1):
        p = os.path.join(out_dir, 'slide%02d.jpg' % i)
        im.save(p, 'JPEG', quality=92)
        paths.append(p)
    for p in fr:
        os.remove(p)
    return out_dir, paths, title


def queue(conn, oid, title, now=None):
    publish.ensure_schema(conn)
    t = time.time() if now is None else now
    conn.execute('''INSERT OR IGNORE INTO autopost_queue(subscription_id,source_order_id,file_rel,caption,platforms,upload_profile,
        scheduled_at,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',
        (daily_post.SUB_ID, oid, SUBDIR, carousel_caption(title), '["instagram"]', daily_post.settings()['profile'], t,
         'awaiting_approval', t, t))
    return conn.execute('SELECT * FROM autopost_queue WHERE subscription_id=? AND source_order_id=? AND file_rel=?',
                        (daily_post.SUB_ID, oid, SUBDIR)).fetchone()


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Build + queue (awaiting_approval) an IG carousel from a finished Rachel order.')
    ap.add_argument('order_id')
    ap.add_argument('--times', default='0.2,0.5,0.8', help='3 fractions of the video duration to grab frames at (pick clean, non-transition moments)')
    a = ap.parse_args()
    oid = a.order_id
    c = core.db()
    d, paths, title = build(oid, times=tuple(float(x) for x in a.times.split(',')))
    it = queue(c, oid, title)
    print(json.dumps({'item_id': it['id'], 'dir': d, 'slides': paths, 'status': it['status']}, ensure_ascii=False))
