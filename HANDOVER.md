# Sahira (sahira.pethalvoid.com; internal name Rachel, rachel.pethalvoid.com redirects) — Handover

_Last updated: 31 Oct 2026 (WIB). There are no secrets in this file. All keys live in `~/rachel-shop/shop.env` (mode 600) or in the service environments. Never print or commit them._

## 1. Product, market & ICP (updated 16 Dec 2026, owner)
- Public brand: **Sahira** at https://sahira.pethalvoid.com (rachel.pethalvoid.com 301-redirects there). Internal names (service rachel-shop, paths, DB, Remotion composition RachelMotion) are unchanged on purpose.
- Self-serve marketing content for two ICPs: indie SaaS founders, and local or ecommerce advertisers. The brief chooses the formats. Image and copy packs use the carousel price; video uses the short price. Script mode remains a collapsed video alternative. **Global, English-only market. Not Indonesia.** Card checkout in USD (Dodo). The old Indonesian/UMKM/QRIS/Rupiah notes further down this file are history only.
- Free preview follows the chosen formats (no card) -> pay per item (video $4.99, image or copy pack $2.99) or credit packs (Starter $9 / Growth $19 / Agency $49, credits never expire). Posters are no longer sold (config formats.poster=false). Prices: `config.json` is the single source of truth.
- **ICP (owner, 16 Dec 2026):**
  1. **SaaS founders / vibecoder & indie builders.** Fastest first purchase (minutes to hours), impulse-pay $4.99 on a personal card without approval. Repeat (LTV) low to medium: many can tinker and would rather script Runware/FFmpeg themselves than keep buying. Best for early validation and organic virality on X / Reddit / Product Hunt, not long-term repeat revenue. Hooks: launch videos for their app, site screenshots in the video, webhook + n8n automation.
  2. **Self-serve small business owners** (small e-commerce, coaches, local services). First purchase within 1-3 days, pay with their own business card, can't or won't code. **High repeat**: once one ad video sells, they keep buying credit packs ($19+) every week to fight ad fatigue. Hooks: fresh ad creatives every week without a designer, from their own photos; credits never expire.
- Landing page (`web/mulai_en.html`, served at / and /mulai) is a dual-ICP workflow (16 Dec 2026): SaaS founders and local/ecommerce businesses. Hero: "Create Marketing Content That Fits How Your Customers Buy." Each ICP has a WHY panel and a research drawer that separates findings from interpretation. Example videos: only the five English fictional demo brands (Tallybird, Dewleaf, Ember & Oak, Liftwell, Copperlane). Demo videos, posters, and v2 sample assets are uploaded to R2 under `landing/` and served through `/mulai/cdn/...` (origin fallback if R2 is unreachable). Public R2 hostname is not enabled.
- Marketing: no fake testimonials or invented numbers (only 1 real paid order as of 16 Dec 2026).

### Historical (31 Oct 2026, Indonesia era - superseded)
- Was a self-serve content studio for UMKM, paid by QRIS, Rp49rb per video with an Indonesian VO.

## 2. Architecture (VPS `ubuntu@43.157.241.141`, 2 vCPU)

| Part | Where | Notes |
|---|---|---|
| Shop web app | `~/rachel-shop/app.py` → systemd `rachel-shop` on 127.0.0.1:8105 | Orders, auth (OTP), checkout, order status page, downloads |
| Worker | `~/rachel-shop/worker.py` → systemd `rachel-shop-worker` | Processes the `jobs` table in `data/shop.db`; stuck-job watchdog (>90 min) |
| Generation | `gen.py` (pipeline/orchestration), `motion.py` (LLM spec → Remotion props, `validate_spec`), `tts.py`, `design.py`, `core.py` | |
| Video renderer | `~/pethalvoid/renderer.pethalvoid.com/src/rachel/` (RachelMotion.jsx, scenes.jsx, ui.jsx, rules.mjs + rules.test.mjs) | Shared pm2 app `api-renderer` on :3005. The Rachel endpoint is `POST /render/rachel-motion`; health is `GET /health`. It bundles at startup, so Rachel source changes need `pm2 restart api-renderer`. **Do not change shared pethalvoid compositions or `server.js`.** |
| LLM / image / video / budget | n8n workflow "Rachel – Shop Proxy" (webhook `rachel-shop-proxy`) → OpenRouter | Daily OpenRouter cap is **$3/day**, enforced by the proxy's budget check (`BudgetWait` in the shop). The video model is **veo-3.1-lite** only. |
| TTS | ElevenLabs via `tts.py` | Each VO is a paid call |
| Payments | Ashari QRIS (`payments.py`) | The webhook marks orders paid. **There is no refund API** (see §5). |
| Login OTP | n8n "Rachel - Send Login OTP" (webhook from `RACHEL_OTP_WEBHOOK_URL`) | |
| Tracking | Meta Pixel 3282472585278581 + UTM capture, injected into `/` and `/mulai` | Keep the scripts intact when editing pages |
| Owner alerts | `alerts.py` → Telegram bot @rachel_pethalvoid_bot; the owner chat_id is in `config.json` → `alerts.telegram_chat_id`; the token is `TELEGRAM_BOT_TOKEN` in shop.env | Alerts fire on: a failed order (ref, brand/link, product, amount, error, "perlu refund"), a stuck job, and running jobs requeued after a worker crash or restart |
| Landing assets | `/assets/*` is served by **`rachel-config.service`** (`~/rachel-shop/tools/rachel-config-bot.py`, 127.0.0.1:8090) from `~/rachel-web/assets`. Shop pages rewrite demo and v2 sample URLs to `/mulai/cdn/...`, which reads R2 and falls back to origin files. | Legacy v1 service is still LIVE for `/assets/*`. It also runs the old v1 Telegram auto-reply for the same bot (see §6). Media helper: `~/rachel-shop/tools/rachel-media.py`. Renderer stays at `~/pethalvoid/renderer.pethalvoid.com`. |
| Reverse proxy | Caddy `rachel.pethalvoid.com` block | Shop paths go to 8105; everything else goes to 8090 |

### Paid video failure policy
- Remotion render → on failure, a renderer health check plus a wait → **one retry**.
- If the retry also fails, the order becomes **failed**. The customer sees: "video gagal dibuat, uang akan dikembalikan" plus a WhatsApp CTA. The error is logged and the owner is alerted on Telegram.
- The ffmpeg slideshow fallback sits behind `config.json` → `video.ffmpeg_fallback`. **The default is false. Keep it off for paid orders.**

## 3. Deploy / test / restart safely
1. **Back up before every change:**
   - shop: `~/rachel-shop/backup-<topic>-<YYYYMMDD>/`
   - renderer: `~/pethalvoid/renderer.pethalvoid.com/backup-rachel-<YYYYMMDD>/`
2. **Tests:**
   - `cd ~/rachel-shop && venv/bin/python -m unittest discover -s tests` (78 tests at handover)
   - `cd ~/pethalvoid/renderer.pethalvoid.com && node --test src/rachel/rules.test.mjs` (7 tests)
3. **Restart only what changed:**
   - `sudo -n systemctl restart rachel-shop` (web; safe any time)
   - `rachel-shop-worker` **only when the queue is empty**: no `jobs` rows with status `queued`/`running` in `data/shop.db`
   - `pm2 restart api-renderer` only when no render is in progress. It is shared with pethalvoid.
4. **Verify after a change:**
   - `curl -s -o /dev/null -w '%{http_code}' https://rachel.pethalvoid.com/` should return 200
   - `/mulai` should return 200
   - `curl http://127.0.0.1:3005/health` should return `{"ok":true,...}`
5. **Sample re-render without spend:**
   - `tools/sample_motion.py` reuses the cached spec and VO. Delete `motion_result.json`/`motion_visual.mp4` to force a new render.
   - `tools/promo_rachel.py` builds the Rachel promo from a hand-written spec.
6. The pethalvoid `/render/video` route defaults to AWS Lambda (paid). Do not run it as a "regression test" without approval.

## 4. QC rule
**Every video is reviewed before it ships**, whether it is a customer sample, a promo, or a landing example. Checks:
- contact sheet plus per-0.5s grids
- no layout held longer than 2.8s (`layouthold.py`)
- text not overlapping graphics
- captions match the on-screen wording and prices (Rp49rb form)
- VO loudness
- correct CTA/URL

Score honestly, and fix the renderer generally (in rules/scenes) rather than per video.

## 5. Rules
- **No spend without owner approval:** ads, extra OpenRouter beyond the $3/day cap, ElevenLabs runs, or Veo beyond veo-3.1-lite.
- **No posting without owner approval:** Instagram, Facebook, LinkedIn, ads. Draft only.
- **Ads:** manual placements **FB + IG only. No Audience Network.** Do not use Advantage+ placements. Pixel + UTM are required.
- **Refunds:** Ashari has no refund endpoint. Refund manually, outside Ashari, from the business account. Optionally report the sale adjustment for tax via Ashari's PPh exclusion (`sale_adjustments`). `charges/{id}/cancel` works only for unpaid charges.
- Do not touch other businesses, Mailcow, shared pethalvoid files, or other n8n workflows.

## 6. Known gaps / TODO
- **Refunds are manual.** A failed paid order alerts the owner ("perlu refund"); someone has to refund it and mark it done. There is no refund status tracking in the DB yet.
- **Legacy `rachel-config.service`:**
  - It still serves `/assets/*` and runs an old Telethon client that auto-replies on @rachel_pethalvoid_bot. Its long-poll can compete with any future Telegram webhook or polling for this bot. Sending alerts with `sendMessage` is fine.
  - Plan: move the assets to Caddy `file_server`, then retire the service (owner decision).
- **Possibly unused n8n workflows** (not deleted): "MKT - Rachel LinkedIn Post", "MKT - Rachel Instagram Carousel" (no code references, no executions), and "rachel.pethalvoid.com - content generator agent" (inactive; referenced only by the legacy config bot).
- `rachel-carousel.service` unit is still in `/etc/systemd/system`: disabled and inactive; its files are archived.
- Promo video is 37s (target was ~30s), because the VO script is long. Shortening it needs one new TTS call.
- The renderer's "zoom-blur" transition can produce 1–2 near-flat frames. This is cosmetic.
- Old v1 `pkg-*.mp4` files in `~/rachel-web/assets` (~400MB) are probably unreferenced. Audit them before removing.
- Archives: `~/rachel-cleanup-20261027.tar.gz` (earlier) and `~/archive/rachel-cleanup-20261031.tar.gz`.

## 7. Credit packs (added 27 Nov 2026)
- Packs (Dodo, USD, fixed-price products): Starter $9=120 (pdt_0NspPNoRgSc3XtGj1oouq), Growth $19=300 (pdt_0NspPNrSJBx3A38msD2uC, most popular), Agency $49=1000 (pdt_0NspPNzn0qLWMwdyhD9JQ). Config: config.json -> credits (enabled, costs, packs). Costs: poster 10, carousel 20, video 50. Credits never expire.
- Code: credits.py (ledger + purchases + wallet tokens), app.py (routes /mulai/credits, /mulai/id/kredit, /mulai/w/<token>, /api/shop/credits/*; pay_method=credits in /api/shop/order; CRD- branch in the Dodo webhook), payments.Dodo.create_pack_checkout/fetch_pack_payment, worker.alert_failed (auto credit refund), web/_credits.js (widget injected via <!--CREDITS_JS:en|id-->), web/credits.html.
- Tables: credit_ledger (append-only; UNIQUE(kind,ref)), credit_purchases. Balance = SUM(delta) per email.
- Identity: email. Wallet link /mulai/w/<purchase_id>.<hmac> (shown after payment, sets cookie rachel_wallet) or email OTP login. Revoke a leaked wallet link: UPDATE credit_purchases SET status=revoked WHERE id=... (credits stay; the owner signs in by email OTP instead).
- Failed credits order -> undelivered items refunded automatically in credits + Telegram alert says so. Dodo refunds/chargebacks of a pack are NOT auto-deducted: adjust manually (credits.adjust).
- Daily check: /api/shop/health -> credits.{purchases, outstanding, negative_balances (must be 0), failed_credit_orders_unrefunded (must be 0)}.
- Tests: tests/test_credits.py. Pre-existing unrelated failure: tests/test_publish_n8n import assertion.
