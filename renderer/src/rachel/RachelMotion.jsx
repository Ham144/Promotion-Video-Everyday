// RachelMotion v3: renders strictly from a validated scene spec (beats with frame counts) produced by rachel-shop.
// Beats overlap by 2*HALF frames so every cut is a real transition (no blank frames). Audio is mixed by the shop.
import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { SCENES, setUiLang } from "./scenes";
import { shotPlan, isDuplicateCaption, normalizeCaptionWords, screenTexts } from "./rules.mjs";
export { shotPlan };
import { Explainer } from "./Explainer";
import { ANTON, SERIF, FONT_STACK, W, H, clamp, ease, fam, fitText, lookOf, LOOKS, SafeText, SceneBackground, useFontsReady } from "./ui";

export const RM_FPS = 30;
export const RM_MAX_FRAMES = 45 * RM_FPS;
const HALF = 7;

const DEFAULT_PALETTE = {
  bg: "#121218", bg2: "#1b1426", surface: "#ffffff", surface2: "#f1f0f5", surfaceText: "#15151c", surfaceMuted: "#6b6b78",
  text: "#ffffff", muted: "#c9c9d6", accent: "#ff2e88", onAccent: "#ffffff", accent2: "#ffc53d", onAccent2: "#15151c",
  success: "#1fae66", danger: "#e5484d", isDark: true,
};

export function beatTimeline(beats) {
  let from = 0;
  return (beats || []).map((b) => {
    const frames = Math.max(30, Math.round(Number(b.frames) || 90));
    const o = { ...b, from, frames };
    from += frames;
    return o;
  });
}
export function calculateRachelMotionMetadata({ props }) {
  const tl = beatTimeline(props.beats);
  const total = tl.reduce((a, b) => a + b.frames, 0);
  return { durationInFrames: Math.max(30, Math.min(RM_MAX_FRAMES, total)), fps: RM_FPS, width: W, height: H };
}

/* ---------------------------------------------------------- transitions */
// p: 0..1 progress of the cut window. Returns style for the incoming (in) or outgoing (out) layer.
function tStyle(kind, p, dir, role) {
  const e = p;
  const blurMid = Math.sin(Math.PI * e) * 26;
  switch (kind) {
    case "whip": {
      const x = role === "in" ? (1 - e) * W * dir : -e * W * dir;
      return { transform: `translateX(${x}px) skewX(${-dir * Math.sin(Math.PI * e) * 8}deg)`, filter: blurMid > 1 ? `blur(${blurMid}px)` : undefined };
    }
    case "push": {
      const y = role === "in" ? (1 - e) * H : -e * H * 0.45;
      return { transform: `translateY(${y}px) scale(${role === "out" ? 1 - 0.1 * e : 1})`, filter: role === "out" && e > 0 ? `brightness(${1 - 0.4 * e})` : undefined };
    }
    case "zoomblur":
      return role === "in"
        ? { transform: `scale(${1.5 - 0.5 * e})`, opacity: interpolate(e, [0, 0.5], [0, 1], clamp), filter: (1 - e) * 22 > 1 ? `blur(${(1 - e) * 22}px)` : undefined }
        : { transform: `scale(${1 + 0.6 * e})`, opacity: interpolate(e, [0.5, 1], [1, 0], clamp), filter: e * 22 > 1 ? `blur(${e * 22}px)` : undefined };
    case "punch":
      return role === "in"
        ? { transform: `scale(${interpolate(e, [0, 0.5, 1], [1.35, 1.35, 1])}) rotate(${interpolate(e, [0, 0.5, 1], [dir * 4, dir * 4, 0])}deg)`, opacity: e >= 0.5 ? 1 : 0 }
        : { transform: `scale(${1 + 0.25 * e})`, opacity: e < 0.5 ? 1 : 0 };
    case "circle":
      return role === "in" ? { clipPath: `circle(${e * 125}% at ${dir > 0 ? 75 : 25}% 60%)` } : { transform: `scale(${1 + 0.08 * e})` };
    case "shape":
      return role === "in"
        ? { clipPath: dir > 0 ? `polygon(${(1 - e) * 160 - 30}% 0, 130% 0, 130% 100%, ${(1 - e) * 160 - 60}% 100%)` : `polygon(-30% 0, ${e * 160 - 30}% 0, ${e * 160}% 100%, -30% 100%)` }
        : { transform: `translateX(${-dir * e * 180}px)` };
    case "rect":
      return role === "in" ? { clipPath: `inset(${(1 - e) * 100}% 0 0 0)`, transform: `translateY(${(1 - e) * 120}px)` } : { transform: `translateY(${-e * 260}px)`, filter: e > 0 ? `brightness(${1 - 0.35 * e})` : undefined };
    case "stripes": {
      // graphic stripe wipe: diagonal bars grow until they cover the frame
      const w = Math.max(0.001, e) * 140;
      const m = `repeating-linear-gradient(-28deg, #000 0 ${w}px, transparent ${w}px 140px)`;
      return role === "in"
        ? { WebkitMaskImage: e >= 1 ? undefined : m, maskImage: e >= 1 ? undefined : m, transform: `translateX(${(1 - e) * 60 * dir}px)` }
        : { transform: `scale(${1 + 0.2 * e})`, filter: e > 0 ? `blur(${e * 10}px)` : undefined };
    }
    case "crosszoom":
    default:
      return role === "in" ? { opacity: e, transform: `scale(${0.9 + 0.1 * e})` } : { opacity: 1 - e * 0.6, transform: `scale(${1 + 0.12 * e})` };
  }
}
function ShapeBand({ p, dir, palette }) {
  // colored band riding the leading edge of a "shape" transition
  if (p <= 0 || p >= 1) return null;
  const x = dir > 0 ? (1 - p) * 160 - 30 : p * 160 - 30;
  return <AbsoluteFill style={{ clipPath: dir > 0 ? `polygon(${x - 14}% 0, ${x}% 0, ${x - 30}% 100%, ${x - 44}% 100%)` : `polygon(${x}% 0, ${x + 14}% 0, ${x + 44}% 100%, ${x + 30}% 100%)`, background: palette.accent2 || palette.accent }} />;
}

/* ------------------------------------------------------- camera shots */
// A long beat is split into 2-3 sub-shots that start on VO phrase starts (beat.cuts); each shot gets a distinct
// framing (snap zoom/offset/tilt) and scenes may switch layout per shot. Shots are 40..84 frames (<= 2.8s).
// shotPlan lives in rules.mjs (pure + unit-tested); re-exported above.
const FRAMINGS = [[1, 0, 0, 0], [1.1, 0, 30, 0], [1.06, -22, -6, -1.2], [1.1, 0, 14, 1], [1.05, 22, 24, 0.7]];
// Renderer rule (v5): camera re-framing only for scenes whose layout cannot be re-composed per shot.
// Scenes that explode into their own layout shots (lists, hook, before/after, showcase, footage, cta) only drift.
const CAMERA_SHOT_TYPES = new Set(["stat", "quote", "statement"]);
function camera(frame, beat, idx) {
  const shots = CAMERA_SHOT_TYPES.has(beat.type) ? beat.shots || [0] : [0];
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  const since = frame - shots[k];
  // v8: scenes that re-compose per shot only drift - no static 1.05-1.1 framing zoom that pushed left-aligned
  // headlines (70px margin) off the frame edge once combined with the scene's own camera moves
  const cam = CAMERA_SHOT_TYPES.has(beat.type);
  const cur = cam ? FRAMINGS[(k + idx * 2) % FRAMINGS.length] : FRAMINGS[0];
  const prev = k === 0 || !cam ? cur : FRAMINGS[(k - 1 + idx * 2) % FRAMINGS.length];
  const t = k === 0 ? 1 : ease(since, 0, 4); // near-cut snap to the new framing
  const mix = (a, b) => a + (b - a) * t;
  const punch = k === 0 ? 0 : Math.sin(Math.min(1, since / 10) * Math.PI) * 0.025;
  // continuous idle drift so no frame is ever still
  const dx = Math.sin(frame / 19 + idx) * 12;
  const dy = Math.cos(frame / 23 + idx * 2) * 14;
  const dr = Math.sin(frame / 31 + idx) * 0.35;
  const push = 1 + 0.03 * Math.min(1, (CAMERA_SHOT_TYPES.has(beat.type) ? since : frame % 84) / 84);
  return `translate(${mix(prev[1], cur[1]) + dx}px, ${mix(prev[2], cur[2]) + dy}px) rotate(${mix(prev[3], cur[3]) + dr}deg) scale(${(mix(prev[0], cur[0]) + punch) * push})`;
}

// Renderer rule (v5): leaving real footage/photo showcase always uses a graphic transition (stripe wipe for bold, zoom blur otherwise).
const isClip = (b) => b && (b.type === "footage" || b.type === "showcase");
export function transKind(L, look, from, to) {
  if (isClip(from) && to && !isClip(to)) return look === "bold" ? "stripes" : "zoomblur";
  return (to && L.trans[to.transition]) || "crosszoom";
}
function Beat({ beat, prev, next, idx, total, palette, look, assets, brand, seed }) {
  const frame = useCurrentFrame(); // 0 at window start (= beat.from - lead)
  const L = lookOf(look);
  const winFrames = beat.frames + beat.lead + beat.tail;
  const dirIn = idx % 2 ? -1 : 1;
  const dirOut = (idx + 1) % 2 ? -1 : 1;
  let style = {};
  if (beat.lead > 0) {
    const p = ease(frame, 0, beat.lead * 2);
    if (p < 1) style = tStyle(transKind(L, look, prev, beat), p, dirIn, "in");
  }
  if (beat.tail > 0 && next) {
    const p = ease(frame, winFrames - beat.tail * 2, winFrames);
    if (p > 0) {
      const o = tStyle(transKind(L, look, beat, next), p, dirOut, "out");
      style = { ...style, ...o, transform: [style.transform, o.transform].filter(Boolean).join(" ") || undefined, filter: [style.filter, o.filter].filter(Boolean).join(" ") || undefined };
    }
  }
  const Scene = SCENES[beat.type] || SCENES.statement;
  const photoBg = (beat.type === "showcase" || beat.type === "footage") && beat.variant !== "frame";
  const tk = transKind(L, look, prev, beat);
  const showBand = beat.lead > 0 && (tk === "shape" || tk === "stripes");
  return (
    <AbsoluteFill style={{ ...style, overflow: "hidden" }}>
      <SceneBackground palette={palette} look={look} index={idx} seed={seed} variant={photoBg ? "photo" : "base"} gframe={frame + beat.from - beat.lead} />
      <AbsoluteFill style={{ transform: photoBg ? `translate(${Math.sin(frame / 19) * 6}px, ${Math.cos(frame / 23) * 6}px)` : camera(frame, beat, idx), transformOrigin: "50% 45%" }}>
        <AbsoluteFill style={{ transform: photoBg ? undefined : `perspective(2000px) rotateX(${Math.sin(frame / 37 + idx) * 2}deg) rotateY(${Math.cos(frame / 43 + idx * 2) * 2.4}deg)` }}>
        <Scene beat={beat} palette={palette} assets={assets} brand={brand} frames={winFrames} look={look} index={idx} total={total} />
        </AbsoluteFill>
      </AbsoluteFill>
      {showBand ? <ShapeBand p={ease(frame, 0, beat.lead * 2)} dir={dirIn} palette={palette} /> : null}
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------ captions */
// Rule v5 hides captions that duplicate on-screen text. Fix 2026-11-10: a run of back-to-back hidden phrases longer than
// maxFrames (~1.2s) read as a caption dropout mid-sentence, so such runs are captioned normally; short duplicates stay hidden.
function dupCaptionHide(phrases, tl, maxFrames) {
  const out = new Set();
  if (!Array.isArray(phrases)) return out;
  const dup = phrases.map((ph) => {
    const mid = (ph.start + ph.end) / 2;
    const owner = (tl || []).find((b) => mid >= b.from && mid < b.from + b.frames);
    return !!owner && isDuplicateCaption(ph.words, owner);
  });
  for (let i = 0; i < phrases.length; ) {
    if (!dup[i]) { i++; continue; }
    let j = i;
    while (j + 1 < phrases.length && dup[j + 1] && phrases[j + 1].start <= phrases[j].end + 2) j++;
    if (phrases[j].end - phrases[i].start <= maxFrames) for (let k = i; k <= j; k++) out.add(k);
    i = j + 1;
  }
  return out;
}
function Captions({ phrases, palette, style, hideRanges, dupHide }) {
  const frame = useCurrentFrame();
  if (!Array.isArray(phrases) || !phrases.length) return null;
  if ((hideRanges || []).some(([a, b]) => frame >= a && frame < b)) return null;
  const pi = phrases.findIndex((p) => frame >= p.start && frame < p.end);
  if (pi < 0) return null;
  const ph = phrases[pi];
  // Renderer rule (v5): never caption words that are already big on screen in this beat (see dupCaptionHide)
  if (dupHide && dupHide.has(pi)) return null;
  const local = frame - ph.start;
  const hi = palette.captionHi || palette.accent2;
  const activeIdx = ph.words.reduce((a, w, i) => (frame >= w.s ? i : a), 0);
  if (style === "pop") {
    // 1-3 words at a time, huge, punchy
    const startChunk = Math.floor(activeIdx / 3) * 3;
    const chunk = ph.words.slice(startChunk, startChunk + 3);
    const text = chunk.map((w) => w.t.toUpperCase()).join(" ");
    const { size, lines } = fitText(text, { maxWidth: 900, maxLines: 2, maxSize: 104, minSize: 56, weight: 400, family: ANTON });
    const chunkStart = chunk[0] ? chunk[0].s : ph.start;
    const s = interpolate(frame - chunkStart, [0, 3, 6], [1.35, 0.96, 1], clamp);
    let wi = startChunk;
    return (
      <div style={{ position: "absolute", left: 60, right: 60, top: 1450, display: "flex", justifyContent: "center", transform: `scale(${s}) rotate(-2deg)` }}>
        <div style={{ textAlign: "center", fontFamily: fam(ANTON), fontSize: size, lineHeight: 1.05, color: "#fff", WebkitTextStroke: "10px #000", paintOrder: "stroke fill", textShadow: "0 8px 0 rgba(0,0,0,0.85)" }}>
          {lines.map((l, li) => (
            <div key={li}>{l.split(" ").map((w, k) => { const i = wi++; return <span key={k} style={{ color: i === activeIdx ? hi : "#fff" }}>{w}{" "}</span>; })}</div>
          ))}
        </div>
      </div>
    );
  }
  if (style === "lower") {
    const text = ph.words.map((w) => w.t).join(" ");
    const { size } = fitText(text, { maxWidth: 900, maxLines: 2, maxSize: 54, minSize: 38, weight: 700 });
    return (
      <>
        <div style={{ position: "absolute", left: 0, right: 0, top: 1360, height: 560, background: "linear-gradient(180deg, transparent, rgba(0,0,0,0.55))" }} />
        <div style={{ position: "absolute", left: 84, right: 84, top: 1470, display: "flex", gap: 22 }}>
          <div style={{ width: 6, background: hi, borderRadius: 3, transformOrigin: "top", transform: `scaleY(${interpolate(local, [0, 6], [0, 1], clamp)})` }} />
          <div style={{ fontFamily: FONT_STACK, fontWeight: 700, fontSize: size, lineHeight: 1.25, color: "#fff", textShadow: "0 2px 12px rgba(0,0,0,0.6)" }}>
            {ph.words.map((w, i) => {
              const on = frame >= w.s;
              return <span key={i} style={{ display: "inline-block", marginRight: size * 0.25, opacity: on ? 1 : 0.35, transform: `translateY(${on ? interpolate(frame - w.s, [0, 4], [10, 0], clamp) : 10}px)`, color: i === activeIdx ? hi : "#fff" }}>{w.t}</span>;
            })}
          </div>
        </div>
      </>
    );
  }
  // box: karaoke, words pop in as spoken, active word on an accent pill
  const text = ph.words.map((w) => w.t).join(" ");
  const { size } = fitText(text, { maxWidth: 880, maxLines: 2, maxSize: 58, minSize: 40, weight: 800 });
  const s = interpolate(local, [0, 4], [0.85, 1], clamp);
  return (
    <div style={{ position: "absolute", left: 80, right: 80, top: 1460, display: "flex", justifyContent: "center" }}>
      <div style={{ textAlign: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: size, lineHeight: 1.3, color: "#fff", transform: `scale(${s})`, maxWidth: 920, padding: "14px 22px", borderRadius: 26, background: "rgba(16,16,22,0.86)" }}>
        {ph.words.map((w, i) => {
          const on = frame >= w.s;
          const act = i === activeIdx;
          return (
            <span key={i} style={{ display: "inline-block", padding: "0 8px", margin: "0 1px", borderRadius: 12, background: act ? palette.accent : "transparent", color: act ? palette.onAccent : "#fff", opacity: on ? 1 : 0.4, transform: `scale(${act ? interpolate(frame - w.s, [0, 3, 6], [1.18, 1.05, 1.05], clamp) : 1})` }}>{w.t}</span>
          );
        })}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ progress */
function Progress({ tl, palette, style, brand }) {
  const frame = useCurrentFrame();
  if (style === "none") return null;
  const cur = tl.findIndex((b) => frame >= b.from && frame < b.from + b.frames);
  if (style === "counter") {
    const p = interpolate(frame, [0, tl[tl.length - 1].from + tl[tl.length - 1].frames], [0, 1], clamp);
    return (
      <div style={{ position: "absolute", left: 84, right: 84, top: 140, display: "flex", alignItems: "center", gap: 20, fontFamily: fam(SERIF), color: palette.text }}>
        <div style={{ fontSize: 40, fontStyle: "italic" }}>{String(Math.max(0, cur) + 1).padStart(2, "0")}</div>
        <div style={{ flex: 1, height: 2, background: palette.isDark ? "rgba(255,255,255,0.25)" : "rgba(0,0,0,0.18)" }}>
          <div style={{ width: `${p * 100}%`, height: "100%", background: palette.text }} />
        </div>
        <div style={{ fontSize: 30, opacity: 0.6 }}>{String(tl.length).padStart(2, "0")}</div>
      </div>
    );
  }
  return (
    <div style={{ position: "absolute", top: 140, left: 84, right: 84, display: "flex", gap: 10 }}>
      {tl.map((b, i) => {
        const p = interpolate(frame, [b.from, b.from + b.frames], [0, 1], clamp);
        return (
          <div key={i} style={{ flex: 1, height: 8, borderRadius: 4, background: palette.isDark ? "rgba(255,255,255,0.22)" : "rgba(0,0,0,0.14)", overflow: "hidden" }}>
            <div style={{ width: `${p * 100}%`, height: "100%", background: palette.accent }} />
          </div>
        );
      })}
    </div>
  );
}

export const RachelMotion = (props) => {
  setUiLang(props.lang);
  useFontsReady();
  const palette = { ...DEFAULT_PALETTE, ...(props.palette || {}) };
  const look = LOOKS[props.look] ? props.look : "device";
  const L = lookOf(look);
  const tl = beatTimeline(props.beats);
  // Nov 22 2026: calm VO-cued explainer style (pethalvoid B2B educational videos), opt-in via props.mode
  if (props.mode === "explainer") return <Explainer tl={tl} props={props} />;
  const total = tl.length ? tl[tl.length - 1].from + tl[tl.length - 1].frames : 30;
  // v8: website screenshots arrive as photos with a "site_" id prefix; they feed WebsiteScene only (never decorative photos)
  const rawAssets = props.assets || {};
  const sitePhotos = {}, photos = {};
  for (const [id, url] of Object.entries(rawAssets.photos || {})) (id.startsWith("site_") ? sitePhotos : photos)[id] = url;
  const site = {};
  for (const [key, meta] of Object.entries(props.siteMeta || {})) if (sitePhotos[meta.id]) site[key] = { url: sitePhotos[meta.id], w: meta.w, h: meta.h };
  const assets = { ...rawAssets, photos, site };
  const brand = props.brand || { name: "" };
  const hide = tl.filter((b) => b.hideCaptions).map((b) => [b.from, b.from + b.frames]);
  const capStyle = props.captionStyle || L.caption;
  // Renderer rule (v6): spoken prices/slang in captions are rewritten to the on-screen form ("cuman 49.000" -> "cuma Rp49rb")
  const allText = tl.flatMap((b) => screenTexts(b));
  const captions = Array.isArray(props.captions) ? props.captions.map((ph) => ({ ...ph, words: normalizeCaptionWords(ph.words || [], allText) })) : props.captions;
  const progStyle = props.progressStyle || L.progress;
  // Fix 2026-11-11: QC still read hidden short duplicates (e.g. "see the price") as caption dropouts, so every spoken phrase is captioned.
  const dupHide = dupCaptionHide(captions, tl, 0);
  return (
    <AbsoluteFill style={{ background: palette.bg, fontFamily: FONT_STACK }}>
      {tl.map((b, i) => {
        const lead = i === 0 ? 0 : HALF;
        const tail = i === tl.length - 1 ? 0 : HALF;
        const start = b.from - lead;
        // scene-local VO timing: shift beat-relative frames by the lead
        const words = Array.isArray(b.words) ? b.words.map((w) => [w[0], w[1] + lead]) : [];
        const cuts = Array.isArray(b.cuts) ? b.cuts.map((c) => c + lead) : [];
        const beat = { ...b, lead, tail, words, cuts, shots: shotPlan(cuts, b.frames + lead + tail) };
        return (
          <Sequence key={i} from={start} durationInFrames={b.frames + lead + tail} premountFor={20}>
            <SafeText.Provider value={!!b.safe}>
              <Beat beat={beat} prev={tl[i - 1]} next={tl[i + 1]} idx={i} total={tl.length} palette={palette} look={look} assets={assets} brand={brand} seed={Number(props.seed) || 0} />
            </SafeText.Provider>
          </Sequence>
        );
      })}
      <Progress tl={tl} palette={palette} style={progStyle} brand={brand} />
      <Captions phrases={captions} palette={palette} style={capStyle} hideRanges={hide} dupHide={dupHide} />
    </AbsoluteFill>
  );
};
