"""Owner alerts via Telegram (@rachel_pethalvoid_bot). Token: shop.env TELEGRAM_BOT_TOKEN. Chat: config alerts.telegram_chat_id.
Never raises: an alert failure must not break order processing. No customer is ever messaged from here."""
import json, urllib.parse, urllib.request
import core

def _chat_id():
    return str(((core.cfg().get('alerts') or {}).get('telegram_chat_id')) or '').strip()

def configured():
    return bool(core.secret('TELEGRAM_BOT_TOKEN') and _chat_id())

def send(text, ref=None):
    """Send one plain-text message to the owner chat. Returns True on delivery."""
    tok, chat = core.secret('TELEGRAM_BOT_TOKEN'), _chat_id()
    if not (tok and chat):
        core.log(ref, 'owner alert skipped (telegram not configured)', 'warn')
        return False
    body = urllib.parse.urlencode({'chat_id': chat, 'text': str(text)[:3900], 'disable_web_page_preview': 'true'}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request('https://api.telegram.org/bot%s/sendMessage' % tok, data=body), timeout=15) as r:
            ok = bool(json.load(r).get('ok'))
    except Exception as e:
        core.log(ref, 'owner alert failed: %s' % type(e).__name__, 'warn')  # never log the URL (contains the token)
        return False
    core.log(ref, 'owner alert sent' if ok else 'owner alert rejected', 'info' if ok else 'warn')
    return ok

def order_failed_text(order, err, biz_profile=None, biz_url='', credits_refunded=None):
    p = biz_profile or {}
    if isinstance(p.get('profile'), dict):
        p = p['profile']
    brand = p.get('business_name') or p.get('handle') or (urllib.parse.urlsplit(biz_url).hostname if biz_url else '') or '-'
    try:
        pkg = json.loads(order['package_snapshot'] or '{}').get('name') or order['package']
    except Exception:
        pkg = order['package'] if 'package' in order.keys() else '-'
    paid_credits = order['pay_provider'] == 'credits' if 'pay_provider' in order.keys() else False
    refund = str(err).startswith('video_render_failed') and not paid_credits
    lines = ['🚨 Rachel: pesanan GAGAL' + (' — perlu refund' if refund else ''),
             'Order: %s' % order['id'],
             'Brand: %s' % brand,
             'Link: %s' % (biz_url or '-'),
             'Produk: %s' % pkg,
             ('Dibayar: %s kredit' % (json.loads(order['package_snapshot'] or '{}').get('credits') or '?')) if paid_credits else 'Nominal: %s' % core.rupiah(order['amount_idr'] or 0),
             'Error: %s' % str(err)[:400]]
    if paid_credits:
        lines.append('Kredit: %s' % ('%d kredit sudah dikembalikan otomatis ke saldo customer.' % credits_refunded if credits_refunded
                                     else ('REFUND KREDIT GAGAL — cek credit_ledger manual!' if credits_refunded is None else 'tidak ada kredit yang perlu dikembalikan (semua item sudah jadi / sudah dikembalikan).')))
    if refund:
        lines.append('Status: failed. Customer sudah diberi tahu uang akan dikembalikan → perlu refund manual (Dodo: refund dari dashboard Dodo; pesanan QRIS lama: transfer manual).')
    return '\n'.join(lines)
