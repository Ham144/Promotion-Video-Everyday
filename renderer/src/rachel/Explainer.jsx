// Explainer v1 (Nov 22 2026): calm, coherent educational motion style for the pethalvoid B2B organic videos.
// One dark grid background for the whole video, one type system (Jakarta), one transition, and every on-screen element
// (title words, list cards, chat bubbles, CTA button/link) is cued to the moment the voice-over says it (beat.words =
// real VO word onsets, beat-local frames). No per-phrase layout explosions / colour-field flashing.
import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT, FONT_STACK, W, H, clamp, ease, fitText, Icon } from "./ui";
import { Img, staticFile } from "remotion";

// Navy-gold imperial brand restyle (11 Dec 2026). Backup of the yellow/black version: Explainer.jsx.bak-navygold-20261211
const PVS = '"PvSerif", Georgia, serif';       // Cormorant Garamond
const PVC = '"PvCinzel", Georgia, serif';      // Cinzel
const SERIF_FAM = "PvSerif";
const LINING = { fontVariantNumeric: "lining-nums" };
const GOLD_GRAD = "linear-gradient(180deg, #E6C98A 0%, #D4B06A 45%, #C9A24A 100%)";
import { normalizeCaptionWords, screenTexts } from "./rules.mjs";

const X = 84;                    // side margin
const CW = W - X * 2;            // content width
const HALF = 7;
const C = {
  bg: "#0E1C2C", surface: "#12263b", surface2: "#183049", line: "rgba(201,162,74,0.30)", text: "#F3EAD7", muted: "#B9A88A",
  accent: "#D4B06A", onAccent: "#0E1C2C", bad: "#C98A7A", good: "#D4B06A",
};
const STOP = new Set("the a an and or to of in on for with your you it is are be by at as that this from into not no only use set up its it's get".split(" "));
const nrm = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/* ------------------------------------------------------------- VO cue helpers (beat-local frames) */
function voSpan(beat, frames) {
  const ws = beat.words || [];
  const a = ws.length ? ws[0][1] : (beat.lead || 0) + 4;
  const b = ws.length ? ws[ws.length - 1][1] + 12 : frames - 14;
  return [a, Math.max(a + 20, b)];
}
// first frame >= after where the VO says one of the item's content words (prefix match), else null
function spokenItem(beat, text, after) {
  const keys = String(text || "").split(/\s+/).map(nrm).filter((w) => w.length >= 3 && !STOP.has(w));
  if (!keys.length) return null;
  for (const [w, f] of beat.words || []) {
    if (f < after) continue;
    const m = nrm(w);
    if (!m) continue;
    if (keys.some((k) => m === k || (k.length >= 4 && m.length >= 4 && (m.startsWith(k.slice(0, 4)) || k.startsWith(m.slice(0, 4)))))) return f;
  }
  return null;
}
/** cue frames for n elements: spoken moment if found in order, else evenly spread over the VO; min 14 frames apart */
function cues(beat, frames, texts, startMin) {
  const [a, b] = voSpan(beat, frames);
  const n = texts.length;
  const out = [];
  let after = Math.max(startMin, a);
  for (let i = 0; i < n; i++) {
    const even = Math.round(a + ((b - a) * (i + 0.15)) / (n + 0.3));
    const hit = spokenItem(beat, texts[i], after - 2);
    let f = hit != null && hit <= b ? hit - 3 : Math.max(even, after);
    if (i > 0) f = Math.max(f, out[i - 1] + 14);
    f = Math.max(f, startMin);
    out.push(Math.min(f, frames - 16));
    after = f + 6;
  }
  return out;
}

/* ------------------------------------------------------------- shared pieces */
function Background({ total }) {
  const frame = useCurrentFrame();
  const t = frame / 30;
  const gx = 50 + Math.sin(t * 0.3) * 18;
  const gy = 34 + Math.cos(t * 0.23) * 10;
  return (
    <AbsoluteFill style={{ background: "#0E1C2C", overflow: "hidden" }}>
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 38%, #14283d 0%, #0E1C2C 55%, #091320 100%)" }} />
      <AbsoluteFill style={{ background: `radial-gradient(circle at ${gx}% ${gy}%, rgba(201,162,74,0.09) 0%, transparent 46%)` }} />
      <div style={{ position: "absolute", inset: 36, border: "2px solid rgba(201,162,74,0.62)" }} />
      <div style={{ position: "absolute", inset: 50, border: "1px solid rgba(201,162,74,0.20)" }} />
    </AbsoluteFill>
  );
}
function TopBar({ tl, brand }) {
  const frame = useCurrentFrame();
  return (
    <>
      <div style={{ position: "absolute", left: X, right: X, top: 92, display: "flex", alignItems: "center", gap: 20 }}>
        <Img src={staticFile("rachel/pv-logo.png")} style={{ width: 54, height: 54 }} />
        <div style={{ fontFamily: PVC, fontWeight: 600, fontSize: 30, color: C.accent, letterSpacing: "0.34em" }}>PETHALVOID</div>
      </div>
      <div style={{ position: "absolute", left: X, right: X, top: 164, display: "flex", gap: 10 }}>
        {tl.map((b, i) => {
          const p = interpolate(frame, [b.from, b.from + b.frames], [0, 1], clamp);
          return (
            <div key={i} style={{ flex: 1, height: 3, background: "rgba(201,162,74,0.22)", overflow: "hidden" }}>
              <div style={{ width: `${p * 100}%`, height: "100%", background: GOLD_GRAD }} />
            </div>
          );
        })}
      </div>
    </>
  );
}
function Eyebrow({ text, at = 0 }) {
  const frame = useCurrentFrame();
  if (!text) return null;
  const p = ease(frame, at, at + 10);
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 18, color: C.accent, fontFamily: PVC, fontWeight: 600, fontSize: 30, letterSpacing: "0.34em", textTransform: "uppercase", opacity: p, transform: `translateY(${(1 - p) * 16}px)` }}>
      <div style={{ width: 11, height: 11, background: C.accent, transform: "rotate(45deg)" }} />
      {text}
      <div style={{ width: 70, height: 1, background: "linear-gradient(90deg, rgba(201,162,74,0.9), transparent)" }} />
    </div>
  );
}
/** headline: words rise in (stagger), highlight word gets a yellow marker when the VO says it */
function Title({ text, highlight, beat, at = 0, maxSize = 96, minSize = 56, maxLines = 3, align = "left", hlAt }) {
  const frame = useCurrentFrame();
  const { size, lines } = fitText(text, { maxWidth: CW, maxLines, maxSize: Math.round(maxSize * 1.2), minSize: Math.round(minSize * 1.15), weight: 700, family: SERIF_FAM });
  const hl = nrm(highlight);
  const hf = hlAt != null ? hlAt : at + 12;
  let wi = 0;
  return (
    <div style={{ fontFamily: PVS, fontWeight: 700, fontSize: size, lineHeight: 1.04, letterSpacing: 0, color: C.text, textAlign: align, width: CW, ...LINING }}>
      {lines.map((ln, li) => (
        <div key={li}>
          {ln.split(" ").map((w, k) => {
            const i = wi++;
            const d = at + i * 2;
            const p = ease(frame, d, d + 9);
            const isHl = hl && nrm(w).includes(hl.slice(0, Math.max(3, hl.length - 1)));
            const m = isHl ? ease(frame, hf, hf + 8) : 0;
            return (
              <span key={k} style={{ display: "inline-block", position: "relative", marginRight: size * 0.24, opacity: p, transform: `translateY(${(1 - p) * size * 0.35}px)`, color: isHl && m > 0.5 ? C.accent : C.text }}>
                <span style={{ position: "relative" }}>{w}</span>
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
}
function Badge({ kind, n, at, active }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 14, stiffness: 200 } });
  const bad = kind === "bad";
  const bg = bad ? "rgba(201,138,122,0.14)" : active ? C.accent : "rgba(201,162,74,0.14)";
  const fg = bad ? C.bad : active ? C.onAccent : C.accent;
  return (
    <div style={{ width: 96, height: 96, borderRadius: 48, background: bg, border: `2px solid ${bad ? "rgba(201,138,122,0.55)" : "rgba(201,162,74,0.65)"}`, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${s})`, flexShrink: 0 }}>
      {kind === "num" ? <div style={{ fontFamily: PVS, fontWeight: 700, fontSize: 56, color: fg, ...LINING }}>{n}</div> : <Icon name={bad ? "x" : "check"} size={50} color={fg} stroke={3.2} draw={ease(frame, at + 3, at + 14)} />}
    </div>
  );
}
function Card({ text, at, active, kind, n, sub, h = 148 }) {
  const frame = useCurrentFrame();
  const p = ease(frame, at, at + 11);
  if (frame < at - 1) {
    // empty checklist slot (dashed) shows the structure first; it fills when the VO says the item
    const g = ease(frame, 14, 26);
    return <div style={{ height: h, borderRadius: 6, border: `2px dashed rgba(201,162,74,${0.34 * g})`, opacity: g }} />;
  }
  const { size } = fitText(text, { maxWidth: CW - 180, maxLines: 2, maxSize: 70, minSize: 42, weight: 600, family: SERIF_FAM });
  const hiCol = kind === "bad" ? C.bad : C.accent;
  return (
    <div style={{ height: h, display: "flex", alignItems: "center", gap: 30, padding: "0 30px", borderRadius: 6, background: active ? C.surface2 : C.surface, border: `2px solid ${active ? hiCol : C.line}`, opacity: p * (active ? 1 : 0.78), transform: `translateX(${(1 - p) * 70}px) scale(${active ? 1 : 0.985})`, boxShadow: active ? `0 18px 60px rgba(0,0,0,0.5)` : "none" }}>
      <Badge kind={kind} n={n} at={at + 2} active={active} />
      <div style={{ fontFamily: PVS, fontWeight: 600, fontSize: size, lineHeight: 1.1, color: C.text, ...LINING }}>{text}{sub ? <div style={{ fontSize: 30, fontWeight: 600, color: C.muted, marginTop: 6 }}>{sub}</div> : null}</div>
    </div>
  );
}

/* ------------------------------------------------------------- scenes */
const LABELS = { problem: "The problem", benefits: "Do this", ui_demo: "How to", before_after: "Before → after", chat: "Example", stat: "Fact", statement: "Tip", quote: "Real words", cta: "" };

function HookX({ beat, frames }) {
  const [a] = voSpan(beat, frames);
  const hlAt = beat.highlight ? spokenItem(beat, beat.highlight, 0) : null;
  const frame = useCurrentFrame();
  const q = ease(frame, a + 6, a + 26);
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 520 }}>
        <Eyebrow text={beat.eyebrow || "Quick tip"} at={2} />
        <div style={{ height: 40 }} />
        <Title text={beat.text} highlight={beat.highlight} beat={beat} at={4} maxSize={132} minSize={72} hlAt={hlAt != null ? hlAt - 2 : a + 14} />
        <div style={{ height: 48 }} />
        <div style={{ width: 260 * q, height: 3, background: "linear-gradient(90deg, #E6C98A, rgba(201,162,74,0))" }} />
      </div>
    </AbsoluteFill>
  );
}
function ListX({ beat, frames, items, kind, label, extra }) {
  const frame = useCurrentFrame();
  const list = (items || []).filter(Boolean).slice(0, 5);
  const all = extra ? [...list, extra] : list;
  const cs = cues(beat, frames, all, 16);
  let act = -1;
  cs.forEach((c, i) => { if (frame >= c) act = i; });
  const h = all.length >= 5 ? 140 : all.length === 4 ? 160 : 178;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 270 }}>
        <Eyebrow text={beat.eyebrow || label} at={0} />
        <div style={{ height: 30 }} />
        <Title text={beat.text || ""} highlight={beat.highlight} beat={beat} at={2} maxSize={96} minSize={56} maxLines={2} />
      </div>
      <div style={{ position: "absolute", left: X, width: CW, top: 700, display: "flex", flexDirection: "column", gap: 28 }}>
        {all.map((t, i) => (
          <Card key={i} text={t} at={cs[i]} active={i === act} kind={extra && i === all.length - 1 ? "good" : kind === "steps" ? "num" : kind} n={i + 1} h={h} />
        ))}
      </div>
    </AbsoluteFill>
  );
}
function BeforeAfterX({ beat, frames }) {
  const b = beat.before || {}, a = beat.after || {};
  const bp = (b.points || []).slice(0, 2), ap = (a.points || []).slice(0, 3);
  const cs = cues(beat, frames, [...bp, ...ap], 16);
  const frame = useCurrentFrame();
  let act = -1;
  cs.forEach((c, i) => { if (frame >= c) act = i; });
  const head = (t, at, col) => <div style={{ fontFamily: PVC, fontWeight: 600, fontSize: 30, letterSpacing: "0.3em", textTransform: "uppercase", color: col, opacity: ease(frame, at, at + 8), margin: "10px 0 4px" }}>{t}</div>;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 270 }}>
        <Eyebrow text={beat.eyebrow || LABELS.before_after} at={0} />
        <div style={{ height: 30 }} />
        <Title text={beat.text || `${b.title || "Before"} vs ${a.title || "after"}`} beat={beat} at={2} maxSize={80} minSize={50} maxLines={2} />
      </div>
      <div style={{ position: "absolute", left: X, width: CW, top: 640, display: "flex", flexDirection: "column", gap: 18 }}>
        {head(b.title || "Before", cs[0] - 4, C.bad)}
        {bp.map((t, i) => <Card key={"b" + i} text={t} at={cs[i]} active={i === act} kind="bad" h={124} />)}
        {head(a.title || "After", cs[bp.length] - 4, C.accent)}
        {ap.map((t, i) => <Card key={"a" + i} text={t} at={cs[bp.length + i]} active={bp.length + i === act} kind="good" h={124} />)}
      </div>
    </AbsoluteFill>
  );
}
function ChatX({ beat, frames, brand }) {
  const frame = useCurrentFrame();
  const msgs = (beat.messages || []).slice(0, 3);
  const [a, b] = voSpan(beat, frames);
  // customer opens right as the VO starts; replies land when the VO talks about them (or spread over the VO)
  const cs = msgs.map((m, i) => {
    if (i === 0) return a + 4;
    const hit = spokenItem(beat, m.text, a + 20);
    const even = Math.round(a + ((b - a) * i) / msgs.length);
    return hit != null ? Math.min(hit, even + 30) : even;
  });
  for (let i = 1; i < cs.length; i++) cs[i] = Math.max(cs[i], cs[i - 1] + 24);
  const name = (brand && (brand.name || brand.site)) || "Support";
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 270 }}>
        <Eyebrow text={beat.eyebrow || LABELS.chat} at={0} />
        <div style={{ height: 30 }} />
        <Title text={beat.text || ""} highlight={beat.highlight} beat={beat} at={2} maxSize={96} minSize={56} maxLines={2} />
      </div>
      <div style={{ position: "absolute", left: X, width: CW, top: 680, minHeight: 520, borderRadius: 8, background: C.surface, border: `2px solid ${C.line}`, overflow: "hidden", opacity: ease(frame, 0, 10), transform: `translateY(${(1 - ease(frame, 0, 12)) * 40}px)` }}>
        <div style={{ height: 112, display: "flex", alignItems: "center", gap: 22, padding: "0 34px", borderBottom: `2px solid ${C.line}` }}>
          <div style={{ width: 62, height: 62, borderRadius: 31, background: GOLD_GRAD, display: "flex", alignItems: "center", justifyContent: "center" }}><Icon name="chat" size={34} color={C.onAccent} stroke={2.6} /></div>
          <div>
            <div style={{ fontFamily: PVC, fontWeight: 600, fontSize: 30, letterSpacing: "0.2em", color: C.text }}>{String(name).toUpperCase()}</div>
            <div style={{ fontFamily: PVS, fontWeight: 600, fontSize: 28, color: C.muted }}>● online</div>
          </div>
        </div>
        <div style={{ padding: "34px 34px", display: "flex", flexDirection: "column", gap: 26 }}>
          {msgs.map((m, i) => {
            const me = m.from !== "customer";
            const typing = me && frame >= Math.max(cs[i] - 45, (cs[i - 1] || 0) + 14) && frame < cs[i];
            if (frame < cs[i] && !typing) return null;
            const p = ease(frame, cs[i], cs[i] + 10);
            const bubble = { maxWidth: CW * 0.74, padding: "22px 28px", borderRadius: 22, fontFamily: PVS, fontWeight: 600, fontSize: 54, lineHeight: 1.2, ...LINING };
            return (
              <div key={i} style={{ display: "flex", justifyContent: me ? "flex-end" : "flex-start" }}>
                {typing ? (
                  <div style={{ ...bubble, background: C.surface2, display: "flex", gap: 10 }}>
                    {[0, 1, 2].map((d) => <div key={d} style={{ width: 14, height: 14, borderRadius: 7, background: C.muted, opacity: 0.4 + 0.6 * Math.abs(Math.sin((frame + d * 5) / 6)) }} />)}
                  </div>
                ) : (
                  <div style={{ ...bubble, background: me ? GOLD_GRAD : C.surface2, color: me ? C.onAccent : C.text, borderBottomRightRadius: me ? 4 : 22, borderBottomLeftRadius: me ? 22 : 4, opacity: p, transform: `translateY(${(1 - p) * 30}px) scale(${0.94 + 0.06 * p})` }}>{m.text}</div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
}
function StatX({ beat, frames }) {
  const frame = useCurrentFrame();
  const [a] = voSpan(beat, frames);
  const v = Number(beat.value) || 0;
  const p = interpolate(frame - a, [0, 24], [0, 1], clamp);
  const cur = v * (1 - Math.pow(1 - p, 3));
  const txt = `${beat.prefix || ""}${Number.isInteger(v) ? Math.round(cur).toLocaleString("en-US") : cur.toFixed(1)}${beat.suffix || ""}`;
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 300 }}><Eyebrow text={beat.eyebrow || LABELS.stat} at={0} /></div>
      <div style={{ position: "absolute", left: X, width: CW, top: 560, fontFamily: PVS, fontWeight: 700, fontSize: 300, letterSpacing: -2, color: C.accent, lineHeight: 1, ...LINING }}>{txt}</div>
      <div style={{ position: "absolute", left: X, top: 860 }}><Title text={beat.label || beat.text || ""} beat={beat} at={a + 8} maxSize={70} minSize={44} maxLines={3} /></div>
    </AbsoluteFill>
  );
}
function StatementX({ beat, frames, type }) {
  const frame = useCurrentFrame();
  const [a, b] = voSpan(beat, frames);
  const text = type === "quote" ? `“${beat.quote || beat.text || ""}”` : beat.text || beat.headline || "";
  const sub = type === "quote" ? (beat.author ? `— ${beat.author}` : "") : beat.sub || "";
  const subAt = Math.round(a + (b - a) * 0.45);
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: X, top: 520 }}>
        <Eyebrow text={beat.eyebrow || LABELS[type] || "Tip"} at={0} />
        <div style={{ height: 36 }} />
        <Title text={text} highlight={beat.highlight} beat={beat} at={3} maxSize={type === "quote" ? 80 : 112} minSize={56} maxLines={4} />
        {sub ? <div style={{ marginTop: 40, width: CW, fontFamily: PVS, fontWeight: 500, fontStyle: "normal", fontSize: 50, lineHeight: 1.2, color: C.muted, opacity: ease(frame, subAt, subAt + 10), transform: `translateY(${(1 - ease(frame, subAt, subAt + 10)) * 20}px)` }}>{sub}</div> : null}
      </div>
    </AbsoluteFill>
  );
}
function CtaX({ beat, frames, brand }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const [a, b] = voSpan(beat, frames);
  const action = beat.action || "DM me";
  const url = beat.url || beat.contact || (brand && brand.site) || "";
  let bAt = spokenItem(beat, action, a + 6);
  bAt = bAt != null ? bAt - 3 : Math.round(a + (b - a) * 0.5);
  let uAt = url ? spokenItem(beat, url.split(".")[0], bAt) : null;
  uAt = uAt != null ? uAt - 2 : bAt + 14;
  const bs = spring({ frame: frame - bAt, fps, config: { damping: 12, stiffness: 190 } });
  const pulse = frame > bAt + 20 ? 1 + Math.sin((frame - bAt) / 7) * 0.02 : 1;
  const chars = Math.max(0, Math.floor((frame - uAt) * 1.1));
  const lp = ease(frame, 2, 18);
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 0, right: 0, top: 250, display: "flex", justifyContent: "center", opacity: lp, transform: `scale(${0.92 + 0.08 * lp})` }}>
        <Img src={staticFile("rachel/pv-logo.png")} style={{ width: 230, height: 230 }} />
      </div>
      <div style={{ position: "absolute", left: X, top: 560 }}>
        <Title text={beat.headline || beat.text || ""} highlight={beat.highlight} beat={beat} at={2} maxSize={112} minSize={64} maxLines={3} />
      </div>
      <div style={{ position: "absolute", left: X, top: 960, display: "flex", flexDirection: "column", gap: 30 }}>
        <div style={{ display: "inline-flex", alignSelf: "flex-start", alignItems: "center", gap: 22, padding: "26px 54px", borderRadius: 4, background: GOLD_GRAD, color: C.onAccent, fontFamily: PVC, fontWeight: 700, fontSize: 46, letterSpacing: "0.14em", textTransform: "uppercase", transform: `scale(${bs * pulse})`, transformOrigin: "left center", boxShadow: "0 24px 70px rgba(201,162,74,0.22)" }}>
          {action} <Icon name="arrow" size={46} color={C.onAccent} stroke={3.2} />
        </div>
        {url && frame >= uAt ? (
          <div style={{ display: "inline-flex", alignSelf: "flex-start", alignItems: "center", gap: 18, padding: "20px 32px", borderRadius: 4, background: C.surface, border: `2px solid ${C.line}`, fontFamily: PVC, fontWeight: 600, fontSize: 40, letterSpacing: "0.22em", textTransform: "uppercase", color: C.accent, opacity: ease(frame, uAt, uAt + 8) }}>
            <Icon name="link" size={36} color={C.accent} stroke={2.6} />
            {url.slice(0, chars)}{chars < url.length || Math.floor(frame / 9) % 2 ? <span style={{ display: "inline-block", width: 3, height: 44, background: C.accent, marginLeft: 4 }} /> : null}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

function SceneX(props) {
  const { beat } = props;
  switch (beat.type) {
    case "hook": return <HookX {...props} />;
    case "problem": return <ListX {...props} items={beat.items} kind="bad" label={LABELS.problem} />;
    case "benefits": return <ListX {...props} items={beat.items} kind="good" label={LABELS.benefits} />;
    case "ui_demo": return <ListX {...props} items={beat.steps} kind="steps" label={LABELS.ui_demo} extra={beat.result || null} />;
    case "before_after": return <BeforeAfterX {...props} />;
    case "chat": return <ChatX {...props} />;
    case "stat": return <StatX {...props} />;
    case "cta": return <CtaX {...props} />;
    case "quote": return <StatementX {...props} type="quote" />;
    default: return <StatementX {...props} type="statement" />;
  }
}

/* ------------------------------------------------------------- captions: clean karaoke, real VO timing */
function CaptionsX({ phrases }) {
  const frame = useCurrentFrame();
  if (!Array.isArray(phrases) || !phrases.length) return null;
  const ph = phrases.find((p) => frame >= p.start && frame < p.end);
  if (!ph) return null;
  const text = ph.words.map((w) => w.t).join(" ");
  const { size } = fitText(text, { maxWidth: 900, maxLines: 2, maxSize: 76, minSize: 52, weight: 700, family: SERIF_FAM });
  const p = ease(frame, ph.start, ph.start + 5);
  const act = ph.words.reduce((a, w, i) => (frame >= w.s ? i : a), 0);
  return (
    <div style={{ position: "absolute", left: 70, right: 70, top: 1500, display: "flex", justifyContent: "center", opacity: p, transform: `translateY(${(1 - p) * 14}px)` }}>
      <div style={{ textAlign: "center", fontFamily: PVS, fontWeight: 700, fontSize: size, lineHeight: 1.18, color: C.text, textShadow: "0 3px 16px rgba(5,10,18,0.95)", ...LINING }}>
        {ph.words.map((w, i) => <span key={i} style={{ color: i === act && frame >= w.s ? C.accent : frame >= w.s ? C.text : "rgba(243,234,215,0.42)", marginRight: size * 0.26, display: "inline-block" }}>{w.t}</span>)}
      </div>
    </div>
  );
}

export function Explainer({ tl, props }) {
  const frame = useCurrentFrame();
  const brand = props.brand || {};
  const allText = tl.flatMap((b) => screenTexts(b));
  const captions = Array.isArray(props.captions) ? props.captions.map((ph) => ({ ...ph, words: normalizeCaptionWords(ph.words || [], allText) })) : [];
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: PVS }}>
      <Background />
      {tl.map((b, i) => {
        const lead = i === 0 ? 0 : HALF;
        const tail = i === tl.length - 1 ? 0 : HALF;
        const dur = b.frames + lead + tail;
        const words = Array.isArray(b.words) ? b.words.map((w) => [w[0], w[1] + lead]) : [];
        const beat = { ...b, lead, words };
        return (
          <Sequence key={i} from={b.from - lead} durationInFrames={dur} premountFor={20}>
            <Fade dur={dur} first={i === 0} last={i === tl.length - 1}>
              <SceneX beat={beat} frames={dur} brand={brand} />
            </Fade>
          </Sequence>
        );
      })}
      <TopBar tl={tl} brand={brand} />
      <CaptionsX phrases={captions} />
    </AbsoluteFill>
  );
}
function Fade({ dur, first, last, children }) {
  const frame = useCurrentFrame();
  const inP = first ? 1 : ease(frame, HALF, 3 * HALF);
  const outP = last ? 0 : ease(frame, dur - 2 * HALF - 2, dur - HALF);
  const y = (1 - inP) * 70 - outP * 70;
  return <AbsoluteFill style={{ opacity: Math.min(inP, 1 - outP), transform: `translateY(${y}px)` }}>{children}</AbsoluteFill>;
}
