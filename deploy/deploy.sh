#!/usr/bin/env bash
# Run FROM THE BOX: bash deploy.sh
set -euo pipefail
VPS=ubuntu@43.157.241.141
PORT=${SHOP_PORT:-8105}
SSHO="-i $HOME/.ssh/orkes_dev_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15"
S() { ssh $SSHO $VPS "$@"; }
C() { scp -q $SSHO "$@"; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
TS=$(date +%Y%m%d-%H%M)
BK=/home/box/backups/rachel-shop-$TS
mkdir -p "$BK"
S true
# port must be free OR already ours (never kill anything)
S "if ss -ltnp | grep -q ':$PORT '; then ss -ltnp | grep ':$PORT ' | grep -q 'rachel-shop' || { systemctl is-active -q rachel-shop && echo 'port held by rachel-shop (redeploy)' || { echo 'port $PORT busy'; exit 1; }; }; fi; free -m | head -2"
# 1) code (new dir only)
S 'mkdir -p /home/ubuntu/rachel-shop'
tar -C "$SRC" --exclude=./data --exclude=./venv --exclude=./shop.env --exclude=./.proxy-key --exclude='__pycache__' --exclude='*.bak-*' -czf - . | S 'tar -C /home/ubuntu/rachel-shop -xzf -'
S 'cd /home/ubuntu/rachel-shop && { [ -d venv ] || python3 -m venv --system-site-packages venv; } && venv/bin/pip install -q segno edge-tts && mkdir -p data && chmod 700 data'
# 2) env (chmod 600), created once
if ! S test -f /home/ubuntu/rachel-shop/shop.env; then
  ADMIN=$(python3 -c 'import secrets;print(secrets.token_hex(16))'); SEC=$(python3 -c 'import secrets;print(secrets.token_hex(24))')
  sed -e "s/^SHOP_ADMIN_KEY=.*/SHOP_ADMIN_KEY=$ADMIN/" -e "s/^SHOP_SECRET=.*/SHOP_SECRET=$SEC/" "$SRC/deploy/shop.env.example" | S 'umask 077; cat > /home/ubuntu/rachel-shop/shop.env'
fi
S test -f /home/ubuntu/rachel-shop/.proxy-key || S 'umask 077; cat > /home/ubuntu/rachel-shop/.proxy-key' < /home/box/secrets/rachel-webhook-key.txt
S 'chmod 600 /home/ubuntu/rachel-shop/shop.env /home/ubuntu/rachel-shop/.proxy-key'
# 3) systemd units
for u in rachel-shop.slice rachel-shop.service rachel-shop-worker.service; do C "$SRC/deploy/$u" $VPS:/tmp/$u; done
S "sudo install -m 644 /tmp/rachel-shop.slice /tmp/rachel-shop.service /tmp/rachel-shop-worker.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable -q rachel-shop.service rachel-shop-worker.service && sudo systemctl restart rachel-shop.service rachel-shop-worker.service && sleep 3 && curl -fsS 127.0.0.1:$PORT/api/shop/health && echo"
# 4) Caddy: backup, insert snippet, exempt /api/shop/* from basicauth, validate, reload (auto-restore on failure)
if S "sudo grep -q 'rachel-shop (self-serve) BEGIN' /etc/caddy/Caddyfile"; then echo 'caddy snippet already present'; else
S "sudo cp -a /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$TS-shop"
S "sudo cat /etc/caddy/Caddyfile.bak-$TS-shop" > "$BK/Caddyfile.bak-$TS-shop"
C "$SRC/deploy/Caddyfile.snippet" $VPS:/tmp/shop.snippet
S "set -e; sudo python3 - <<'PY'
import re
p='/etc/caddy/Caddyfile'; s=open(p).read(); snip=open('/tmp/shop.snippet').read()
m=re.search(r'(^|\n)rachel\.pethalvoid\.com[^\n{]*\{\n', s)
assert m, 'rachel.pethalvoid.com block not found'
start=m.end(); end=s.index('\n}', start)
blk=s[start:end]
old='\t@protected path /configuration* /review* /api/*\n'
if old in blk:
    blk=blk.replace(old, '\t@protected {\n\t\tpath /configuration* /review* /api/*\n\t\tnot path /api/shop/*\n\t}\n')
else:
    print('WARN: @protected line not found; /api/shop may need auth exemption')
s=s[:start]+snip+blk+s[end:]
open(p,'w').write(s)
PY
if sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then sudo systemctl reload caddy && echo 'caddy reloaded'; else sudo cp -a /etc/caddy/Caddyfile.bak-$TS-shop /etc/caddy/Caddyfile; echo 'caddy validate FAILED, restored'; exit 1; fi"
fi
sleep 2
for u in /mulai /api/shop/health / /configuration; do echo -n "$u "; curl -s -o /dev/null -w '%{http_code}\n' https://rachel.pethalvoid.com$u; done
echo "backups: VPS /etc/caddy/Caddyfile.bak-$TS-shop  box $BK"
