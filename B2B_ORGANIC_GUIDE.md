# B2B Organic — Pethalvoid (English, IG / LinkedIn / X / FB)

Guide for Muse (Yafizham's agent). Written 29 Nov 2026 from Yafizham's walkthrough + verified live on the VPS. He corrects it; the file on the VPS is the canonical copy.

## Scope

- B2B organic = short English educational videos about Outreach / GTM Engineering for the pethalvoid.com recruiting agency (e.g. DMARC, warmup, bounce rate, signal-flagged lists).
- Channels (SOT col J row 12, Organic B2B G, read live 1 Dec 2026): **Instagram (@yafizhambb), LinkedIn, X, Facebook Page Pethalvoid. NEVER TikTok or YouTube.** YouTube is B2C only.
- PETHALVOID ORGANIC MAP (UPDATE & OVERWRITE 1 Dec 2026, REPLACES the old map): Scope 100% B2B Global ONLY — Pethalvoid (pethalvoid.com), Signal-Based Outbound / GTM Engineering agency for boutique technical recruiting agency (AI/ML, Data, Cyber) in US/UK/AU. Language 100% English in all channels. Channels: IG 2x/day, LinkedIn 2x/day, X 2x/day, FB 2x/day (all B2B Global English, not B2C). Formats: LinkedIn carousel PDF, X carousel (4 images), IG Reel video, FB Reel video. Topics (100% B2B, 0% B2C): 30% Signal-Based Cold Email & Outbound Infra (hiring signals, deliverability, warmup, plain-text copy, lead list enrichment); 40% GTM Engineering & AI Outbound Systems (trigger-based prospecting, workflow automation, breakdown of outbound systems for recruiting agencies); 30% B2B Multi-Channel & Offer Positioning (LinkedIn outreach, cold calling, how recruiting agencies get new clients). REBALANCED 3 Dec 2026: email no longer dominant, NOT always email rotation.
- Formats (decided 1 Dec 2026): LinkedIn = carousel PDF, IG = video Reel, FB = video Reel, X = undecided (carousel recommended, same slides as LinkedIn, max 4 images). Carousel pipeline BUILT 1 Dec 2026 (tools/carousel_deck.py); video pipeline still posts video to all 4.
- Voice-over only says "DM me". The URL pethalvoid.com appears on screen and in the caption.
- Source = general knowledge, never fake results claims. No prices, no discounts, no Rachel, no promo videos, no invented statistics or results, no guarantees, no word "free", no brand logos, no non-English text.
- Cadence: 1 video/day (owner-daily-edu). Each run is idempotent per WIB day.

## Carousel format — 4 slides (LinkedIn + X), owner order 1 Dec 2026

Mindset: show a REAL working mechanism, not motivational theory. Founders/CTOs skip generic AI content ("5 tips to grow your business") but stop for concrete systems, real numbers, or relevant technical mistakes.

Slide pattern (4 slides, LinkedIn carousel PDF + X multi-image, same slides):
1. Slide 1 — Sharp hook: specific problem or concrete claim. No generic titles.
2. Slide 2 — Why the usual way fails: 1-2 honest points on common mistakes.
3. Slide 3 — The system: 3-4 technical steps or real workflow.
4. Slide 4 — Core lesson (1 sentence) + soft CTA to the brand site.

Example #1 Horizon Paradigm (AI & Fullstack Retainer):
- S1: "Most startups burn 2 months hiring an AI engineer before shipping a single feature."
- S2: Slow hiring, scope creep, burn running before users.
- S3: 10-day sprint: lock 1 core feature, build end-to-end (backend + AI + UI), deploy to production.
- S4: Validate via small sprint first, then monthly retainer. CTA horizonparadigm.com.

Example #2 Pethalvoid (B2B Outbound / GTM):
- S1: "Sending 100 cold emails a day from 1 inbox kills your domain. Here's our clean 10-inbox stack."
- S2: Main domain puts transactional mail in spam; no warmup spikes bounce.
- S3: Separate domains + 10 Google Workspace inboxes + auto DNS (SPF/DKIM/DMARC) + 14-day warmup + 10-15 emails/inbox/day + Clay enrichment.
- S4: Deliverability beats volume. CTA pethalvoid.com.

3 HARD RULES for all carousel content:
1. 100% plain English, short sentences. NEVER AI cliche words ("game-changer", "unlock", "in today's fast-paced world", "delve").
2. NEVER invent fake numbers/testimonials. NEVER name his burner domains.
3. NEVER mix #1 (AI/Fullstack, Horizon Paradigm) with #2 (GTM/Outbound, Pethalvoid). ZERO B2C Indonesia topics.

Brand split (1 Dec 2026, do not mix): Horizon Paradigm = AI & Fullstack Engineer retainer, AI/Fullstack topics only. Pethalvoid = B2B Lead Gen / Outreach & GTM Engineering agency, GTM/outbound topics only. Keep topics and CTAs separate.

Status: carousel pipeline BUILT and TESTED 1 Dec 2026. Tool: tools/carousel_deck.py (generate <brief.json> --out <dir> -> 4 PNGs 1080x1080 + deck.pdf; publish <dir> [--live] -> LinkedIn PDF via n8n + X 4-image carousel via Buffer). Test deck (Pethalvoid 10-inbox stack, deck id pethalvoid-10inbox-20261201) posted live 1 Dec 2026: LinkedIn https://www.linkedin.com/feed/update/urn:li:ugcPost:7533436942697283584/ (n8n package 155, content_format carousel, enabled_formats [li_pdf]); X via Buffer (post id 6b0e7bdacf30ce2bf05125f2, service twitter, 4 images). Public files: https://rachel.pethalvoid.com/mulai/demo/autopost/car-59544a51-s1..s4.png and car-59544a51.pdf. Note: rachel-shop demo route (app.py p_demo_site) was patched 1 Dec 2026 to allow .pdf files; filenames must stay <=40 chars (use the short car-<hash> names).

## Where everything lives

All on the VPS `ubuntu@43.157.241.141`, folder `/home/ubuntu/rachel-shop`:
- `tools/edu_post.py` — creates the order + render + queue item (step 2).
- `publish.py` — publishes one queue item (step 4).
- `data/brief-YYYYMMDD.json` — the topic brief for a day (see format below).
- SQLite `data/shop.db` — `autopost_queue` (subscription `owner-daily-edu`), `orders`, `businesses`.
- Postgres `rachel.rachel_packages` — the n8n package (see step 4).
- n8n workflow **"Rachel – Publish Approved"** (id `69OCCwTI3RvJQSe7`, active) — IG + LinkedIn + FB. X goes via free Buffer.

## The 4 steps

### 1. Content — Yafizham writes the brief

He writes a short English script as a JSON brief with 4 fields: `topic`, `angle`, `caption`, `x_caption`. Example: `data/brief-20261123.json` (cold-email warmup: "New cold email inbox? Warm it up and cap daily sends before you scale").
- `angle`: narration guidance — under 75 words, short punchy lines, American English. Hook framed as a common mistake, then tips. Visuals described per beat. End CTA, spoken and on screen: "Want this done for you? DM me" + pethalvoid.com.
- `caption`: the IG/LinkedIn caption (full tips, ends "Want this done for you? DM me. pethalvoid.com" + hashtags).
- `x_caption`: the shorter X version (X/Buffer counts a link as 23 chars; the script enforces the limit).

### 2. Render — `tools/edu_post.py` (explainer mode)

```bash
cd /home/ubuntu/rachel-shop && venv/bin/python tools/edu_post.py --topic-file data/brief-<YYYYMMDD>.json
```

What it does (verified in the code):
- Creates an internal Rp0 order (`kind=internal_demo`, `pay_ref=daily-edu-en:<WIB date>`, business `pethalvoidEduEN`, TTS provider `edge` — ElevenLabs is unpaid, no spend on filler).
- Profile: B2B lead-gen agency, brand colors `#ffd400/#111111/#f5f5f5`, visual "dark background, bold yellow accents, clean app and chat UI mockups", `motion_mode: "explainer"` (Nov 22: calm VO-synced explainer render style; owner: visuals were messy, off the VO).
- The rachel-shop worker renders it (waits up to 90 min), then the script creates the `autopost_queue` row: subscription `owner-daily-edu`, platforms `["instagram","linkedin","x"]`, status `awaiting_approval`, with the owner-reviewed caption + `x_caption`.
- **Safeguard (hard stop):** it reads `v0/motion_result.json`. If `spec_source == "fallback"` (the generic promo template), it REFUSES to queue: "render used the generic fallback spec (LLM spec invalid): not queued. Write v0/motion_spec.json by hand and re-render." Never queue a fallback render.
- `--queue-only`: the order already rendered — just (re)create the queue item.
- Output on success: `{"ok": true, "order_id": "RCH-...", "item_id": N, "file_rel": "...", "status": "awaiting_approval"}`. Note the `item_id` — step 4 needs it.

### 3. Review — watch the render before posting

Watch the rendered video first. **Do not post if the visual is just a slideshow or out of sync with the voice.** (Owner rule.) If it is, fix the motion spec by hand (`v0/motion_spec.json` under the order folder) and re-render — do not queue the bad render.

### 4. Upload — `publish.py` (needs `AUTOPOST_LIVE=1`)

```bash
cd /home/ubuntu/rachel-shop && AUTOPOST_LIVE=1 venv/bin/python publish.py <item_id> --approve
```

- `--approve` marks `awaiting_approval` -> `approved` first (owner said yes).
- `--check` is the dry run: guards + n8n gate + public URL check; posts nothing. Use it to verify before the real run (verified 29 Nov on item 57: `gate_pass: true`, no blockers, public video HTTP 200 video/mp4).
- IG + LinkedIn go through n8n "Rachel – Publish Approved" (it re-checks gates, downloads the public mp4, posts). X goes via free Buffer.
- The item is marked `published` with `request_id='n8n-package:N'` and `post_urls` once all confirmed.

**If only IG fails:** create a new queue item with platforms `["instagram"]` only and publish that (do not re-post LinkedIn/X — never post twice).

## Hard rules

1. B2B English content ONLY to IG yafizhambb, LinkedIn, X, FB Page Pethalvoid. Never TikTok or YouTube (YouTube is B2C only).
2. Never post the same item twice. `edu_post.py` is idempotent per WIB day; `publish.py` refuses to re-publish a published item.
3. No Rachel promotion on B2B organic (owner rule 20 Nov 2026).
4. The old n8n workflow **"MKT - Rachel LinkedIn Post"** (id `Tm6x1162aer8l94q`) is **deactivated** (29 Nov 2026) — it would double-post to LinkedIn. Do not re-activate it. "Rachel – Publish Approved" is the only LinkedIn path.
5. Open question (not yet checked): "MKT - Rachel Instagram Carousel" (id `paPMFEEVtp9sPrUB`) is still active — check whether it can double-post to IG before trusting it.

## Failure modes

- `spec_source == "fallback"` at render -> hand-write `v0/motion_spec.json`, re-render. Never queue it.
- n8n gate blocks (`blockers` non-empty in `--check`) -> read the blocker text, fix the cause, do not force it.
- IG-only failure -> new queue item with `["instagram"]` only (see step 4).
- X caption too long -> the script refuses at queue time (weighted chars, link = 23). Shorten `x_caption`.
- `AUTOPOST_LIVE` not set -> publish.py refuses to post (dry-run notes say so). The real run must set it.

## Reference (verified 29 Nov 2026)

- Latest B2B items: 57 (28 Nov, published IG/LinkedIn/X, package 145), 56/55/54 are B2C Tumbler (YouTube only) — do not confuse the two subscriptions (`owner-daily-edu` = B2B, `owner-tumbler-b2c` = B2C).
- Brief example: `data/brief-20261123.json`.
- Recent edu orders: RCH-261128-EXFLXJ0M (item 57), RCH-261127-EDYE80YW, RCH-261124-EO95XYRQ.

## Re-posting a video to additional platforms (verified 29 Nov 2026)

`autopost_queue` has `UNIQUE(subscription_id, source_order_id, file_rel)` — you CANNOT insert a second row with the same three values (it raises `UNIQUE constraint failed`). To post the same video to platforms it missed:
- Create a new queue row copied from the original item, but set `file_rel` to the **absolute order file path** (e.g. `/home/ubuntu/rachel-shop/data/files/orders/<order_id>/pack/video/video01_tofu.mp4`). `_item_path` returns absolute paths as-is, and `_order_dir` walks up to the order folder so the voiceover/music flags still read from `motion_result.json`. Do NOT use the public copy (`web/demo/autopost/item<N>.mp4`) as file_rel — its folder chain has no `motion_result.json`, so the flags fail and the gate blocks.
- Set `status='approved'` (owner authorised the upload) and copy `caption` + `x_caption` exactly.
- Run `publish.py --check <new_id>` first: it must show `gate_pass: true` and the wanted formats (e.g. `ig_reels` + `fb_reels`). Only then run `AUTOPOST_LIVE=1 venv/bin/python publish.py <new_id> --approve`.
- Precedent: item 47 (24 Nov, bounce rate) was published to LinkedIn+X only; new row 59 (platforms `["instagram","facebook"]`, absolute file_rel) posted IG https://www.instagram.com/reel/DgTEA-theHb/ but FB failed (see below).

## Facebook (4th channel) — FIXED 1 Dec 2026, working

- FB Page Pethalvoid (page id 1229109773621459) is the 4th B2B channel. Format: video Reel.
- Root cause of the old #200 (29 Nov): the System User token had pages_manage_posts checked, but the Graph API video_reels endpoint needs a PAGE Access Token, not a System User token directly. Fix (1 Dec 2026): n8n workflow "Rachel – Publish Approved" gained nodes "FB Resolve Page Id" + "FB Get Page Token" which exchange the System User token for a Page Access Token; all FB publish nodes (Reel Start/Upload/Finish, photo, carousel) now use the Page token.
- Verified live 1 Dec 2026 11:22 WIB: item 47 (bounce rate) FB reel posted at https://www.facebook.com/reel/2050498906322125 (queue item 65, n8n package 153).
- B2C cleanup (1 Dec 2026 ~11:52 WIB): 4 TumblerStudio B2C videos deleted from the Pethalvoid page (cat memes 16 Nov x3 + Tumbler Lulu promo 15 Nov). Page now B2B-only (14 videos). B2C FB lives on the TumblerStudio page only.
- Precedent for a stuck package: item 37's package 125 sat in `publish_state: "publishing"` for 7 days because n8n execution 5502 errored at "IG Create Reel Container" (IG access token expired 22 Nov, "Session has expired... 22-Nov-26 01:00 PST"). `publish.py` never re-sends a dispatched package; to retry, mark the package `blocked` first (via `n8n_publish.mark(c, pid, {"publish_state": "blocked", "blockers": []})`) — safe only when `post_urls` is empty (n8n posted nothing). Then `publish.py <item> --approve` re-dispatches. Item 37 retried this way on 29 Nov and posted to IG/LinkedIn/X.

## Prohibitions (owner, standing)

- **NEVER publish queue item 10** (subscription `owner-daily-ig`, order RCH-261103-DAGAHNNM, platforms instagram/linkedin/x/facebook/youtube, status `awaiting_approval`). Leave it alone.
- **n8n workflow `fqEpuYmyMye4qryS`** ("rachel.pethalvoid.com - content generator agent") stays **inactive/dead**. Do not activate it.
- His content routines are paused (confirmed 29 Nov) — no double-post risk from his side.
