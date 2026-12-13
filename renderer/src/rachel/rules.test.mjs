// node --test src/rachel/rules.test.mjs   (not bundled; pure rule tests)
import test from "node:test";
import assert from "node:assert/strict";
import { listPlan, shotPlan, isDuplicateCaption, MAX_SHOT, splitSpan } from "./rules.mjs";

const maxLen = (plan) => Math.max(...plan.map((s) => s.end - s.start));

test("shotPlan never exceeds MAX_SHOT", () => {
  for (const win of [60, 150, 240, 400]) {
    const s = shotPlan([50, 70, 200], win);
    const lens = s.map((x, i) => (s[i + 1] || win) - x);
    assert.ok(Math.max(...lens) <= MAX_SHOT, `${win}: ${lens}`);
  }
});

test("list explodes into one shot per item, ordered, none longer than 2.8s", () => {
  for (const frames of [120, 180, 260, 400]) {
    for (const n of [1, 2, 3, 4]) {
      const items = Array.from({ length: n }, (_, i) => `item nomor ${i}`);
      const plan = listPlan({ items, frames, lead: 7 });
      const itemShots = plan.filter((s) => s.kind === "item" && !s.alt).map((s) => s.i);
      assert.deepEqual(itemShots, items.map((_, i) => i), `${frames}/${n}`);
      assert.ok(maxLen(plan) <= MAX_SHOT, `${frames}/${n} max ${maxLen(plan)}`);
      assert.equal(plan[0].start, 0);
      assert.equal(plan[plan.length - 1].end, frames);
      for (let i = 1; i < plan.length; i++) assert.equal(plan[i].start, plan[i - 1].end);
    }
  }
});

test("item shot snaps to VO mention", () => {
  const words = [["Suka", 10], ["bingung", 20], ["edit", 30], ["sendiri,", 40], ["nggak", 60], ["ada", 66], ["ide,", 72], ["atau", 90], ["mahal?", 100]];
  const plan = listPlan({ items: ["Edit sendiri lama", "Bingung konsep", "Harga mahal"], frames: 160, lead: 7, words });
  const i2 = plan.find((s) => s.kind === "item" && s.i === 2);
  assert.ok(i2.start >= 95 && i2.start <= 106, JSON.stringify(plan)); // said at 100; min item length may push it a few frames
});

test("caption duplicating the on-screen headline is hidden, others kept", () => {
  const beat = { text: "Sabun alami, sentuhan tradisi unik!" };
  assert.equal(isDuplicateCaption([{ t: "Sabun" }, { t: "alami" }, { t: "dengan" }], beat), true);
  assert.equal(isDuplicateCaption([{ t: "dibuat" }, { t: "di" }, { t: "Bekasi" }], beat), false);
  assert.equal(isDuplicateCaption([{ t: "Sabun" }], beat), false);
});

test("splitSpan chunks", () => {
  assert.deepEqual(splitSpan(0, 100), [0, 50]);
  assert.deepEqual(splitSpan(0, 80), [0]);
});

test("explicit headEnd is a hard cut for the first item", () => {
  const plan = listPlan({ items: ["a", "b", "c"], frames: 240, lead: 7, words: [["a", 120]], headEnd: 80 });
  const first = plan.find((s) => s.kind === "item");
  assert.equal(first.start, 80);
  assert.ok(plan.every((s) => s.end - s.start <= 84));
});

import { normalizeCaptionWords, screenPrices } from "./rules.mjs";
test("captions: spoken prices and slang follow the on-screen form", () => {
  const W = (s) => s.split(" ").map((t, i) => ({ t, s: i * 5 }));
  const screen = ["Video promo cuma Rp49rb"];
  assert.equal(screenPrices(screen).get(49000), "Rp49rb");
  const j = (ws) => normalizeCaptionWords(W(ws), screen).map((w) => w.t).join(" ");
  assert.equal(j("cuman 49.000 aja!"), "cuma Rp49rb aja!");
  assert.equal(j("cuma Rp49 ribu!"), "cuma Rp49rb!");
  assert.equal(j("harga 49 ribu."), "harga Rp49rb.");
  assert.equal(j("Rp 49.000"), "Rp49rb");
  assert.equal(j("ada 49 varian"), "ada 49 varian"); // not a price
  assert.equal(normalizeCaptionWords(W("cuman 50.000"), screen).map((w) => w.t).join(" "), "cuma 50.000"); // different price untouched
  assert.equal(normalizeCaptionWords(W("cuman 49.000"), ["Tanpa harga"]).map((w) => w.t).join(" "), "cuman 49.000"); // no on-screen form
});
