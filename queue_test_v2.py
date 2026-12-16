"""Queue a zero-revenue internal_demo test order (v2 pipeline test, 11 Dec 2026). No payment, no email."""
import json, sys, time
import core
core.init_db(); db = core.db()
url = sys.argv[1]
cust = 'yR3FygXF3nd8ew'
now = core.now()
bid = core.new_id(14)
key = 'v2test:' + url
db.execute("INSERT INTO businesses(id,customer_id,source_url,source_key,profile,assets,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
  (bid, cust, url, key, json.dumps({"profile": {"business_name": url.split('//')[1].strip('/')}, "images": [], "pending_autofill": True}), '[]', now, now))
snap = {"poster": 0, "carousel": 1, "shorts": ["tofu"], "lines": [], "total_idr": 0, "carousel_slides": 4,
        "name": "1 carousel · 1 video", "output_language": "en", "price_idr": 0, "usd_cents": 0}
oid = "RCH-" + time.strftime("%y%m%d") + "-" + core.new_id(6).upper()
db.execute("BEGIN IMMEDIATE")
db.execute("""INSERT INTO orders(id,customer_id,business_id,preview_id,kind,package,package_snapshot,amount_idr,status,tts_provider,pay_provider,pay_ref,is_test,paid_at,created_at,updated_at)
 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (oid, cust, bid, None, 'internal_demo', 'custom', json.dumps(snap), 0, 'paid', 'edge', 'internal', 'internal-test:v2:' + oid, 0, now, now, now))
db.execute("INSERT INTO jobs(order_id,status,run_after,created_at,updated_at) VALUES(?,?,?,?,?)", (oid, 'queued', now, now, now))
db.execute("COMMIT")
print(oid, bid)
