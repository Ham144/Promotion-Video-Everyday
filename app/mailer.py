"""Transactional email delivery for Rachel.

Downloads use SMTP when configured. Login OTP may also use a restricted internal
n8n webhook so the shop never needs an OAuth token or mailbox password.
"""
import json, smtplib, ssl
import urllib.request
from email.message import EmailMessage
import core

def smtp_configured():
    return bool(core.secret('SMTP_HOST') and core.secret('SMTP_FROM'))

def login_configured():
    return bool(core.secret('RACHEL_OTP_WEBHOOK_URL') or smtp_configured())

def body(order, link, expires_at):
    c = core.cfg(); order_url = '%s/order/%s' % (c['base_url'], order['id'])
    txt = ('Hi!\n\nYour content pack is ready. Download the ZIP here (valid until %s):\n%s\n\nOrder status: %s\n'
           % (core.fmt_time(expires_at), link, order_url))
    up = c.get('upsell', {}).get('autopost') or {}
    if up.get('enabled') and up.get('email_block'):
        txt += '\n---\n' + up['email_block'].format(order_url=order_url) + '\n---\n'
    return txt + '\nBest,\n%s · %s\n' % (core.brand_name(), c['base_url'].split('//')[-1])

def send_download(order, link, expires_at):
    if not smtp_configured():
        core.log(order['id'], 'email not sent: SMTP not configured (link shown on status page)', 'warn')
        return False
    cust = core.db().execute('SELECT email FROM customers WHERE id=?', (order['customer_id'],)).fetchone()
    if not cust:
        return False
    msg = EmailMessage()
    msg['Subject'] = 'Your %s content is ready' % core.brand_name()
    msg['From'] = core.secret('SMTP_FROM')
    msg['To'] = cust['email']
    msg.set_content(body(order, link, expires_at))
    try:
        port = int(core.secret('SMTP_PORT', '587'))
        if port == 465:
            s = smtplib.SMTP_SSL(core.secret('SMTP_HOST'), port, timeout=30, context=ssl.create_default_context())
        else:
            s = smtplib.SMTP(core.secret('SMTP_HOST'), port, timeout=30); s.starttls(context=ssl.create_default_context())
        if core.secret('SMTP_USER'):
            s.login(core.secret('SMTP_USER'), core.secret('SMTP_PASS'))
        s.send_message(msg); s.quit()
        return True
    except Exception as e:
        core.log(order['id'], 'email failed: %s' % str(e)[:160], 'error')
        return False

def send_login_otp(email, code):
    """Send a short-lived passwordless login code. Never log the code."""
    webhook = core.secret('RACHEL_OTP_WEBHOOK_URL')
    if webhook:
        try:
            raw = json.dumps({'to': email, 'code': code}).encode()
            req = urllib.request.Request(webhook, data=raw, headers={'Content-Type': 'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=25) as response:
                data = json.loads(response.read().decode() or '{}')
            return bool(data.get('ok'))
        except Exception as e:
            core.log('login-otp', 'n8n OTP delivery failed: %s' % str(e)[:160], 'error')
            return False
    if not smtp_configured():
        return False
    msg = EmailMessage()
    msg['Subject'] = 'Your %s sign-in code' % core.brand_name()
    msg['From'] = core.secret('SMTP_FROM')
    msg['To'] = email
    msg.set_content('Your %s sign-in code: %s\n\nValid for 10 minutes. Do not share this code with anyone.\n' % (core.brand_name(), code))
    try:
        port = int(core.secret('SMTP_PORT', '587'))
        if port == 465:
            s = smtplib.SMTP_SSL(core.secret('SMTP_HOST'), port, timeout=30, context=ssl.create_default_context())
        else:
            s = smtplib.SMTP(core.secret('SMTP_HOST'), port, timeout=30); s.starttls(context=ssl.create_default_context())
        if core.secret('SMTP_USER'):
            s.login(core.secret('SMTP_USER'), core.secret('SMTP_PASS'))
        s.send_message(msg); s.quit()
        return True
    except Exception as e:
        core.log('login-otp', 'email failed: %s' % str(e)[:160], 'error')
        return False
