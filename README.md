# Sahira — AI promo-video generator (end-to-end pipeline)

<img src="docs/sahira-wordmark.png" alt="Sahira" width="220">

Sahira turns a business's website or Instagram link into short vertical promo videos and image carousels. It reads the brand, has an LLM write a structured **scene spec**, synthesizes voice-over, renders the video with **Remotion** (on **AWS Lambda**, with automatic fallback to a self-hosted renderer), runs an automated **visual QC pass** (with one corrective re-render), and delivers the files by download, CSV export or signed webhook. Built and operated as a solo project; formerly named "Rachel" (the old name still appears in some identifiers and test fixtures).

**Live demo:** https://sahira.pethalvoid.com

![Landing page](docs/screenshots/landing-hero.png)

## Architecture

```mermaid
flowchart LR
  U[Customer: website / IG link] --> W[Web app + API<br/>aiohttp, SQLite]
  W -->|anti-bot: honeypot + 3s signed form token| Q[(Order queue)]
  P[Dodo Payments] -->|webhook| W
  Q --> K[Single worker<br/>one job at a time]
  K --> A[Autofill: scrape site / IG<br/>brand brief]
  A --> L[LLM writes scene JSON<br/>validate, repair once, else deterministic fallback]
  L --> T[TTS: ElevenLabs, edge-tts fallback<br/>word timestamps set beat durations]
  T --> R{Lambda enabled and healthy?}
  R -->|yes| AL[Remotion on AWS Lambda]
  R -->|error / over cost cap| VR[Remotion render server on VPS]
  AL --> QC
  VR --> QC[Video QC: blank frames, long holds,<br/>clipped / overlapping text via OCR]
  QC -->|fail| RR[One fixed re-render] --> D
  QC -->|pass| D[Delivery]
  D --> DL[Download page + email]
  D --> CSV[CSV export for schedulers]
  D --> WH[HMAC-signed webhook<br/>3 retries] --> N8N[Customer's Zapier / Make / n8n]
```

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

- **Backend:** Python 3 (aiohttp web app + a separate worker process), SQLite, systemd units, Caddy reverse proxy
- **LLM / audio:** OpenAI-compatible text models via a small HTTP proxy, ElevenLabs TTS with word timestamps, edge-tts fallback, ffmpeg for audio mix
- **Rendering:** Remotion 4 (React) — 13 scene types and 9 transitions, driven entirely by JSON props; Node render server for the VPS path; Remotion Lambda (boto3 + `remotion-lambda`) for the cloud path
- **QC:** frame sampling + OCR + layout-hold detection (Python, Pillow, numpy)
- **Payments:** Dodo Payments (card checkout, signed webhooks); credit packs and per-item purchases
- **Frontend:** server-rendered HTML + vanilla JS, custom navy/gold design system (`app/web/_luxury.css`)
- **Infra:** AWS Lambda + S3 (least-privilege IAM policies in [infra/aws-iam](infra/aws-iam)), a single small VPS

## Key engineering decisions

- **Lambda first, VPS as safety net.** `motion.render_remote` tries Remotion Lambda when `video.lambda.enabled` is true. Any Lambda error, or a render whose reported cost exceeds `max_usd_per_render`, falls back to the VPS renderer, so a misconfigured AWS account cannot fail a paid order. Assets are uploaded to S3 and passed as presigned URLs.
- **The LLM never writes code or layout, only validated JSON.** The scene spec is validated against the scene library, repaired once, and otherwise replaced by a deterministic fallback spec. Variety is enforced against a brand's recent videos.
- **QC loop before delivery.** Sampled frames are checked for blank runs, layouts that hold too long, and text that is clipped or overlapping (OCR). On failure the video is re-rendered once with fixes; the better render is kept. It never blocks delivery.
- **One job at a time, resource-capped.** The worker runs under its own systemd slice (memory / CPU limits) so rendering cannot starve the web app on a small VPS.
- **HMAC-signed webhooks with retries.** Order-complete events are POSTed with `X-Sahira-Signature: sha256=<hmac of "timestamp.body">`, a delivery id and timestamp; 1 try + 3 retries (10 s, 60 s, 300 s), redirects never followed, delivery log per account. A free n8n template that verifies the signature is in [infra/n8n](infra/n8n).
- **No social-token storage, by design.** Sahira never posts to social networks and never holds customers' tokens. It exposes a CSV export and the signed webhook, and the customer connects their own scheduler. That removes a whole class of security and platform-review risk.
- **Anti-bot without a captcha.** A hidden honeypot field plus a signed form token that must be at least 3 seconds old (and expires), instead of a visible challenge.

![Order form (no captcha)](docs/screenshots/order-form-no-captcha.png)
![Automation options](docs/screenshots/automation-options.png)

## Measured performance

From my own test renders of the same 30–35 s, 1080×1920 short:

| | VPS (2 threads) | AWS Lambda (warm) |
|---|---|---|
| Render step | ~145 s | ~35 s |
| Cost | server already paid for | ~$0.01 per render |

The remaining steps (LLM, TTS, site capture, QC) still run on the VPS, so end-to-end time improves less than the render step alone. Lambda also removes the queue-stacking problem, since renders run in parallel. Side-by-side output parity check: [docs/screenshots/lambda-vs-vps-parity.jpg](docs/screenshots/lambda-vs-vps-parity.jpg).

## Repository layout

```
app/        Python backend + web UI (api, worker, pipeline, payments, automation, QC, tests)
renderer/   Remotion project (scenes, transitions, QC helpers) + Node render server
infra/      systemd units, Caddy example, IAM policies, n8n template (all placeholders)
docs/       architecture notes, screenshots, logos
```

## Local setup

```bash
# backend
cd app
python3 -m venv venv && . venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json     # prices, models, video settings
cp shop.env.example shop.env           # fill in secrets; PAYMENT_MODE=mock needs none
python app.py                          # web on :8105
python worker.py                       # in a second terminal

# renderer (VPS path)
cd ../renderer
npm install
cp .env.example .env
npm start                              # render server on :3005
```

LLM calls go through an HTTP proxy configured with `SHOP_PROXY_URL` (any endpoint that accepts the request shape in `core.py`); swapping in a direct provider client is a small change. To use Lambda: deploy a Remotion Lambda function and site (`npx remotion lambda ...`), attach the policies in `infra/aws-iam`, put the AWS keys in `shop.env`, and set `video.lambda.enabled` to `true` in `config.json`.

Tests: `cd app && cp config.example.json config.json && SHOP_DATA_DIR=/tmp/rachel-test-x python -m pytest tests/<file>.py` (run files separately; the isolation guard requires `rachel-test-`-style data dirs). **Status:** 173 tests pass and 23 fail on this snapshot. The failures are stale tests from before the captcha removal and the Rachel→Sahira rename, plus a few tests that expected private deploy data. I left them as they are rather than hide them.

## Honest scope notes

- This is a real, deployed product, but this repo makes no claims about users, customers or revenue.
- Demo videos, example media, the production database, order data and all credentials are not in this repo. Some pages reference demo assets (`/assets/...`) that are therefore missing.
- Code comments, prompts and some UI copy are partly in Indonesian (the original market).
- The repository was scrubbed of secrets and personal data and published with a fresh git history.

## License

MIT for this code (see [LICENSE](LICENSE)). **Remotion** has its own license: it is free for individuals and small companies, but a company license is required for larger organizations. Check https://www.remotion.dev/license before commercial use.
