// Rachel motion-graphic primitives v3 (RachelMotion composition only).
import React, { useEffect, useState } from "react";
import { AbsoluteFill, Easing, Img, continueRender, delayRender, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

export const W = 1080;
export const H = 1920;
export const FONT = "RachelJakarta";
export const ANTON = "RachelAnton";
export const SERIF = "RachelSerif";
export const FONT_STACK = `"${FONT}", "DM Sans", "Helvetica Neue", Arial, sans-serif`;
export const fam = (f) => `"${f}", ${f === SERIF ? "Georgia, serif" : "Arial, sans-serif"}`;
// Content safe area: keep clear of Reels/TikTok UI (top bar, right rail, bottom caption/UI).
export const SAFE = { x: 84, top: 210, bottom: 1380, width: W - 84 * 2 };
export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" };
export const EASE = Easing.bezier(0.22, 1, 0.36, 1);
export const ease = (f, a, b, from = 0, to = 1) => interpolate(f, [a, b], [from, to], { ...clamp, easing: EASE });

/* ------------------------------------------------------------------ looks */
// Three distinct layout/typography systems. Same spec + different look => clearly different video.
export const LOOKS = {
  device: { head: FONT, weight: 800, upper: false, lh: 1.04, ls: -0.025, align: "left", caption: "box", progress: "bar", italicHl: false,
    trans: { slide: "whip", slide_up: "push", scale: "zoomblur", zoom: "zoomblur", blur: "circle", wipe: "shape" } },
  bold: { head: ANTON, weight: 400, upper: true, lh: 0.98, ls: 0.005, align: "center", caption: "pop", progress: "none", italicHl: false,
    trans: { slide: "shape", slide_up: "push", scale: "punch", zoom: "whip", blur: "punch", wipe: "shape" } },
  editorial: { head: SERIF, weight: 400, upper: false, lh: 1.03, ls: -0.01, align: "left", caption: "lower", progress: "counter", italicHl: true,
    trans: { slide: "rect", slide_up: "rect", scale: "crosszoom", zoom: "crosszoom", blur: "circle", wipe: "rect" } },
};
export const lookOf = (name) => LOOKS[name] || LOOKS.device;

/* ------------------------------------------------------------------ fonts */
const FONT_FILES = [
  [FONT, "500", "normal", "PlusJakartaSans-Medium.ttf"],
  [FONT, "600", "normal", "PlusJakartaSans-SemiBold.ttf"],
  [FONT, "700", "normal", "PlusJakartaSans-Bold.ttf"],
  [FONT, "800", "normal", "PlusJakartaSans-ExtraBold.ttf"],
  [ANTON, "400", "normal", "Anton-Regular.ttf"],
  [SERIF, "400", "normal", "DMSerifDisplay-Regular.ttf"],
  [SERIF, "400", "italic", "DMSerifDisplay-Italic.ttf"],
  ["PvSerif", "300 700", "normal", "CormorantGaramond-Variable.ttf"],   // navy-gold brand (11 Dec 2026): Cormorant Garamond headlines
  ["PvCinzel", "400 900", "normal", "Cinzel-Variable.ttf"],              // Cinzel labels / wordmark
];
let fontPromise = null;
function loadFonts() {
  if (typeof document === "undefined") return Promise.resolve();
  if (!fontPromise) {
    fontPromise = Promise.all(
      FONT_FILES.map(([family, weight, style, file]) => {
        const face = new FontFace(family, `url(${staticFile("rachel/fonts/" + file)}) format("truetype")`, { weight, style });
        return face.load().then((f) => document.fonts.add(f));
      })
    ).catch(() => undefined);
  }
  return fontPromise;
}
export function useFontsReady() {
  const [handle] = useState(() => delayRender("rachel-fonts"));
  const [ready, setReady] = useState(false);
  useEffect(() => { loadFonts().then(() => setReady(true)); }, []);
  useEffect(() => { if (ready) continueRender(handle); }, [ready, handle]);
  return ready;
}

/* ------------------------------------------------------------ measuring */
let canvas = null;
export function measure(text, size, weight = 800, family = FONT, ls = 0, italic = false) {
  if (typeof document === "undefined") return String(text).length * size * 0.6;
  if (!canvas) canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  ctx.font = `${italic ? "italic " : ""}${weight} ${size}px "${family}", Arial, sans-serif`;
  return ctx.measureText(String(text)).width + ls * size * String(text).length;
}
function breakLongWord(word, size, weight, family, maxWidth, ls) {
  const parts = [];
  let cur = "";
  for (const ch of word) {
    if (cur && measure(cur + ch, size, weight, family, ls) > maxWidth) { parts.push(cur); cur = ch; } else cur += ch;
  }
  if (cur) parts.push(cur);
  return parts;
}
export function wrapLines(text, size, maxWidth, weight = 800, family = FONT, ls = 0) {
  const words = String(text || "").trim().split(/\s+/).filter(Boolean);
  const lines = [];
  let cur = "";
  for (const w0 of words) {
    const pieces = measure(w0, size, weight, family, ls) > maxWidth ? breakLongWord(w0, size, weight, family, maxWidth, ls) : [w0];
    for (const w of pieces) {
      const cand = cur ? cur + " " + w : w;
      if (!cur || measure(cand, size, weight, family, ls) <= maxWidth) cur = cand;
      else { lines.push(cur); cur = w; }
    }
  }
  if (cur) lines.push(cur);
  return lines;
}
/** Largest font size whose wrapped lines fit maxWidth and maxLines (text is never clipped); never breaks words if avoidable. */
export function fitText(text, { maxWidth, maxLines = 3, maxSize = 120, minSize = 36, weight = 800, family = FONT, ls = 0 }) {
  const mw = maxWidth * 0.96;
  const words = String(text || "").trim().split(/\s+/).filter(Boolean);
  for (let size = maxSize; size >= minSize; size -= 2) {
    if (words.some((w) => measure(w, size, weight, family, ls) > mw)) continue;
    const lines = wrapLines(text, size, mw, weight, family, ls);
    if (lines.length <= maxLines) return { size, lines };
  }
  // v8: never clip or break a long word (PERSETUJUAN, OPERASIONAL...) - shrink below minSize down to a hard floor first
  const floor = Math.max(14, Math.floor(minSize * 0.55));
  for (let size = minSize - 2; size >= floor; size -= 2) {
    if (words.some((w) => measure(w, size, weight, family, ls) > mw)) continue;
    const lines = wrapLines(text, size, mw, weight, family, ls);
    if (lines.length <= maxLines) return { size, lines, shrunk: true };
  }
  for (let size = minSize; size >= floor; size -= 2) {
    if (words.some((w) => measure(w, size, weight, family, ls) > mw)) continue;
    return { size, lines: wrapLines(text, size, mw, weight, family, ls), overflow: true };
  }
  return { size: floor, lines: wrapLines(text, floor, mw, weight, family, ls), overflow: true };
}
/** v8 safe-text mode (set per beat by the pre-delivery QC re-render): calmer entrances, 15% smaller headlines. */
export const SafeText = React.createContext(false);

export function pop(frame, fps, delay = 0, soft = false) {
  return spring({ frame: frame - delay, fps, config: soft ? { damping: 200 } : { damping: 13, stiffness: 170, mass: 0.6 } });
}
export const SNAP = { damping: 12, stiffness: 210, mass: 0.55 };
export const norm = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/** Frame (scene-local) at which the VO says a word similar to `word`; null if not spoken. */
export function spokenAt(beat, word) {
  const n = norm(word);
  if (!n || !Array.isArray(beat.words)) return null;
  const hit = beat.words.find((w) => { const m = norm(w[0]); return m && (m === n || (n.length >= 4 && (m.startsWith(n.slice(0, 4)) || n.startsWith(m.slice(0, 4))))); });
  return hit ? hit[1] : null;
}
/** Evenly spread k moments over the VO of this beat (scene-local frames), snapped to word onsets when available. */
export function voMoments(beat, k, frames) {
  const lead = beat.lead || 0;
  const ws = Array.isArray(beat.words) ? beat.words : [];
  const end = ws.length ? ws[ws.length - 1][1] : frames * 0.75;
  const out = [];
  for (let i = 0; i < k; i++) {
    const target = lead + 4 + ((end - lead - 4) * i) / Math.max(1, k);
    const snap = ws.find((w) => w[1] >= target - 2);
    out.push(Math.round(snap ? snap[1] : target));
  }
  return out;
}

/** Which sub-shot (see RachelMotion shotPlan) the scene-local frame is in. */
export function shotAt(beat, frame) {
  const shots = (beat && beat.shots) || [0];
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  return { k, n: shots.length, start: shots[k], end: k + 1 < shots.length ? shots[k + 1] : null, since: frame - shots[k] };
}
/** Idle float transform so elements never freeze after their entrance. */
export const idle = (frame, k = 0, amp = 8) => `translate(${Math.sin((frame + k * 17) / 26) * amp * 0.6}px, ${Math.cos((frame + k * 23) / 21) * amp}px) rotate(${Math.sin((frame + k * 11) / 37) * 0.6}deg)`;

/* --------------------------------------------------------------- kinetic */
/**
 * Kinetic headline. modes: mask (lines rise from behind a mask), slam (words punch in from big scale), rise (word stagger).
 * The highlight word gets a marker/italic and a scale punch when the VO says it (emphasisAt).
 */
export function Kinetic({
  text, highlight = "", palette, look = "device", maxWidth = SAFE.width, maxLines = 3, maxSize = 118, minSize = 44,
  align, delay = 0, stagger = 3, color, mode, emphasisAt = null, hlColor, family, upper, weight, lineHeight,
}) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = lookOf(look);
  const fm = family || L.head;
  const wt = weight || L.weight;
  const up = upper == null ? L.upper : upper;
  const safe = React.useContext(SafeText);
  const md0 = mode || (look === "bold" ? "slam" : look === "editorial" ? "mask" : "rise");
  const md = safe && md0 === "slam" ? "rise" : md0;
  if (safe) { maxSize = Math.round(maxSize * 0.85); minSize = Math.min(minSize, Math.round(maxSize * 0.6)); }
  const al = align || L.align;
  const t = up ? String(text || "").toUpperCase() : String(text || "");
  // v8: headlines never fit wider than W-200 - entrance/camera/tilt scaling (up to ~1.2x) then can't push them off-frame
  const { size, lines } = fitText(t, { maxWidth: Math.min(maxWidth, W - 200), maxLines, maxSize, minSize, weight: wt, family: fm });
  const hl = new Set(String(highlight || "").split(/\s+/).map(norm).filter(Boolean));
  const lh = lineHeight || L.lh;
  let wi = 0;
  const emph = emphasisAt == null ? null : spring({ frame: frame - emphasisAt, fps, config: { damping: 9, stiffness: 220, mass: 0.5 }, durationInFrames: 16 });
  const punch = emph == null ? 0 : Math.sin(Math.min(1, emph) * Math.PI) * 0.16;
  return (
    <div style={{ width: maxWidth, textAlign: al, fontFamily: fam(fm), fontWeight: wt, fontSize: size, lineHeight: lh, color: color || palette.text, letterSpacing: `${L.ls}em`, transform: `translateY(${Math.sin((frame + delay * 5) / 20) * 5}px)` }}>
      {lines.map((line, li) => {
        const words = line.split(" ");
        const lineS = spring({ frame: frame - delay - li * 5, fps, config: { damping: 18, stiffness: 140, mass: 0.8 } });
        return (
          <div key={li} style={{ whiteSpace: "nowrap", overflow: md === "mask" ? "hidden" : "visible", paddingBottom: md === "mask" ? size * 0.08 : 0, marginBottom: md === "mask" ? -size * 0.08 : 0 }}>
            <div style={{ display: "inline-block", transform: md === "mask" ? `translateY(${(1 - lineS) * 115}%) rotate(${(1 - lineS) * 4}deg)` : undefined, transformOrigin: "left bottom" }}>
              {words.map((w, k) => {
                const idx = wi++;
                const s = spring({ frame: frame - delay - idx * stagger, fps, config: md === "slam" ? SNAP : { damping: 15, stiffness: 150, mass: 0.7 } });
                const isHl = hl.has(norm(w));
                let tr = "";
                let op = 1;
                if (md === "slam") { tr = `translateY(${interpolate(s, [0, 1], [-size * 0.35, 0])}px) scale(${interpolate(s, [0, 1], [1.22, 1])}) rotate(${(1 - s) * -5}deg)`; op = interpolate(s, [0, 0.3], [0, 1], clamp); }
                else if (md === "rise") { tr = `translateY(${interpolate(s, [0, 1], [size * 0.6, 0])}px) rotate(${(1 - s) * 6}deg)`; op = interpolate(s, [0, 0.35], [0, 1], clamp); }
                if (isHl && punch) tr += ` scale(${1 + punch})`;
                const markerP = interpolate(frame - delay - idx * stagger, [5, 14], [0, 1], { ...clamp, easing: EASE });
                const marker = isHl && !L.italicHl;
                return (
                  <span key={k} style={{ display: "inline-block", position: "relative", marginRight: k < words.length - 1 ? size * (fm === ANTON ? 0.2 : 0.25) : 0, opacity: op, transform: tr || undefined, transformOrigin: "50% 70%" }}>
                    {marker ? <span style={{ position: "absolute", left: -size * 0.1, right: -size * 0.1, top: size * (fm === ANTON ? 0.04 : 0.1), bottom: size * 0.0, background: hlColor || palette.accent, borderRadius: fm === ANTON ? 4 : size * 0.14, transformOrigin: "left center", transform: `scaleX(${markerP}) skewX(${fm === ANTON ? -6 : 0}deg)` }} /> : null}
                    <span style={{ position: "relative", color: marker ? palette.onAccent : isHl ? hlColor || palette.accent : undefined, fontStyle: isHl && L.italicHl ? "italic" : undefined }}>{w}</span>
                  </span>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Measured paragraph that fades/slides up. */
export function Para({ text, palette, maxWidth = SAFE.width, maxLines = 4, maxSize = 46, minSize = 30, weight = 600, color, align = "left", delay = 0, family = FONT }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { size, lines } = fitText(text, { maxWidth, maxLines, maxSize, minSize, weight, family });
  return (
    <div style={{ width: maxWidth, textAlign: align, fontFamily: fam(family), fontWeight: weight, fontSize: size, lineHeight: 1.28, color: color || palette.muted }}>
      {lines.map((l, i) => {
        const s = spring({ frame: frame - delay - i * 3, fps, config: { damping: 200 } });
        return <div key={i} style={{ whiteSpace: "nowrap", opacity: s, transform: `translateY(${(1 - s) * 26}px)` }}>{l}</div>;
      })}
    </div>
  );
}

/** One line, shrunk to fit. */
export function FitLine({ text, maxWidth, maxSize = 48, minSize = 22, weight = 700, color, family = FONT, align = "left", italic = false, upper = false }) {
  const t = upper ? String(text || "").toUpperCase() : String(text || "");
  const { size, lines } = fitText(t, { maxWidth, maxLines: 1, maxSize, minSize, weight, family });
  // v8: if even the floor size needs 2 lines, show every line (never silently drop words)
  return <div style={{ fontFamily: fam(family), fontWeight: weight, fontSize: size, lineHeight: 1.15, color, whiteSpace: "nowrap", textAlign: align, fontStyle: italic ? "italic" : undefined }}>{lines.length > 1 ? lines.map((l, i) => <div key={i}>{l}</div>) : lines[0] || ""}</div>;
}

/* ------------------------------------------------------------------ icons */
const ICONS = {
  check: "M5 12.5l4.2 4.2L19 7",
  x: "M6 6l12 12M18 6L6 18",
  link: "M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1",
  play: "M8 5v14l11-7z",
  chat: "M4 5h16v11H8l-4 4z",
  star: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  heart: "M12 20s-7-4.4-9-9.2C1.6 7.3 4 4 7.4 4c2 0 3.4 1.1 4.6 2.6C13.2 5.1 14.6 4 16.6 4 20 4 22.4 7.3 21 10.8 19 15.6 12 20 12 20z",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 4v5l3 2",
  sparkle: "M12 2l2 6.5L20.5 11 14 13l-2 6.5L10 13 3.5 11 10 8.5z",
  arrow: "M4 12h15M13 6l6 6-6 6",
  qr: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h3v3h-3zM18 18h3v3h-3zM18 14h3v2h-3zM14 18h2v3h-2z",
  pin: "M12 21s-6-5.6-6-11a6 6 0 1 1 12 0c0 5.4-6 11-6 11zm0-8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  bag: "M5 8h14l-1 12H6zM9 8V6a3 3 0 0 1 6 0v2",
  phone: "M7 2h10v20H7zM11 18h2",
  leaf: "M5 19C5 9 11 4 20 4c0 9-5 15-15 15zM5 19l8-8",
  gift: "M3 9h18v4H3zM5 13h14v8H5zM12 9v12M12 9c-2-4-6-4-6-1.5S9 9 12 9zm0 0c2-4 6-4 6-1.5S15 9 12 9z",
  cal: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  wa: "M12 3a9 9 0 0 0-7.8 13.5L3 21l4.6-1.2A9 9 0 1 0 12 3z",
  alert: "M12 3l10 18H2zM12 10v5M12 18v.5",
  send: "M3 11l18-8-8 18-2-8z",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
  lock: "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3",
};
export const ICON_NAMES = Object.keys(ICONS);
export function Icon({ name = "check", size = 48, color = "#fff", stroke = 2.4, fill = false, draw = 1 }) {
  const d = ICONS[name] || ICONS.check;
  const filled = fill || ["play", "star", "bolt", "heart", "sparkle", "qr", "send"].includes(name);
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" style={{ display: "block", overflow: "visible" }}>
      <path d={d} fill={filled ? color : "none"} stroke={filled ? "none" : color} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round"
        pathLength={1} strokeDasharray={filled ? undefined : 1} strokeDashoffset={filled ? undefined : 1 - Math.max(0, Math.min(1, draw))} opacity={filled ? Math.min(1, draw * 2) : 1} />
    </svg>
  );
}

export function Typewriter({ text, start = 0, cps = 22, caret = true, color, size = 40, weight = 600, family = FONT }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const n = Math.max(0, Math.floor(((frame - start) / fps) * cps));
  const shown = String(text || "").slice(0, n);
  const done = n >= String(text || "").length;
  const blink = Math.floor(frame / 8) % 2 === 0;
  return (
    <span style={{ fontFamily: fam(family), fontWeight: weight, fontSize: size, color, whiteSpace: "nowrap" }}>
      {shown}
      {caret && (!done || (blink && frame - start < fps * (String(text || "").length / cps) + 20)) ? <span style={{ display: "inline-block", width: Math.max(3, size * 0.07), height: size * 1.05, background: color, marginLeft: 3, verticalAlign: "middle", opacity: 0.85 }} /> : null}
    </span>
  );
}

export function CountUp({ value, start = 0, dur = 22, decimals = 0 }) {
  const frame = useCurrentFrame();
  const v = Number(value) || 0;
  const p = interpolate(frame - start, [0, dur], [0, 1], clamp);
  const cur = v * (1 - Math.pow(1 - p, 3));
  return <>{decimals ? cur.toFixed(decimals) : Math.round(cur).toLocaleString("id-ID")}</>;
}

/* ------------------------------------------------------------- devices */
export function PhoneFrame({ children, palette, width = 620, height = 1180, style, screenBg }) {
  return (
    <div style={{ width, height, borderRadius: width * 0.125, background: "#0b0b0f", padding: width * 0.026, boxShadow: "0 50px 110px rgba(0,0,0,0.45), inset 0 0 0 3px #2a2a33", position: "relative", ...style }}>
      <div style={{ position: "absolute", top: width * 0.05, left: "50%", marginLeft: -width * 0.1, width: width * 0.2, height: width * 0.05, borderRadius: 20, background: "#000", zIndex: 30 }} />
      <div style={{ width: "100%", height: "100%", borderRadius: width * 0.1, overflow: "hidden", background: screenBg || palette.surface, position: "relative" }}>{children}</div>
    </div>
  );
}
export function BrowserFrame({ children, palette, width = 920, height = 900, urlNode, style }) {
  return (
    <div style={{ width, height, borderRadius: 34, background: palette.surface, overflow: "hidden", boxShadow: "0 50px 110px rgba(0,0,0,0.38)", display: "flex", flexDirection: "column", ...style }}>
      <div style={{ height: 92, background: palette.isDark ? "#1d1d24" : "#ecebef", display: "flex", alignItems: "center", gap: 14, padding: "0 26px", flexShrink: 0 }}>
        {["#ff5f57", "#febc2e", "#28c840"].map((c) => <div key={c} style={{ width: 22, height: 22, borderRadius: 11, background: c }} />)}
        <div style={{ flex: 1, marginLeft: 14, height: 56, borderRadius: 28, background: palette.isDark ? "#2a2a33" : "#fff", display: "flex", alignItems: "center", padding: "0 24px", overflow: "hidden" }}>{urlNode}</div>
      </div>
      <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>{children}</div>
    </div>
  );
}
/** Finger/tap indicator: moves along points, presses at `tapAt` with a ripple. */
export function Finger({ path, tapAt = [], color = "#fff", ring = "#111" }) {
  const frame = useCurrentFrame();
  if (!path || !path.length) return null;
  const fr = path.map((p) => p[2]);
  const x = interpolate(frame, fr, path.map((p) => p[0]), { ...clamp, easing: EASE });
  const y = interpolate(frame, fr, path.map((p) => p[1]), { ...clamp, easing: EASE });
  const vis = interpolate(frame, [fr[0] - 6, fr[0]], [0, 1], clamp);
  let press = 0;
  let ripple = null;
  for (const t of tapAt) {
    const d = frame - t;
    if (d >= -3 && d <= 6) press = Math.max(press, 1 - Math.abs(d) / 6);
    if (d >= 0 && d < 16) ripple = d / 16;
  }
  return (
    <div style={{ position: "absolute", left: x - 40, top: y - 40, width: 80, height: 80, opacity: vis, zIndex: 40, pointerEvents: "none" }}>
      {ripple != null ? <div style={{ position: "absolute", inset: -60 * ripple, borderRadius: "50%", border: `5px solid ${color}`, opacity: 1 - ripple }} /> : null}
      <div style={{ position: "absolute", inset: 0, borderRadius: 40, background: "rgba(255,255,255,0.88)", border: `6px solid ${ring}`, transform: `scale(${1 - 0.25 * press})`, boxShadow: "0 10px 26px rgba(0,0,0,0.35)" }} />
    </div>
  );
}

/* --------------------------------------------------------- backgrounds */
/** Constant-motion background, unique per look and per beat index (so cuts/whips carry the whole frame). */
export function SceneBackground({ palette, look = "device", index = 0, seed = 0, variant = "base", gframe }) {
  const lf = useCurrentFrame();
  const frame = gframe == null ? lf : gframe; // global frame: background motion is continuous across cuts
  const t = frame / 30 + index * 3.1 + seed;
  const a = palette.accent;
  const b = palette.accent2 || palette.accent;
  if (look === "bold") {
    // flat color fields that alternate per scene + moving diagonal stripes and a big rotating shape
    const fields = [palette.bg, a, palette.isDark ? "#0e0e12" : "#151519", palette.bg2 || palette.bg];
    const bg = variant === "photo" ? "#0e0e12" : fields[index % fields.length];
    const stripe = bg === a ? "rgba(0,0,0,0.10)" : "rgba(255,255,255,0.06)";
    return (
      <AbsoluteFill style={{ background: bg, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: -400, top: -400, width: W + 800, height: H + 800, backgroundImage: `repeating-linear-gradient(-28deg, ${stripe} 0 34px, transparent 34px 118px)`, transform: `translateX(${-((frame * 4.5) % 268)}px)`, opacity: 0.95 }} />
        <div style={{ position: "absolute", width: 1300, height: 1300, left: index % 2 ? -520 : 300, top: index % 2 ? 980 : -620, borderRadius: index % 3 === 0 ? "50%" : 120, border: `120px solid ${bg === a ? b : a}`, opacity: 0.22, transform: `rotate(${frame * 0.8 + index * 30}deg) scale(${1 + 0.06 * Math.sin(frame / 25)})` }} />
      </AbsoluteFill>
    );
  }
  if (look === "editorial") {
    const base = palette.isDark ? `linear-gradient(170deg, ${palette.bg} 0%, ${palette.bg2 || palette.bg} 100%)` : `linear-gradient(170deg, ${palette.bg} 0%, ${palette.bg2 || palette.bg} 100%)`;
    const x1 = 30 + Math.sin(t * 0.7) * 28;
    const y1 = 25 + Math.cos(t * 0.55) * 18;
    const line = palette.isDark ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.07)";
    return (
      <AbsoluteFill style={{ background: base, overflow: "hidden" }}>
        <AbsoluteFill style={{ background: `radial-gradient(circle at ${x1}% ${y1}%, ${a}33 0%, transparent 45%), radial-gradient(circle at ${100 - x1}% ${100 - y1}%, ${b}2a 0%, transparent 50%)` }} />
        <div style={{ position: "absolute", left: 60, top: 0, bottom: 0, width: 2, background: line }} />
        <div style={{ position: "absolute", right: 60, top: 0, bottom: 0, width: 2, background: line }} />
        <div style={{ position: "absolute", left: 0, right: 0, top: 120 + ((frame * 1.5) % 1700), height: 2, background: line }} />
        <div style={{ position: "absolute", top: -300, bottom: -300, width: 260, left: ((frame * 9) % 2400) - 600, background: `linear-gradient(90deg, transparent, ${palette.isDark ? "rgba(255,255,255,0.06)" : "rgba(255,255,255,0.35)"}, transparent)`, transform: "rotate(18deg)" }} />
        {Array.from({ length: 14 }).map((_, i) => {
          const y = ((((i * 263) % 1920) - frame * (0.8 + (i % 4) * 0.35)) % 2000 + 2000) % 2000 - 40;
          const x = (i * 181 + Math.sin((frame + i * 30) / 40) * 40) % 1080;
          return <div key={i} style={{ position: "absolute", left: x, top: y, width: 5 + (i % 3) * 3, height: 5 + (i % 3) * 3, borderRadius: 8, background: i % 2 ? a : palette.text, opacity: 0.35 }} />;
        })}
      </AbsoluteFill>
    );
  }
  // device: drifting mesh gradient + floating particles + slow grid
  const x1 = 20 + Math.sin(t * 0.45) * 22;
  const y1 = 18 + Math.cos(t * 0.33) * 14;
  const x2 = 80 + Math.cos(t * 0.38) * 18;
  const y2 = 80 + Math.sin(t * 0.29) * 14;
  const base = palette.bg2 && palette.bg2 !== palette.bg ? `linear-gradient(160deg, ${palette.bg} 0%, ${palette.bg2} 100%)` : palette.bg;
  const dot = palette.isDark ? "rgba(255,255,255,0.5)" : "rgba(0,0,0,0.25)";
  const grid = palette.isDark ? "rgba(255,255,255,0.045)" : "rgba(0,0,0,0.045)";
  return (
    <AbsoluteFill style={{ background: base, overflow: "hidden" }}>
      <AbsoluteFill style={{ background: `radial-gradient(circle at ${x1}% ${y1}%, ${a}${palette.isDark ? "66" : "40"} 0%, transparent 44%), radial-gradient(circle at ${x2}% ${y2}%, ${b}${palette.isDark ? "55" : "38"} 0%, transparent 48%)` }} />
      <AbsoluteFill style={{ backgroundImage: `linear-gradient(${grid} 2px, transparent 2px), linear-gradient(90deg, ${grid} 2px, transparent 2px)`, backgroundSize: "90px 90px", backgroundPosition: `0 ${(frame * 1.2) % 90}px`, transform: "perspective(900px) rotateX(18deg) scale(1.3)", transformOrigin: "50% 100%" }} />
      {Array.from({ length: 16 }).map((_, i) => {
        const sp = 0.6 + ((i * 37) % 10) / 8;
        const y = ((((i * 211) % 1920) - frame * sp * 2.2) % 2100 + 2100) % 2100 - 90;
        const x = (i * 157 + Math.sin((frame + i * 20) / 30) * 30) % 1080;
        const s = 6 + ((i * 13) % 12);
        return <div key={i} style={{ position: "absolute", left: x, top: y, width: s, height: s, borderRadius: s, background: i % 3 ? dot : a, opacity: 0.55 }} />;
      })}
    </AbsoluteFill>
  );
}

/** Photo with Ken Burns (zoom/pan) and optional parallax. */
export function Photo({ src, frame, dur, kb = "in", style, position = "center", imgStyle }) {
  const p = interpolate(frame, [0, Math.max(1, dur)], [0, 1], clamp);
  const scale = kb === "out" ? 1.3 - 0.22 * p : kb === "none" ? 1.04 : 1.05 + 0.25 * p;
  const tx = kb === "pan" ? interpolate(p, [0, 1], [-6, 6]) : kb === "panr" ? interpolate(p, [0, 1], [6, -6]) : Math.sin(frame / 40) * 1.2;
  const ty = kb === "up" ? interpolate(p, [0, 1], [5, -5]) : Math.cos(frame / 47) * 1.2;
  return (
    <div style={{ overflow: "hidden", position: "relative", ...style }}>
      <Img src={src} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: position, transform: `scale(${kb === "pan" || kb === "panr" ? 1.18 + 0.06 * p : scale}) translate(${tx}%, ${ty}%)`, ...imgStyle }} />
    </div>
  );
}

export function Chip({ children, palette, bg, color, size = 30, style }) {
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: size * 0.4, padding: `${size * 0.42}px ${size * 0.8}px`, borderRadius: 999, background: bg || palette.surface, color: color || palette.surfaceText, fontFamily: FONT_STACK, fontWeight: 700, fontSize: size, whiteSpace: "nowrap", ...style }}>
      {children}
    </div>
  );
}

/** Shine sweep across a surface (for buttons/cards). */
export function Shine({ every = 45, offset = 0 }) {
  const frame = useCurrentFrame();
  const p = ((frame + offset) % every) / 18;
  if (p > 1) return null;
  return <div style={{ position: "absolute", inset: 0, overflow: "hidden", borderRadius: "inherit", pointerEvents: "none" }}>
    <div style={{ position: "absolute", top: -40, bottom: -40, width: 120, left: `${-20 + p * 140}%`, background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.55), transparent)", transform: "skewX(-20deg)" }} />
  </div>;
}

/** Simple deterministic QR-like code that draws itself (decorative, not scannable). */
export function QRCode({ size = 360, draw = 1, color = "#111", seed = 7 }) {
  const n = 21;
  const cells = [];
  let s = seed;
  const rnd = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
  const finder = (x, y) => (x < 7 && y < 7) || (x >= n - 7 && y < 7) || (x < 7 && y >= n - 7);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    let on;
    if (finder(x, y)) {
      const fx = x < 7 ? x : x - (n - 7);
      const fy = y < 7 ? y : y - (n - 7);
      on = fx === 0 || fx === 6 || fy === 0 || fy === 6 || (fx >= 2 && fx <= 4 && fy >= 2 && fy <= 4);
    } else on = rnd() > 0.52;
    if (on) cells.push([x, y]);
  }
  const c = size / n;
  const shown = Math.floor(cells.length * Math.max(0, Math.min(1, draw)));
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      {cells.slice(0, shown).map(([x, y], i) => <rect key={i} x={x * c} y={y * c} width={c + 0.5} height={c + 0.5} fill={color} />)}
    </svg>
  );
}
