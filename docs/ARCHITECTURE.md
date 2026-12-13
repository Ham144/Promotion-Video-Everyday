# Architecture notes

## Components

| Component | Where | Role |
|---|---|---|
| Web app | `app/app.py`, `app/web/` | Order form, storyboard preview, credits, account pages, payment/webhook endpoints |
| Worker | `app/worker.py` | Claims one job at a time from the SQLite queue; runs autofill → generation → delivery |
| Pipeline | `app/gen.py`, `motion.py`, `strategy.py`, `script_mode.py`, `brandbrief.py`, `autofill.py` | Brand brief, content strategy, LLM scene spec, validation, TTS, render orchestration |
| Lambda path | `app/lambda_render.py` | Uploads assets to S3, `renderMediaOnLambda`, polls progress, enforces a cost cap, downloads the MP4 |
| QC | `app/videoqc.py`, `renderer/src/rachel/qc/` | Blank-frame, hold-length and OCR text-collision checks |
| Payments | `app/payments.py`, `credits.py`, `subscriptions.py` | Dodo (card), Midtrans/mock providers, credit ledger |
| Automation export | `app/automation.py`, `automation_web.py` | CSV export for schedulers, per-account signed webhooks, delivery log |
| Renderer | `renderer/` | Remotion compositions (13 scene types, 9 transitions) and a Node render server |

## Order lifecycle

1. Customer submits a link (or script) → honeypot and signed-token timing check → free storyboard preview.
2. Payment (Dodo checkout or credits) → the Dodo webhook marks the order paid and enqueues it.
3. Worker: scrape site/Instagram, build brand brief, choose topic and funnel stage, ask the LLM for a **scene spec** (JSON).
4. Spec validation: schema/scene-library checks, one repair attempt, else a deterministic fallback spec. Variety rules compare against the brand's recent specs.
5. Voice-over per beat (ElevenLabs with word timestamps, edge-tts fallback); beat durations come from the real audio.
6. Render: Remotion on Lambda if enabled and healthy, otherwise the VPS render server. ffmpeg then mixes voice, ducked music and SFX.
7. QC: sampled frames → blank runs, layout holds longer than a limit, clipped/overlapping/truncated text. One fixed re-render if it fails, skipped if it would exceed the time budget.
8. Delivery: download page and email; CSV rows with suggested dates; HMAC-signed webhook with retries.

## Webhook contract

`POST <customer url>` with JSON body `{event, version, order_id, brand, source: "sahira", ...}` and headers:

- `X-Sahira-Event`, `X-Sahira-Delivery`, `X-Sahira-Timestamp`
- `X-Sahira-Signature: sha256=<hex>` where hex = HMAC-SHA256(secret, `<timestamp>.<raw body>`)

Retries: 10 s, 60 s, 300 s after failures 1–3, then marked failed. Redirects are never followed; only https targets are accepted.

## AWS

The IAM policies in `infra/aws-iam` follow Remotion's documented least-privilege set (invoke `remotion-render-*` functions, read/write `remotionlambda-*` buckets). The account IDs that appear in layer ARNs belong to Remotion/AWS, not to this project. Credentials are only read from the environment (`REMOTION_AWS_ACCESS_KEY_ID` / `REMOTION_AWS_SECRET_ACCESS_KEY`), never from code or config. Set a budget alarm before enabling Lambda.

## Known limitations

- The LLM proxy URL and the `rachel-config-bot.py` autofill helper referenced in `autofill.py` are private integrations; reimplement or point to your own.
- A QC re-render doubles the Lambda cost for that order.
- Some tests are stale (see README).
