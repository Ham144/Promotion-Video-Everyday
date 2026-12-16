# Sahira dual-ICP implementation report

Date: 16 Dec 2026. Scope: the Sahira product and landing transformation. The plan file was not edited.

## What changed

Sahira is still one marketing-content engine. The landing page now has two entry workflows.

- English hero: "Create Marketing Content That Fits How Your Customers Buy."
- ICP A, indie SaaS founders, and ICP B, local and ecommerce advertisers, each with a distinct card, WHY panel, and research drawer.
- Research copy separates a source finding from Sahira's interpretation. LocaliQ 2026 figures are cited from the 16 Nov 2026 report. The LocaliQ resource page currently advertises a 2027 report and is not used as the 2026 findings. Databox 67.55% is attributed to 95 advertiser respondents, not a guarantee. The Databox formats article is labeled as a 29 Mar 2023 expert roundup. Indie SaaS links are labeled secondary commentary.
- ICP A form: objective, product, URL, description, target customer, problem, capabilities, optional screenshots, optional real metrics, channel, and format. Recommendations follow the objective. Video remains selectable.
- ICP B form: campaign goal, business, URL, category, offer, photos, optional real reviews, brand colors, channel, and format. Review Showcase stays disabled until reviews are pasted, and the API rejects a review order with no reviews.
- `icp_context` is stored in `package_snapshot` and `businesses.profile`. No database migration.
- Worker autofill re-applies ICP context after the profile is replaced.
- Strategy prompts follow the stated customer. ICP A copy does not assume a founder or developer audience. ICP A video is a product demo, launch, or founder-led video, not a local retail template. ICP B video is native 9:16. Metrics and reviews are used only when the user supplied them.
- Carousel renderer can frame a product screenshot without stretching it, and can draw a supplied review quote.
- New formats map onto existing prices: image and copy packs use the carousel SKU ($2.99 / 20 credits); video uses the short SKU ($4.99 / 50 credits). A static ad is exported as `static/adNN.png`. Copy packs write `copy/founder_copy.txt`.
- Demo and sample media are served from `/mulai/cdn/landing/...`, fetched from R2 bucket `promotion-video-everyday`, with origin fallback.

## What was preserved

Checkout remains Dodo USD. Credit packs, credit costs, Meta Pixel, and UTM capture are unchanged. The free preview follows the chosen formats. Script mode remains a collapsed video alternative. `~/pethalvoid/renderer.pethalvoid.com` was not moved. Config bot and media helper now live in `~/rachel-shop/tools/`. Compatibility wrappers remain at the old home paths.

## Verification

- `https://sahira.pethalvoid.com/mulai` returns the new hero, both workflows, and CDN media. `/mulai/cdn/landing/demo/tallybird/poster.jpg` returned a 540x960 JPEG.
- Desktop and 390px journeys: ICP card, WHY panel, research drawer, SaaS form, launch objective recommending carousel + video + copy, video override updating checkout to $7.98, local form, and Review Showcase disabled until reviews are pasted.
- API: a review order with no reviews returns the review error and does not create checkout.
- `tests/test_icp.py`: 11 tests, all passing.
- Full suite after the change: 245 tests, 11 failures, 9 errors. The same failures were already present on the previous tree, except the credits page assertion, which now passes after matching the current landing copy. Remaining failures are the known form-token checks (captcha is off, tests still send only captcha fields), publish/n8n gates, and the video-failure WhatsApp assertion.

## Remaining limits

- Public R2/CDN hostname is not available. Delivery goes through the shop proxy `/mulai/cdn`.
- The free preview follows the chosen formats: slides when video is not selected, a 9:16 storyboard when video is selected, and both when the brief asks for both.
- A screenshot showcase uses uploaded screenshots only. If none were uploaded, the preview and the paid pack say so and do not invent a product interface.
- Copy and outreach drafts are written after payment when those formats were selected.
- Review showcases quote only reviews the customer pasted.
