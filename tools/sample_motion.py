"""Internal sample renders for motion shorts v2 (no order, no payment provider, no Ashari). Usage: sample_motion.py <brand> [--no-clip]"""
import json, os, sqlite3, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, gen, motion

BRANDS = {
    "rachel": ("data/shop.db", "web:rachel.pethalvoid.com", "bofu",
               {"topic": "Video promo bisnismu cuma Rp29rb", "angle": "Tempel link IG/website, bayar QRIS, video jadi. Target pemilik UMKM. Harga Rp29rb per video."}),
    "kulning": ("data/demo-20261025/shop.db", "web:kulning.id", "mofu",
                {"topic": "Sabun Sarerang Kawung dari bahan alami", "angle": "Kenalkan varian sabun & cara pesan via WhatsApp"}),
    "malika": ("data/shop.db", "ig:malikaweddinghouse", "bofu",
               {"topic": "Paket pernikahan lengkap: makeup & attire pengantin", "angle": "Ajak calon pengantin konsultasi via WhatsApp"}),
}
name = sys.argv[1]
dbp, key, funnel, topic = BRANDS[name]
row = sqlite3.connect(os.path.join(core.HERE, dbp)).execute("SELECT data FROM autofill_cache WHERE source_key=?", (key,)).fetchone()
af = json.loads(row[0])
biz = {"profile": af["profile"], "images": af.get("images") or [], "image_sources": af.get("image_sources") or [],
       "colors": af.get("colors") or [], "source_url": af.get("source_url") or ""}
if name == "rachel":
    biz["profile"]["website"] = "https://rachel.pethalvoid.com"
    biz["profile"]["cta_contact"] = "Order di rachel.pethalvoid.com, bayar QRIS (tanpa langganan)"
run = os.environ.get("RUN", "1")
oid = "SAMPLE-V2-%s-%s" % (name.upper(), run)
wd = os.path.join(core.FILES_DIR, "samples-v2", oid)
ctx = {"wd": wd, "pack": os.path.join(wd, "pack"), "acc": None}
order = {"id": oid, "is_test": 0, "tts_provider": "elevenlabs", "business_id": None}
m = gen.models_for(order)
if "--no-clip" in sys.argv:
    m["ai_clips_per_video"] = 0
print("remaining_usd", core.remaining_usd())
t = time.monotonic()
res = motion.render_short(order, biz, ctx, 0, 1, funnel, topic, m)
res["wall_secs"] = round(time.monotonic() - t, 1)
res["cost_usd"] = gen.item_cost(oid, 0)
res["path"] = os.path.join(ctx["pack"], res["files"][0])
print(json.dumps(res, ensure_ascii=False, indent=1))
print("remaining_usd", core.remaining_usd())
