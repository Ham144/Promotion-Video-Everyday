// Pure, testable renderer rules for RachelMotion (v5). No React here.
// 1) shot plans: no single layout holds > MAX_SHOT frames; 2) lists explode into per-item shots;
// 3) captions are hidden when they duplicate the big on-screen text of their beat.
export const MIN_SHOT = 30;
export const MAX_SHOT = 84; // 2.8s @30fps

export const normWord = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

function spoken(words, text) {
  const ks = String(text || "").split(/\s+/).map(normWord).filter((w) => w.length >= 3);
  for (const k of ks) {
    const hit = (words || []).find((w) => { const m = normWord(w[0]); return m && (m === k || (k.length >= 4 && (m.startsWith(k.slice(0, 4)) || k.startsWith(m.slice(0, 4))))); });
    if (hit) return hit[1];
  }
  return null;
}

/** Split [a,b) into equal chunks of at most MAX_SHOT frames. */
export function splitSpan(a, b, max = MAX_SHOT) {
  const k = Math.max(1, Math.ceil((b - a) / max));
  return Array.from({ length: k }, (_, j) => Math.round(a + ((b - a) * j) / k));
}

/** Generic sub-shot starts from VO phrase starts (cuts), each 40..84 frames. */
export function shotPlan(cuts, win, min = 40, max = MAX_SHOT) {
  const starts = [0];
  for (const c of (cuts || []).filter((c) => c > 0 && c < win - 24).sort((a, b) => a - b)) {
    if (c - starts[starts.length - 1] >= min) starts.push(c);
  }
  const out = [];
  starts.forEach((st, i) => out.push(...splitSpan(st, i + 1 < starts.length ? starts[i + 1] : win, max)));
  return out;
}

/**
 * List explode: header shot, then one shot per item (snapped to when the VO says it), then a recap if time remains.
 * Any segment longer than MAX_SHOT is split and the extra part gets an alternate layout (`alt: true`).
 * -> [{start, end, kind: 'head'|'item'|'recap', i?, alt?}]
 */
export function listPlan({ items, frames, lead = 0, words = [], headEnd = null, minItem = 36 }) {
  const n = items.length;
  const end = frames;
  if (!n) return splitSpan(0, end).map((s, j, a) => ({ start: s, end: a[j + 1] || end, kind: "head", alt: j > 0 }));
  const lastWord = words.length ? words[words.length - 1][1] : end - 20;
  let h = headEnd != null ? headEnd : Math.round(lead + Math.min(48, Math.max(26, (lastWord - lead) * 0.2)));
  h = Math.max(lead + 18, Math.min(h, end - n * minItem));
  // even targets over [h, voEnd], snapped to VO mentions when close
  const voEnd = Math.min(end - 10, Math.max(h + n * minItem, lastWord + 6));
  const span = (voEnd - h) / n;
  const starts = [];
  for (let i = 0; i < n; i++) {
    const even = h + span * i;
    const t = spoken(words, items[i]);
    let s = t != null && Math.abs(t - 3 - even) <= span * 0.6 ? t - 3 : even;
    if (i === 0) s = headEnd != null ? h : Math.min(s, h + span * 0.5); // explicit head end (e.g. before->after flip) is a hard cut
    s = Math.max(s, i ? starts[i - 1] + minItem : lead + 18);
    starts.push(Math.round(Math.min(s, end - (n - i) * minItem)));
  }
  starts[0] = Math.max(lead + 18, starts[0]);
  const segs = [{ start: 0, end: starts[0], kind: "head" }];
  starts.forEach((s, i) => segs.push({ start: s, end: i + 1 < n ? starts[i + 1] : end, kind: "item", i }));
  // recap if the last item would hold too long
  const last = segs[segs.length - 1];
  if (last.end - last.start > MAX_SHOT) {
    const cut = last.start + Math.max(minItem + 12, Math.round((last.end - last.start) * 0.5));
    segs.push({ start: cut, end: last.end, kind: "recap" });
    last.end = cut;
  }
  const out = [];
  for (const sg of segs) {
    splitSpan(sg.start, sg.end).forEach((s, j, a) => out.push({ ...sg, start: s, end: a[j + 1] || sg.end, alt: j > 0 }));
  }
  return out;
}

export const segAt = (plan, frame) => {
  let k = 0;
  for (let i = 0; i < plan.length; i++) if (frame >= plan[i].start) k = i;
  return { ...plan[k], k, since: frame - plan[k].start };
};

/** Big on-screen words of a beat (headline/items/titles) used for caption de-dup. */
export function screenTexts(beat) {
  const parts = [beat.text, beat.headline, beat.eyebrow, beat.label, beat.sub, beat.action, beat.price];
  for (const k of ["items", "steps"]) if (Array.isArray(beat[k])) parts.push(...beat[k]);
  for (const k of ["before", "after"]) if (beat[k]) parts.push(beat[k].title, ...(beat[k].points || []));
  return parts.filter(Boolean).map(String);
}
export function screenWords(beat) {
  return new Set(screenTexts(beat).join(" ").split(/\s+/).map(normWord).filter(Boolean));
}

/* ---- caption normalisation: spoken prices/slang -> the form shown on screen ---- */
const UNIT = { rb: 1e3, ribu: 1e3, k: 1e3, jt: 1e6, juta: 1e6 };
function num(str) {
  const s = String(str);
  // "49.000" / "1.500.000" = thousands dots; "49,5" = decimal comma
  const n = /^\d{1,3}(\.\d{3})+$/.test(s) ? Number(s.replace(/\./g, "")) : Number(s.replace(/\./g, "").replace(",", "."));
  return Number.isFinite(n) ? n : null;
}
/** Prices visible on screen -> Map(value -> display text), e.g. 49000 -> "Rp49rb". */
export function screenPrices(texts) {
  const out = new Map();
  const re = /rp\.?\s?(\d[\d.,]*)\s?(rb|ribu|k|jt|juta)?\b/gi;
  for (const t of texts || []) {
    let m;
    while ((m = re.exec(String(t)))) {
      const n = num(m[1]);
      if (n == null) continue;
      out.set(n * (UNIT[(m[2] || "").toLowerCase()] || 1), m[0].replace(/\s+$/, ""));
    }
  }
  return out;
}
const SLANG = { cuman: "cuma", cumak: "cuma", gratiss: "gratis" };
/** Rewrite caption words so spoken prices ("cuman 49.000", "49 ribu") read like the on-screen form ("cuma Rp49rb"). */
export function normalizeCaptionWords(words, texts) {
  const prices = screenPrices(texts);
  const shown = new Set((texts || []).join(" ").split(/\s+/).map(normWord).filter(Boolean));
  const out = [];
  const ws = words || [];
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i];
    const raw = String(w.t);
    const m = /^(.*?)([.,!?;:…]*)$/.exec(raw);
    let core = m[1];
    let punct = m[2];
    const low = core.toLowerCase();
    if (SLANG[low] && shown.has(SLANG[low])) { out.push({ ...w, t: (core[0] === core[0].toUpperCase() ? SLANG[low][0].toUpperCase() + SLANG[low].slice(1) : SLANG[low]) + punct }); continue; }
    if (prices.size) {
      let j = i;
      let hasRp = false;
      let c = low;
      if (/^rp\.?$/.test(c) && ws[i + 1]) { hasRp = true; j = i + 1; const m2 = /^(.*?)([.,!?;:…]*)$/.exec(String(ws[j].t)); c = m2[1].toLowerCase(); punct = m2[2]; }
      const pm = /^(rp\.?)?(\d[\d.,]*?)(rb|ribu|k|jt|juta)?$/.exec(c);
      if (pm) {
        let unit = pm[3] || "";
        let k = j;
        if (!unit && !punct && ws[j + 1]) {
          const m3 = /^(.*?)([.,!?;:…]*)$/.exec(String(ws[j + 1].t));
          if (UNIT[m3[1].toLowerCase()]) { unit = m3[1].toLowerCase(); punct = m3[2]; k = j + 1; }
        }
        const n = num(pm[2]);
        const val = n == null ? null : n * (UNIT[unit] || 1);
        if (val != null && prices.has(val) && (unit || hasRp || pm[1] || val >= 1000)) {
          out.push({ ...w, t: prices.get(val) + punct });
          i = k;
          continue;
        }
      }
    }
    out.push(w);
  }
  return out;
}

/** Hide a caption phrase when >= ratio of its words are already big on screen in that beat. */
export function isDuplicateCaption(phraseWords, beat, ratio = 0.6) {
  const ws = (phraseWords || []).map((w) => normWord(w.t != null ? w.t : w)).filter(Boolean);
  if (ws.length < 2 || !beat) return false;
  const sw = screenWords(beat);
  const hit = ws.filter((w) => sw.has(w) || [...sw].some((s) => s.length >= 5 && w.length >= 5 && (s.startsWith(w.slice(0, 5)) || w.startsWith(s.slice(0, 5))))).length;
  return hit / ws.length >= ratio;
}
