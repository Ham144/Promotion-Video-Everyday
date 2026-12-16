"""Rachel's own promo video (IG + ads). Uses a hand-written spec (no LLM spend); only TTS (ElevenLabs) is paid.
Not an order: no payment provider, no Ashari, no posting. Usage: RUN=1 promo_rachel.py <spec.json>"""
import json, os, shutil, sqlite3, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, gen, motion

spec_src = sys.argv[1]
row = sqlite3.connect(os.path.join(core.HERE, "data/shop.db")).execute("SELECT data FROM autofill_cache WHERE source_key=?", ("web:rachel.pethalvoid.com",)).fetchone()
af = json.loads(row[0])
biz = {"profile": af["profile"], "images": af.get("images") or [], "image_sources": af.get("image_sources") or [],
       "colors": af.get("colors") or [], "source_url": af.get("source_url") or ""}
biz["profile"]["website"] = "https://rachel.pethalvoid.com/mulai"
biz["profile"]["cta_contact"] = "Mulai di rachel.pethalvoid.com/mulai, bayar QRIS (tanpa langganan)"
oid = "PROMO-RACHEL-49RB-%s" % os.environ.get("RUN", "1")
wd = os.path.join(core.FILES_DIR, "promo", oid)
os.makedirs(os.path.join(wd, "v0"), exist_ok=True)
dst = os.path.join(wd, "v0", "motion_spec.json")
if not os.path.isfile(dst):
    shutil.copy(spec_src, dst)
ctx = {"wd": wd, "pack": os.path.join(wd, "pack"), "acc": None}
order = {"id": oid, "is_test": 0, "tts_provider": "elevenlabs", "business_id": None}
m = gen.models_for(order)
m["ai_clips_per_video"] = 0
print("remaining_usd", core.remaining_usd())
t = time.monotonic()
res = motion.render_short(order, biz, ctx, 0, 1, "bofu", {"topic": "Video promo bisnismu cuma Rp29rb", "angle": "Rachel promo"}, m)
res["wall_secs"] = round(time.monotonic() - t, 1)
res["cost_usd"] = gen.item_cost(oid, 0)
res["path"] = os.path.join(ctx["pack"], res["files"][0])
print(json.dumps(res, ensure_ascii=False, indent=1))
print("remaining_usd", core.remaining_usd())
