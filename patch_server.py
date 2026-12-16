
import re
H='/home/ubuntu/rachel-shop/'
# ---------------- app.py
p=H+'app.py'; s=open(p,encoding='utf-8').read()
assert 'automation_web' not in s
old="import auth, accounts, core, mailer, payments, autofill, gen, script_mode, credits\n"
assert old in s; s=s.replace(old,old+"import automation, automation_web\n",1)
old="STATIC_OK = {'cormorant.woff',"
assert old in s; s=s.replace(old,"STATIC_OK = {'sahira-n8n-template.json','cormorant.woff',",1)
old="'Content-Type': 'font/woff' if fn.endswith('.woff') else ('image/x-icon' if fn.endswith('.ico') else 'image/png')})"
assert old in s
s=s.replace(old,"'Content-Type': 'font/woff' if fn.endswith('.woff') else ('image/x-icon' if fn.endswith('.ico') else ('application/json' if fn.endswith('.json') else 'image/png'))})",1)
old="    app.router.add_get('/mulai/static/{fn}', p_static)\n"
assert old in s
s=s.replace(old,old+"    automation.init()\n    automation_web.register(app, page, J, current_account)  # CSV exports, webhook settings, /automation, /mulai/m/*\n",1)
old="'<url><loc>https://sahira.pethalvoid.com/mulai/credits</loc></url>'\n"
assert old in s
s=s.replace(old,old+"                              '<url><loc>https://sahira.pethalvoid.com/automation</loc></url>'\n",1)
open(p,'w',encoding='utf-8').write(s)
# ---------------- worker.py
p=H+'worker.py'; s=open(p,encoding='utf-8').read()
assert 'automation' not in s
s=s.replace("import alerts, autofill, core, credits, gen, mailer\n","import alerts, autofill, automation, core, credits, gen, mailer\n",1)
old="    core.log(order['id'], 'done zip=%s cost=$%.4f emailed=%s' % (os.path.basename(zpath), cost, sent))\n"
assert old in s
s=s.replace(old,old+"    try:  # per-customer webhook (never blocks or fails delivery of the order)\n        automation.enqueue_for_order(order['id'])\n    except Exception:\n        pass\n",1)
old="    threading.Thread(target=_watchdog, daemon=True).start()\n"
assert old in s
s=s.replace(old,old+"    threading.Thread(target=automation.delivery_loop, args=(lambda: STOP,), daemon=True).start()\n",1)
open(p,'w',encoding='utf-8').write(s)
# ---------------- caddy: /automation in the sahira shop matcher
t=open('/etc/caddy/Caddyfile').read()
i=t.index('sahira.pethalvoid.com {'); o='/favicon.ico /apple-touch-icon.png /apple-touch-icon-precomposed.png'
j=t.index(o,i)
if '/automation' not in t[i:j+200]:
    t=t[:j+len(o)]+' /automation'+t[j+len(o):]
open('/tmp/Caddyfile.auto','w').write(t)
privp=H+'web/privacy.html'
print('patched')
