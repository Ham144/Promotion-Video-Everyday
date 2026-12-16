# Rachel: moving video rendering to AWS Lambda (Remotion Lambda)

Status (11 Dec 2026): **plan + code path only, flag OFF.** No AWS resources were created and no AWS credentials were read or used.

## Why
Today a short takes about 3.5–4 minutes end to end on the VPS (test order RCH-261211-W5XYGWXA: render 144s, motion step 221s, whole order 257s incl. carousel). Renders run one at a time, so a queue of 5 orders means the 5th customer waits about 20 minutes.
Remotion Lambda splits the frames across many Lambda functions in parallel.

| | VPS today | Lambda (expected) |
|---|---|---|
| Render step only (30–35s video) | 65–145s | ~15–30s |
| Whole short (LLM + TTS + render + QC) | ~110–225s | ~60–100s |
| Parallel orders | 1 at a time | many at once (concurrency limit 1000 by default; new accounts may get 10, ask AWS for more) |

LLM, TTS, site capture and QC still run on the VPS, so the total gain is about 2x, not 10x. The big win is that a queue no longer stacks up.

## Cost per render (Lambda only)
- Remotion's published examples: ~$0.001 for a tiny video, ~$0.017–0.021 for a 1-minute video with embedded video.
- Rachel shorts are 25–35s, 1080x1920, mostly motion graphics: **estimate $0.005–0.02 per render**, plus S3 storage and transfer (cents per month at our volume) and CloudWatch logs (keep retention at 3–7 days).
- Lambda always-free tier (1M requests + 400,000 GB-seconds per month) covers roughly 500+ renders per month before any credit is used.
- The code caps each render: `video.lambda.max_usd_per_render` (default $0.05). Above that it aborts and falls back to the VPS.

## AWS free credits: read this before signing up
- New AWS "Free plan": $100 signup credit + up to $100 more for completing activities. Credits expire 12 months after account creation.
- **On the Free plan the account is closed after 6 months or when the credits run out, unless you upgrade to the Paid plan.** Upgrade before relying on it for paid orders.
- Finding: an AWS account with Remotion Lambda already seems to exist in **ap-southeast-1** (S3 site `remotionlambda-apsoutheast1-za6bwgx7e4 … /sites/rachel-renderer`, used by the old Pethalvoid `/render/video` route). Check in the AWS console whether that account is still active and which plan it is on before opening a new one. Its credentials were NOT read.
- Region: ap-southeast-1 (Singapore) is closest to the VPS and fine. Change `video.lambda.region` to match.

## Remotion license
- Free for individuals and for companies with up to 3 people. Above that: "Remotion for Automators" at $0.01 per render with a $100/month minimum.
- Rachel (owner-run, under 3 people) is covered by the free license today. Revisit if the team grows.

## Required: a budget alarm FIRST
Before turning the flag on: AWS Billing → Budgets → create a monthly cost budget, alert emails at **$5 (actual)** and **$10 (actual)**, plus a forecast alert at $10. Optionally an AWS Budgets action that denies Lambda invoke at $20.

## Setup steps (owner does steps 1–3 in AWS; about 30–45 minutes)
1. AWS account (or reuse the ap-southeast-1 one) + budget alarm above.
2. Create an IAM user for Rachel only, per Remotion's docs: `npx remotion lambda policies user` and `npx remotion lambda policies role` print the exact policies. Create role `remotion-lambda-role`. Create an access key for the user.
3. Put the key in `/home/ubuntu/rachel-shop/shop.env` (never in code or config.json):
   `REMOTION_AWS_ACCESS_KEY_ID=...` and `REMOTION_AWS_SECRET_ACCESS_KEY=...`
4. On the VPS, in the renderer project that contains the `RachelMotion` composition (same Remotion version as the renderer):
   - `npx remotion lambda functions deploy --memory=2048 --timeout=240 --disk=2048` → note the function name
   - `npx remotion lambda sites create <entry> --site-name=rachel-motion` → note the serve URL and the bucket name
5. `cd /home/ubuntu/rachel-shop && venv/bin/pip install boto3 remotion-lambda` (pin `remotion-lambda` to the same version as the Remotion npm packages).
6. config.json → `video.lambda`: set `region`, `function_name`, `serve_url`, **add `"bucket": "remotionlambda-..."`**, keep `max_usd_per_render: 0.05`. Leave `enabled: false`.
7. Staging test: one internal_demo order with `enabled: true` on a copy of the config, compare the MP4 with the VPS render (fonts, music, website screenshots, word timing). The VPS renderer reads photos, clips and music from local disk / localhost; on Lambda these must come from the presigned S3 URLs that `lambda_render.upload_assets` makes. The composition's file props must accept HTTPS URLs; confirm this in the staging test (fix the composition if needed, not server.js, which Pethalvoid shares).
8. Turn `enabled: true`, restart `rachel-shop-worker` when the queue is empty, and watch the first 10 orders (`spend` table rows with model `aws/remotion-lambda`).

## How the code behaves (already on the VPS, inactive)
- `lambda_render.py`: uploads assets to S3 with presigned URLs, calls `render_media_on_lambda`, polls progress, aborts above the cost cap, downloads the MP4, records the cost in `spend`.
- `motion.render_remote()`: only when `video.lambda.enabled` is true; **any Lambda error falls back to the VPS renderer**, so a broken AWS setup can't fail a paid order by itself.
- boto3 / remotion-lambda are imported only when the flag is on.

## Rollback
Set `video.lambda.enabled` to false and restart `rachel-shop-worker`. Nothing else changes.
