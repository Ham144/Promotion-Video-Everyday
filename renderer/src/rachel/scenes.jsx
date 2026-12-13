// Rachel motion scenes v3: every scene is look-aware (device | bold | editorial) and animated end to end.
import React from "react";
import { AbsoluteFill, Img, Loop, OffthreadVideo, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { listPlan, segAt, shotPlan as ruleShotPlan } from "./rules.mjs";
import {
  SAFE, W, H, FONT, ANTON, SERIF, FONT_STACK, fam, lookOf, Kinetic, shotAt, idle, Para, FitLine, Icon, Typewriter, CountUp, PhoneFrame, BrowserFrame,
  Finger, Photo, Chip, Shine, QRCode, fitText, clamp, ease, pop, SNAP, spokenAt, voMoments, norm,
} from "./ui";

const items = (v, n) => (Array.isArray(v) ? v : []).filter(Boolean).slice(0, n);
const col = (style) => ({ position: "absolute", left: SAFE.x, width: SAFE.width, ...style });
const floatY = (frame, k = 0, amp = 10) => Math.sin((frame + k * 23) / 22) * amp;
const hlAt = (beat, word, fallback) => {
  const t = spokenAt(beat, word);
  return t == null ? fallback : t;
};

export function stepIcon(text, i) {
  const t = String(text || "").toLowerCase();
  const rules = [[/link|url|tempel|paste|website|ig\b|instagram/, "link"], [/qris|bayar|pay|transfer/, "qr"], [/wa\b|whatsapp|chat|kontak|konsul|dm|kirim pesan|hubungi/, "chat"],
    [/video|tonton|play/, "play"], [/kirim|antar|ongkir|deliver/, "send"], [/jadwal|booking|tanggal|book/, "cal"], [/pilih|choose|paket/, "star"], [/lokasi|alamat|maps/, "pin"]];
  for (const [re, name] of rules) if (re.test(t)) return name;
  return ["bolt", "check", "sparkle"][i % 3];
}

/* Headline block shared by most scenes, styled by look. */
/* Global (EN) videos: UI language + card checkout instead of QRIS. Set once per render from props.lang (RachelMotion). */
let UI_LANG = "id";
export function setUiLang(l) { UI_LANG = l === "en" ? "en" : "id"; }
const tx = (en, id) => (UI_LANG === "en" ? en : id);
/* UI chrome strings keyed by language: the one place for notification/time/eyebrow words. Never hardcode Indonesian chrome in scenes. */
const UI_STR = {
  en: { reminder: "REMINDER", now: "now", new: "New" },
  id: { reminder: "PENGINGAT", now: "sekarang", new: "Baru" },
};
const ui = (k) => (UI_STR[UI_LANG] || UI_STR.id)[k] || UI_STR.id[k];
const numLocale = () => (UI_LANG === "en" ? "en-US" : "id-ID");
/* On-screen URL text: no protocol/www/trailing slash. English renders drop the Indonesian landing path (/mulai):
   display only, the real link is unchanged (the site serves the same page at / and /mulai). ID renders keep /mulai. */
const dispUrl = (s) => {
  let t = String(s || "").replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/$/, "");
  if (UI_LANG === "en") t = t.replace(/\/mulai(?=[/?#]|$).*$/i, "");
  return t;
};
function CardForm({ w, palette, f, start }) {
  // Card checkout mock (Dodo-style): card number types in, Pay button, then success check.
  const frame = useCurrentFrame();
  const num = "4242 4242 4242 4242";
  const typed = Math.max(0, Math.min(num.length, Math.floor((frame - start - 4) * 1.4)));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: w * 0.035, width: "100%" }}>
      <div style={{ display: "flex", gap: w * 0.02 }}>
        {["VISA", "Mastercard", "AMEX"].map((t, i) => (
          <div key={i} style={{ padding: `${w * 0.012}px ${w * 0.025}px`, borderRadius: w * 0.015, background: i === 0 ? "#1a1f71" : i === 1 ? "#15151c" : "#2e77bb", color: "#fff", fontFamily: FONT_STACK, fontWeight: 800, fontSize: Math.max(22, w * 0.032) }}>{t}</div>
        ))}
      </div>
      <div style={{ fontFamily: FONT_STACK, fontWeight: 700, color: "#6b6b78", fontSize: Math.max(26, w * 0.036) }}>Card number</div>
      <div style={{ height: w * 0.14, borderRadius: w * 0.03, border: `4px solid ${palette.accent}`, background: "#fff", display: "flex", alignItems: "center", padding: `0 ${w * 0.04}px`, gap: w * 0.03, fontFamily: FONT_STACK, fontWeight: 700, fontSize: Math.max(30, w * 0.05), color: "#15151c", letterSpacing: 2 }}>
        <Icon name="lock" size={w * 0.05} color="#6b6b78" />{num.slice(0, typed)}
      </div>
      <div style={{ display: "flex", gap: w * 0.03 }}>
        {["12 / 29", "CVC •••"].map((t, i) => (
          <div key={i} style={{ flex: 1, height: w * 0.12, borderRadius: w * 0.03, border: "3px solid #dcdce3", background: "#fff", display: "flex", alignItems: "center", padding: `0 ${w * 0.035}px`, fontFamily: FONT_STACK, fontWeight: 700, fontSize: Math.max(26, w * 0.042), color: typed >= num.length ? "#15151c" : "#b0b0bb" }}>{t}</div>
        ))}
      </div>
    </div>
  );
}
function CardScreen({ palette, w, h, start, label }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const okAt = start + 44;
  const ok = spring({ frame: frame - okAt, fps, config: SNAP });
  const notif = spring({ frame: frame - okAt - 6, fps, config: { damping: 14 } });
  const pressed = frame >= okAt - 6 && frame < okAt;
  return (
    <div style={{ position: "absolute", inset: 0, background: "#f6f6f9" }}>
      <div style={{ height: w * 0.27, background: "#15151c", display: "flex", alignItems: "flex-end", justifyContent: "center", paddingBottom: w * 0.04, boxSizing: "border-box", gap: w * 0.02 }}>
        <Icon name="lock" size={w * 0.06} color="#fff" />
        <FitLine text="Secure checkout" maxWidth={w * 0.7} maxSize={Math.max(38, w * 0.07)} minSize={34} weight={800} color="#fff" align="center" />
      </div>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: w * 0.045, padding: `${w * 0.07}px ${w * 0.07}px 0` }}>
        <FitLine text={label || "Pay by card"} maxWidth={w * 0.85} maxSize={Math.max(34, w * 0.055)} minSize={30} weight={800} color="#15151c" align="center" />
        <CardForm w={w} palette={palette} start={start} />
        <div style={{ width: "100%", height: w * 0.15, borderRadius: w * 0.075, background: frame >= okAt ? palette.success : palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${pressed ? 0.94 : 1})` }}>
          {frame >= okAt ? <Icon name="check" size={w * 0.08} color="#fff" stroke={3.4} draw={ease(frame, okAt + 2, okAt + 12)} /> : <FitLine text="Pay" maxWidth={w * 0.6} maxSize={Math.max(34, w * 0.055)} minSize={30} weight={800} color={palette.onAccent} align="center" />}
        </div>
      </div>
      <div style={{ position: "absolute", left: w * 0.04, right: w * 0.04, top: interpolate(notif, [0, 1], [-w * 0.3, w * 0.12]), borderRadius: w * 0.05, background: "rgba(255,255,255,0.97)", padding: w * 0.035, display: "flex", gap: w * 0.03, alignItems: "center", boxShadow: "0 18px 40px rgba(0,0,0,0.25)", transform: `scale(${0.9 + 0.1 * ok})` }}>
        <div style={{ width: w * 0.1, height: w * 0.1, borderRadius: w * 0.025, background: palette.success, display: "flex", alignItems: "center", justifyContent: "center" }}>
          <Icon name="bell" size={w * 0.06} color="#fff" />
        </div>
        <FitLine text="Payment successful" maxWidth={w * 0.7} maxSize={Math.max(34, w * 0.05)} minSize={30} weight={800} color="#15151c" />
      </div>
    </div>
  );
}

function Head({ beat, palette, look, top = 230, maxLines = 2, maxSize, width = SAFE.width, left = SAFE.x, align, eyebrow, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = lookOf(look);
  const ms = maxSize || (look === "bold" ? 104 : look === "editorial" ? 92 : 80);
  const emph = hlAt(beat, beat.highlight, (beat.lead || 0) + 16);
  const lineP = ease(frame, 4, 22);
  return (
    <div style={{ position: "absolute", left, top, width }}>
      {look === "editorial" ? (
        <div style={{ display: "flex", alignItems: "center", gap: 18, marginBottom: 22, opacity: ease(frame, 0, 10) }}>
          <div style={{ fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 40, color: palette.accent }}>{String((index || 0) + 1).padStart(2, "0")}</div>
          <div style={{ height: 3, width: 140 * lineP, background: palette.accent }} />
          {eyebrow ? <FitLine text={eyebrow} maxWidth={width - 260} maxSize={30} weight={700} color={palette.muted} upper /> : null}
        </div>
      ) : eyebrow ? (
        <div style={{ marginBottom: 20, transform: `scale(${pop(frame, fps, 2)})`, transformOrigin: "left center", display: "inline-block" }}>
          <Chip palette={palette} bg={look === "bold" ? "#111" : palette.accent} color={look === "bold" ? "#fff" : palette.onAccent} size={32} style={{ fontFamily: fam(look === "bold" ? ANTON : FONT), fontWeight: look === "bold" ? 400 : 800, letterSpacing: look === "bold" ? "0.04em" : 0 }}>
            {fitText(look === "bold" ? String(eyebrow).toUpperCase() : eyebrow, { maxWidth: width - 80, maxLines: 1, maxSize: 32, minSize: 22, family: look === "bold" ? ANTON : FONT }).lines[0]}
          </Chip>
        </div>
      ) : null}
      <Kinetic text={beat.text || beat.headline} highlight={beat.highlight} palette={palette} look={look} maxWidth={width} maxLines={maxLines} maxSize={ms} minSize={44} align={align} delay={2} emphasisAt={emph} />
    </div>
  );
}

/* --------------------------------------------------------------- HOOK */
// small scale bump on every VO phrase start (cut-on-VO), 0..amp
const cutPunch = (frame, beat, amp = 0.05) => (beat.cuts || []).reduce((a, c) => {
  const d = frame - c;
  return d >= 0 && d <= 10 ? Math.max(a, Math.sin((d / 10) * Math.PI) * amp) : a;
}, 0);
function Confetti({ at, x, y, palette, n = 18, spread = 26 }) {
  const frame = useCurrentFrame();
  const d = frame - at;
  if (d < 0 || d > 40) return null;
  return (
    <>
      {Array.from({ length: n }).map((_, i) => {
        const ang = (i / n) * Math.PI * 2 + (i % 3) * 0.3;
        const v = spread * (0.6 + ((i * 37) % 10) / 14);
        const px = x + Math.cos(ang) * v * d * 0.9;
        const py = y + Math.sin(ang) * v * d * 0.9 + 0.9 * d * d;
        const c = [palette.accent, palette.accent2 || "#ffd84d", "#ffffff"][i % 3];
        return <div key={i} style={{ position: "absolute", left: px, top: py, width: i % 2 ? 18 : 12, height: i % 2 ? 10 : 22, background: c, borderRadius: 3, transform: `rotate(${d * 17 + i * 40}deg)`, opacity: 1 - d / 40 }} />;
      })}
    </>
  );
}
const firstPhoto = (assets, k = 0) => {
  const v = Object.values((assets && assets.photos) || {}).filter(Boolean);
  return v.length ? v[k % v.length] : null;
};
const brand_name = (beat) => beat.eyebrow || "";
const scrim = (bg, a = "cc") => (/^#[0-9a-f]{6}$/i.test(bg || "") ? `linear-gradient(180deg, ${bg}00 0%, ${bg}${a} 55%, ${bg} 82%)` : "linear-gradient(180deg, transparent, rgba(0,0,0,0.85))");

function HookBase({ beat, palette, look, frames, index, assets }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const emph = hlAt(beat, beat.highlight, (beat.lead || 0) + 18);
  const v = beat.variant;
  if (look === "bold") {
    const s = pop(frame, fps, 0);
    return (
      <AbsoluteFill>
        {beat.eyebrow ? (
          <div style={{ position: "absolute", left: 0, top: 300, transform: `translateX(${(1 - ease(frame, 0, 12)) * -700}px) rotate(-3deg)`, background: "#111", padding: "18px 40px 18px 84px" }}>
            <FitLine text={beat.eyebrow} maxWidth={760} maxSize={52} family={ANTON} weight={400} color="#fff" upper />
          </div>
        ) : null}
        <div style={{ position: "absolute", left: 60, width: W - 120, top: 420, height: 900, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${1 + 0.04 * Math.sin(frame / 14)})` }}>
          <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look="bold" maxWidth={W - 120} maxLines={4} maxSize={210} minSize={80} align="center" mode={v === "split" ? "rise" : "slam"} stagger={4} emphasisAt={emph} hlColor={palette.accent2 && palette.bg === palette.accent ? "#111" : undefined} />
        </div>
        {[0, 1, 2].map((i) => (
          <div key={i} style={{ position: "absolute", left: 80 + i * 60, top: 1330 + i * 18, height: 12, width: 520 - i * 160, background: i === 1 ? palette.accent2 : palette.text, opacity: 0.85, transformOrigin: "left", transform: `scaleX(${ease(frame, 10 + i * 4, 26 + i * 4) * s})` }} />
        ))}
      </AbsoluteFill>
    );
  }
  const photo = look === "editorial" ? firstPhoto(assets) : null;
  if (photo) {
    // magazine cover: masked photo panel top, serif headline underneath
    const m = 0.3 + 0.7 * ease(frame, 0, 16);
    return (
      <AbsoluteFill>
        <div style={{ position: "absolute", left: 0, top: 0, width: W, height: 1020, clipPath: `inset(0 0 ${(1 - m) * 100}% 0)` }}>
          <Photo src={photo} frame={frame} dur={frames} kb="in" style={{ width: W, height: 1020 }} position="center 25%" />
          <div style={{ position: "absolute", inset: 0, background: scrim(palette.bg, "66") }} />
        </div>
        <div style={{ position: "absolute", left: SAFE.x, top: 1250, height: 3, width: SAFE.width * ease(frame, 8, 30), background: palette.accent }} />
        <Head beat={beat} palette={palette} look={look} top={760} maxLines={3} maxSize={118} eyebrow={beat.eyebrow || brand_name(beat)} index={index} />
      </AbsoluteFill>
    );
  }
  if (look === "editorial") {
    return (
      <AbsoluteFill>
        <div style={{ position: "absolute", right: 70, top: 160, fontFamily: fam(SERIF), fontSize: 520, lineHeight: 1, color: "transparent", WebkitTextStroke: `3px ${palette.accent}`, opacity: 0.35 * ease(frame, 0, 20), transform: `translateY(${(1 - ease(frame, 0, 30)) * 80 + floatY(frame, 0, 8)}px)` }}>“</div>
        <Head beat={beat} palette={palette} look={look} top={420} maxLines={4} maxSize={136} eyebrow={beat.eyebrow || ui("new")} index={index} />
        <div style={{ position: "absolute", left: SAFE.x, top: 1290, height: 3, width: SAFE.width * ease(frame, 14, 40), background: palette.text, opacity: 0.4 }} />
      </AbsoluteFill>
    );
  }
  // device
  const shapes = ["sparkle", "bolt", "heart"];
  return (
    <AbsoluteFill>
      {v === "zoom" ? (
        <AbsoluteFill style={{ opacity: 0.16 }}>
          {[0, 1, 2, 3].map((r) => (
            <div key={r} style={{ position: "absolute", top: 230 + r * 300, whiteSpace: "nowrap", fontFamily: FONT_STACK, fontWeight: 800, fontSize: 250, color: "transparent", WebkitTextStroke: `4px ${palette.text}`, transform: `translateX(${(r % 2 ? -1 : 1) * frame * 5 - 500}px)` }}>
              {Array(6).fill(String(beat.highlight || beat.text || "").toUpperCase()).join(" · ")}
            </div>
          ))}
        </AbsoluteFill>
      ) : null}
      {v === "split" ? <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 900, background: palette.accent, transformOrigin: "top", transform: `scaleY(${ease(frame, 0, 14)}) skewY(-6deg)` }} /> : null}
      <div style={{ position: "absolute", left: 0, top: 0, width: W, height: H, transform: v === "zoom" ? `scale(${interpolate(spring({ frame, fps, config: { damping: 16 } }), [0, 1], [1.5, 1])})` : undefined }}>
        <Head beat={beat} palette={v === "split" ? { ...palette, text: palette.onAccent, accent: palette.text, onAccent: palette.bg } : palette} look={look} top={v === "split" ? 330 : 400} maxLines={4} maxSize={128} eyebrow={beat.eyebrow} index={index} />
      </div>
      {shapes.map((n, i) => {
        const s = pop(frame, fps, 10 + i * 5);
        return (
          <div key={n} style={{ position: "absolute", left: [760, 130, 640][i], top: [1150, 1210, 1330][i] + floatY(frame, i, 16), width: [150, 110, 90][i], height: [150, 110, 90][i], borderRadius: 36, background: i === 1 ? palette.accent2 : palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${s}) rotate(${(i % 2 ? -1 : 1) * (12 + Math.sin(frame / 18) * 8)}deg)`, boxShadow: "0 20px 50px rgba(0,0,0,0.3)" }}>
            <Icon name={n} size={[76, 56, 46][i]} color={i === 1 ? palette.onAccent2 : palette.onAccent} />
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------ PROBLEM */
function ProblemLegacy({ beat, palette, look, frames, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const list = items(beat.items, 4);
  const at = voMoments(beat, list.length, frames).map((t, i) => Math.max(6 + i * 6, t - 4));
  const strike = beat.variant === "strike";
  if (look === "bold") {
    // one problem at a time, huge; previous ones shrink into a crossed-out stack on top
    const cur = Math.max(0, at.filter((t) => frame >= t).length - 1);
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={86} index={index} />
        {list.map((t, i) => {
          if (i > cur) return null;
          const big = i === cur;
          const s = spring({ frame: frame - at[i], fps, config: SNAP });
          const y = big ? 820 : 520 + i * 92;
          return (
            <div key={i} style={{ position: "absolute", left: 60, width: W - 120, top: y, textAlign: big ? "center" : "left", transform: big ? `scale(${interpolate(s, [0, 1], [2.2, 1])}) rotate(${(1 - s) * -6}deg)` : undefined, opacity: big ? interpolate(s, [0, 0.3], [0, 1], clamp) : 0.55 }}>
              {big ? (
                <div style={{ display: "inline-block", background: "#111", padding: "18px 34px", transform: `rotate(${i % 2 ? 2 : -2}deg)` }}>
                  <Kinetic text={t} palette={{ ...palette, text: "#fff" }} look="bold" maxWidth={W - 200} maxLines={2} maxSize={150} minSize={70} align="center" mode="rise" stagger={2} />
                </div>
              ) : (
                <div style={{ position: "relative", display: "inline-block" }}>
                  <FitLine text={t} maxWidth={W - 160} maxSize={64} family={ANTON} weight={400} color={palette.text} upper />
                  <div style={{ position: "absolute", left: -10, right: -10, top: "52%", height: 8, background: palette.accent2 || palette.accent }} />
                </div>
              )}
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  if (look === "editorial") {
    return (
      <AbsoluteFill>
        <div style={{ position: "absolute", right: 40, top: 520, fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 900, lineHeight: 1, color: "transparent", WebkitTextStroke: `3px ${palette.accent}`, opacity: 0.28 * ease(frame, 0, 20), transform: `translateY(${floatY(frame, 1, 14)}px) rotate(${8 + Math.sin(frame / 30) * 3}deg)` }}>?</div>
        <Head beat={beat} palette={palette} look={look} top={260} maxLines={3} maxSize={104} index={index} eyebrow="Masalahnya" />
        {list.map((t, i) => {
          const p = ease(frame, at[i], at[i] + 14);
          const sp = ease(frame, at[i] + 16, at[i] + 28);
          return (
            <div key={i} style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top: 740 + i * 190, transform: `scale(${i === Math.max(0, at.filter((t2) => frame >= t2).length - 1) ? 1.03 : 1})`, transformOrigin: "left center" }}>
              <div style={{ height: 2, background: palette.text, opacity: 0.25, width: `${p * 100}%` }} />
              <div style={{ display: "flex", alignItems: "baseline", gap: 26, marginTop: 22, overflow: "hidden" }}>
                <div style={{ fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 60, color: palette.accent, transform: `translateY(${(1 - p) * 100}%)` }}>{String(i + 1).padStart(2, "0")}</div>
                <div style={{ position: "relative", transform: `translateY(${(1 - p) * 110}%)` }}>
                  <FitLine text={t} maxWidth={SAFE.width - 130} maxSize={86} family={SERIF} weight={400} color={palette.text} />
                  {strike ? <div style={{ position: "absolute", left: 0, top: "55%", height: 4, width: `${sp * 100}%`, background: palette.accent }} /> : null}
                </div>
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  // device: notification stack (chips) or checklist that gets struck (strike)
  if (strike) {
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={240} maxLines={2} index={index} />
        {list.map((t, i) => {
          const s = spring({ frame: frame - at[i], fps, config: { damping: 15, stiffness: 160 } });
          const sp = ease(frame, at[i] + 12, at[i] + 24);
          const shake = frame > at[i] + 24 && frame < at[i] + 34 ? Math.sin(frame * 2.4) * 8 : 0;
          return (
            <div key={i} style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top: 560 + i * 190, height: 160, borderRadius: 36, background: palette.surface, display: "flex", alignItems: "center", gap: 28, padding: "0 40px", boxSizing: "border-box", transform: `translateX(${(1 - s) * (i % 2 ? 900 : -900) + shake}px) rotate(${(1 - s) * (i % 2 ? 6 : -6)}deg)`, opacity: 1 - 0.35 * sp, boxShadow: "0 24px 50px rgba(0,0,0,0.25)" }}>
              <div style={{ width: 88, height: 88, borderRadius: 44, background: palette.danger, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, transform: `scale(${pop(frame, fps, at[i] + 8)})` }}>
                <Icon name="x" size={48} color="#fff" stroke={3.4} />
              </div>
              <div style={{ position: "relative" }}>
                <FitLine text={t} maxWidth={SAFE.width - 200} maxSize={56} weight={800} color={palette.surfaceText} />
                <div style={{ position: "absolute", left: -6, top: "52%", height: 7, borderRadius: 4, width: `${sp * 104}%`, background: palette.danger }} />
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  const shown = at.filter((t) => frame >= t - 2).length;
  return (
    <AbsoluteFill>
      <Head beat={beat} palette={palette} look={look} top={240} maxLines={2} index={index} />
      {list.map((t, i) => {
        if (frame < at[i] - 2) return null;
        const s = spring({ frame: frame - at[i], fps, config: { damping: 14, stiffness: 170 } });
        const slot = shown - 1 - i; // newest on top
        const y = 560 + slot * 200;
        const yPrev = 560 + Math.max(0, slot - 1) * 200;
        const yy = slot === 0 ? interpolate(s, [0, 1], [380, y]) : interpolate(spring({ frame: frame - at[shown - 1], fps, config: { damping: 16 } }), [0, 1], [yPrev, y]);
        return (
          <div key={i} style={{ position: "absolute", left: SAFE.x - 10, width: SAFE.width + 20, top: yy, borderRadius: 40, background: palette.isDark ? "rgba(255,255,255,0.93)" : "#fff", padding: "28px 34px", boxSizing: "border-box", display: "flex", gap: 26, alignItems: "center", opacity: interpolate(s, [0, 0.3], [0, 1], clamp), transform: `scale(${0.9 + 0.1 * s})`, boxShadow: "0 26px 60px rgba(0,0,0,0.3)" }}>
            <div style={{ width: 92, height: 92, borderRadius: 24, background: palette.danger, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
              <Icon name="alert" size={52} color="#fff" stroke={2.8} />
            </div>
            <div style={{ flex: 1 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontFamily: FONT_STACK, fontWeight: 700, fontSize: 26, color: "#8a8a96", marginBottom: 6 }}>
                <span>{ui("reminder")}</span><span>{ui("now")}</span>
              </div>
              <FitLine text={t} maxWidth={SAFE.width - 190} maxSize={52} weight={800} color="#15151c" />
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------ UI DEMO */
// An animated app flow: form typing -> tap -> (QRIS scan / WhatsApp send / checklist) -> loading -> result reveal.
function AppHeader({ palette, brand, w, sub }) {
  return (
    <div style={{ height: w * 0.27, background: palette.accent, display: "flex", alignItems: "flex-end", padding: `0 ${w * 0.06}px ${w * 0.04}px`, boxSizing: "border-box", gap: w * 0.03 }}>
      <div style={{ width: w * 0.11, height: w * 0.11, borderRadius: "50%", background: palette.onAccent, color: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: w * 0.055 }}>
        {String(brand.name || "?").trim().charAt(0).toUpperCase()}
      </div>
      <div>
        <FitLine text={brand.name} maxWidth={w * 0.7} maxSize={Math.max(38, w * 0.06)} minSize={34} weight={800} color={palette.onAccent} />
        {sub ? <FitLine text={sub} maxWidth={w * 0.7} maxSize={Math.max(26, w * 0.04)} minSize={22} weight={600} color={palette.onAccent} /> : null}
      </div>
    </div>
  );
}
function ScreenSlide({ start, end, children }) {
  const frame = useCurrentFrame();
  if (frame < start - 1 || (end != null && frame > end + 12)) return null;
  const pin = ease(frame, start, start + 8);
  const pout = end == null ? 0 : ease(frame, end, end + 8);
  return <div style={{ position: "absolute", inset: 0, transform: `translateX(${(1 - pin) * 100 - pout * 35}%)`, boxShadow: pin < 1 ? "-20px 0 40px rgba(0,0,0,0.25)" : undefined }}>{children}</div>;
}
function FormScreen({ beat, palette, brand, w, h, start, typedAt, tap }) {
  const frame = useCurrentFrame();
  const input = String(beat.input || "").slice(0, 60);
  const cps = Math.max(30, input.length / Math.max(0.4, (typedAt - start - 4) / 30)); // v5: snappier typing
  const pressed = frame >= tap && frame < tap + 5;
  const loading = frame >= tap + 6;
  const lp = ease(frame, tap + 6, tap + 30);
  return (
    <div style={{ position: "absolute", inset: 0, background: palette.surface }}>
      <AppHeader palette={palette} brand={brand} w={w} sub={beat.input_label || null} />
      <div style={{ padding: w * 0.07, display: "flex", flexDirection: "column", gap: w * 0.045 }}>
        <FitLine text={beat.input_label || stepText(beat, 0)} maxWidth={w * 0.86} maxSize={Math.max(34, w * 0.052)} minSize={30} weight={700} color={palette.surfaceMuted} />
        <div style={{ height: w * 0.16, borderRadius: w * 0.04, border: `4px solid ${frame > start + 4 ? palette.accent : "#dcdce3"}`, display: "flex", alignItems: "center", gap: w * 0.025, padding: `0 ${w * 0.04}px`, overflow: "hidden", background: "#fff" }}>
          <Icon name={stepIcon(input, 0) === "link" ? "link" : "chat"} size={w * 0.06} color={palette.surfaceMuted} />
          <Typewriter text={input} start={start + 3} cps={cps} color="#15151c" size={Math.min(Math.max(34, w * 0.05), fitText(input, { maxWidth: w * 0.7, maxLines: 1, maxSize: Math.max(34, w * 0.05), minSize: 26, weight: 600 }).size)} />
        </div>
        <div style={{ position: "relative", height: w * 0.16, borderRadius: w * 0.08, background: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${pressed ? 0.94 : 1})`, overflow: "hidden" }}>
          {loading ? (
            <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${lp * 100}%`, background: "rgba(255,255,255,0.28)" }} />
          ) : null}
          <FitLine text={loading ? (lp < 1 ? tx("Processing…", "Memproses…") : tx("✓ Done", "✓ Berhasil")) : beat.button || tx("Continue", "Lanjut")} maxWidth={w * 0.7} maxSize={Math.max(34, w * 0.055)} minSize={30} weight={800} color={palette.onAccent} align="center" />
        </div>
        {items(beat.steps, 3).map((s, i) => {
          const done = frame >= tap + 8 + i * 6;
          return (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: w * 0.03, opacity: frame > start + 8 ? 1 : 0 }}>
              <div style={{ width: w * 0.075, height: w * 0.075, borderRadius: "50%", background: done ? palette.success : "#e6e6ec", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${done ? 1 + 0.25 * Math.max(0, 1 - (frame - tap - 8 - i * 6) / 8) : 1})` }}>
                {done ? <Icon name="check" size={w * 0.05} color="#fff" stroke={3.4} draw={ease(frame, tap + 8 + i * 6, tap + 16 + i * 6)} /> : null}
              </div>
              <FitLine text={s} maxWidth={w * 0.72} maxSize={Math.max(34, w * 0.048)} minSize={30} weight={700} color={done ? "#15151c" : "#9a9aa6"} />
            </div>
          );
        })}
      </div>
    </div>
  );
}
function stepText(beat, i) {
  return items(beat.steps, 3)[i] || "";
}
function QrisScreen({ palette, w, h, start, label }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const draw = ease(frame, start + 4, start + 22);
  const scan = ((frame - start - 20) % 26) / 26;
  const okAt = start + 44;
  const ok = spring({ frame: frame - okAt, fps, config: SNAP });
  const notif = spring({ frame: frame - okAt - 6, fps, config: { damping: 14 } });
  return (
    <div style={{ position: "absolute", inset: 0, background: "#f6f6f9" }}>
      <div style={{ height: w * 0.27, background: "#15151c", display: "flex", alignItems: "flex-end", justifyContent: "center", paddingBottom: w * 0.04, boxSizing: "border-box" }}>
        <FitLine text="QRIS" maxWidth={w * 0.5} maxSize={Math.max(38, w * 0.08)} minSize={34} weight={800} color="#fff" align="center" />
      </div>
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: w * 0.04, paddingTop: w * 0.08 }}>
        <FitLine text={label || "Scan untuk bayar"} maxWidth={w * 0.85} maxSize={Math.max(34, w * 0.055)} minSize={30} weight={800} color="#15151c" align="center" />
        <div style={{ position: "relative", padding: w * 0.04, background: "#fff", borderRadius: w * 0.05, boxShadow: "0 16px 40px rgba(0,0,0,0.12)" }}>
          <QRCode size={w * 0.6} draw={draw} color="#15151c" />
          {frame > start + 20 && frame < okAt ? <div style={{ position: "absolute", left: w * 0.02, right: w * 0.02, top: w * 0.04 + scan * w * 0.6, height: 6, background: palette.accent, boxShadow: `0 0 24px ${palette.accent}` }} /> : null}
          {frame >= okAt ? (
            <div style={{ position: "absolute", inset: 0, borderRadius: w * 0.05, background: "rgba(255,255,255,0.9)", display: "flex", alignItems: "center", justifyContent: "center" }}>
              <div style={{ width: w * 0.32, height: w * 0.32, borderRadius: "50%", background: palette.success, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${ok})` }}>
                <Icon name="check" size={w * 0.2} color="#fff" stroke={3.4} draw={ease(frame, okAt + 2, okAt + 12)} />
              </div>
            </div>
          ) : null}
        </div>
      </div>
      <div style={{ position: "absolute", left: w * 0.04, right: w * 0.04, top: interpolate(notif, [0, 1], [-w * 0.3, w * 0.12]), borderRadius: w * 0.05, background: "rgba(255,255,255,0.97)", padding: w * 0.035, display: "flex", gap: w * 0.03, alignItems: "center", boxShadow: "0 18px 40px rgba(0,0,0,0.25)" }}>
        <div style={{ width: w * 0.1, height: w * 0.1, borderRadius: w * 0.025, background: palette.success, display: "flex", alignItems: "center", justifyContent: "center" }}>
          <Icon name="bell" size={w * 0.06} color="#fff" />
        </div>
        <FitLine text="Pembayaran berhasil" maxWidth={w * 0.7} maxSize={Math.max(34, w * 0.05)} minSize={30} weight={800} color="#15151c" />
      </div>
    </div>
  );
}
function WaSendScreen({ beat, palette, brand, w, h, start, sendAt }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const msg = String(beat.input || beat.steps?.[0] || tx("Hi", "Halo")).slice(0, 60);
  const cps = Math.max(14, msg.length / Math.max(0.5, (sendAt - start - 8) / 30));
  const sent = frame >= sendAt;
  const b = spring({ frame: frame - sendAt, fps, config: { damping: 14 } });
  const { size, lines } = fitText(msg, { maxWidth: w * 0.66, maxLines: 4, maxSize: Math.max(36, w * 0.062), minSize: 34, weight: 600 });
  return (
    <div style={{ position: "absolute", inset: 0, background: "#ece5dd" }}>
      <div style={{ height: w * 0.27, background: "#075e54", display: "flex", alignItems: "flex-end", padding: `0 ${w * 0.05}px ${w * 0.04}px`, gap: w * 0.03, boxSizing: "border-box" }}>
        <div style={{ width: w * 0.1, height: w * 0.1, borderRadius: "50%", background: palette.accent, color: palette.onAccent, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: w * 0.05 }}>{String(brand.name || "?").charAt(0).toUpperCase()}</div>
        <div><FitLine text={brand.name} maxWidth={w * 0.7} maxSize={Math.max(34, w * 0.055)} minSize={30} weight={800} color="#fff" /><FitLine text="online" maxWidth={w * 0.4} maxSize={Math.max(26, w * 0.035)} minSize={22} weight={600} color="#c9f1e8" /></div>
      </div>
      {sent ? (
        <div style={{ position: "absolute", right: w * 0.04, top: interpolate(b, [0, 1], [h - w * 0.3, w * 0.34]), maxWidth: w * 0.72, background: "#dcf8c6", borderRadius: w * 0.035, padding: `${w * 0.025}px ${w * 0.035}px`, fontFamily: FONT_STACK, fontWeight: 600, fontSize: size, color: "#111", lineHeight: 1.25, boxShadow: "0 2px 4px rgba(0,0,0,0.12)" }}>
          {lines.map((l, i) => <div key={i} style={{ whiteSpace: "nowrap" }}>{l}</div>)}
          <div style={{ textAlign: "right", fontSize: size * 0.7, color: frame > sendAt + 18 ? "#34b7f1" : "#888" }}>✓✓</div>
        </div>
      ) : null}
      <div style={{ position: "absolute", left: w * 0.03, right: w * 0.03, bottom: w * 0.05, height: w * 0.14, display: "flex", gap: w * 0.02, alignItems: "center" }}>
        <div style={{ flex: 1, height: "100%", borderRadius: w * 0.07, background: "#fff", display: "flex", alignItems: "center", padding: `0 ${w * 0.04}px`, overflow: "hidden" }}>
          {!sent ? <Typewriter text={msg} start={start + 8} cps={cps} color="#111" size={Math.min(Math.max(32, w * 0.05), fitText(msg, { maxWidth: w * 0.62, maxLines: 1, maxSize: Math.max(32, w * 0.05), minSize: 26 }).size)} /> : <span style={{ fontFamily: FONT_STACK, fontSize: Math.max(30, w * 0.04), color: "#999" }}>{tx("Message", "Ketik pesan")}</span>}
        </div>
        <div style={{ width: w * 0.14, height: w * 0.14, borderRadius: "50%", background: "#128c7e", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${frame >= sendAt - 3 && frame < sendAt + 5 ? 0.88 : 1})` }}>
          <Icon name="send" size={w * 0.065} color="#fff" />
        </div>
      </div>
    </div>
  );
}
function CheckScreen({ beat, palette, brand, w, start, text, i }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - start - 10, fps, config: SNAP });
  return (
    <div style={{ position: "absolute", inset: 0, background: palette.surface }}>
      <AppHeader palette={palette} brand={brand} w={w} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: w * 0.06, paddingTop: w * 0.16 }}>
        <div style={{ width: w * 0.4, height: w * 0.4, borderRadius: w * 0.1, background: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${s}) rotate(${(1 - s) * -20}deg)` }}>
          <Icon name={stepIcon(text, i)} size={w * 0.22} color={palette.onAccent} />
        </div>
        <div style={{ padding: `0 ${w * 0.08}px`, textAlign: "center" }}>
          <Kinetic text={text} palette={{ ...palette, text: "#15151c" }} look="device" maxWidth={w * 0.84} maxLines={3} maxSize={Math.max(38, w * 0.085)} minSize={34} minSize={w * 0.045} align="center" delay={start + 12} />
        </div>
      </div>
    </div>
  );
}
function ResultScreen({ beat, palette, brand, w, start }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lp = ease(frame, start + 4, start + 30);
  const reveal = spring({ frame: frame - start - 32, fps, config: SNAP });
  const isVideo = /video|konten|poster|foto/i.test(String(beat.result || "") + String(beat.text || ""));
  return (
    <div style={{ position: "absolute", inset: 0, background: palette.surface }}>
      <AppHeader palette={palette} brand={brand} w={w} />
      {frame < start + 32 ? (
        <div style={{ padding: w * 0.08, paddingTop: w * 0.3, display: "flex", flexDirection: "column", alignItems: "center", gap: w * 0.05 }}>
          <div style={{ width: w * 0.24, height: w * 0.24, borderRadius: "50%", border: `${w * 0.025}px solid #e6e6ec`, borderTopColor: palette.accent, transform: `rotate(${frame * 14}deg)` }} />
          <div style={{ width: "100%", height: w * 0.035, borderRadius: w * 0.02, background: "#e6e6ec", overflow: "hidden" }}>
            <div style={{ width: `${lp * 100}%`, height: "100%", background: palette.accent }} />
          </div>
          <FitLine text={`${tx("Processing…", "Memproses…")} ${Math.round(lp * 100)}%`} maxWidth={w * 0.8} maxSize={Math.max(34, w * 0.05)} minSize={30} weight={700} color="#6b6b78" align="center" />
        </div>
      ) : (
        <div style={{ padding: w * 0.06, display: "flex", flexDirection: "column", gap: w * 0.045, alignItems: "center" }}>
          {isVideo ? (
            <div style={{ display: "flex", gap: w * 0.03, marginTop: w * 0.05 }}>
              {[palette.accent, palette.accent2, palette.success].map((c, i) => {
                const s = spring({ frame: frame - start - 32 - i * 4, fps, config: SNAP });
                return (
                  <div key={i} style={{ width: w * 0.26, height: w * 0.46, borderRadius: w * 0.04, background: `linear-gradient(160deg, ${c}, #15151c)`, transform: `scale(${s}) translateY(${floatY(frame, i, 6)}px)`, display: "flex", alignItems: "center", justifyContent: "center" }}>
                    <div style={{ width: w * 0.1, height: w * 0.1, borderRadius: "50%", background: "rgba(255,255,255,0.92)", display: "flex", alignItems: "center", justifyContent: "center" }}><Icon name="play" size={w * 0.05} color="#111" /></div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div style={{ marginTop: w * 0.12, width: w * 0.36, height: w * 0.36, borderRadius: "50%", background: palette.success, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${reveal})` }}>
              <Icon name="check" size={w * 0.22} color="#fff" stroke={3.2} draw={ease(frame, start + 34, start + 46)} />
            </div>
          )}
          <div style={{ transform: `scale(${reveal})` }}>
            <Chip palette={palette} bg={palette.success} color="#fff" size={Math.max(34, w * 0.048)}>
              <Icon name="check" size={w * 0.05} color="#fff" stroke={3.2} />
              {fitText(beat.result || tx("Done", "Selesai"), { maxWidth: w * 0.72, maxLines: 1, maxSize: Math.max(34, w * 0.048), minSize: 28, weight: 700 }).lines[0]}
            </Chip>
          </div>
        </div>
      )}
    </div>
  );
}

function planFlow(beat, frames) {
  // screens: form, then one per later step (qr/chat/check), then result
  const steps = items(beat.steps, 3);
  const kinds = ["form"];
  steps.slice(1).forEach((s, i) => {
    const k = stepIcon(s, i + 1);
    kinds.push(k === "qr" ? "qr" : k === "chat" || k === "send" ? "wa" : "check");
  });
  if (beat.result || kinds.length < 2) kinds.push("result");
  const k = kinds.length;
  const lead = beat.lead || 0;
  const usable = frames - lead - 18;
  const starts = kinds.map((_, i) => Math.round(lead + 2 + (usable * i) / k));
  return { kinds, starts, steps };
}

function Flow({ beat, palette, brand, frames, w, h, plan }) {
  const { kinds, starts, steps } = plan;
  return kinds.map((kd, i) => {
    const st = starts[i];
    const end = starts[i + 1];
    const slot = (end || frames) - st;
    const tap = st + Math.max(16, Math.round(slot * 0.4));
    let el = null;
    if (kd === "form") el = <FormScreen beat={beat} palette={palette} brand={brand} w={w} h={h} start={st} typedAt={tap - 6} tap={tap} />;
    else if (kd === "qr") el = UI_LANG === "en" ? <CardScreen palette={palette} w={w} h={h} start={st} label={steps[i] || null} /> : <QrisScreen palette={palette} w={w} h={h} start={st} label={steps[i] || null} />;
    else if (kd === "wa") el = <WaSendScreen beat={{ ...beat, input: beat.input || steps[i] }} palette={palette} brand={brand} w={w} h={h} start={st} sendAt={tap} />;
    else if (kd === "check") el = <CheckScreen beat={beat} palette={palette} brand={brand} w={w} start={st} text={steps[i] || ""} i={i} />;
    else el = <ResultScreen beat={beat} palette={palette} brand={brand} w={w} start={st} />;
    return <ScreenSlide key={i} start={i === 0 ? -20 : st} end={end}>{el}</ScreenSlide>;
  });
}
function fingerFor(plan, frames, w, h) {
  const pts = [];
  const taps = [];
  plan.kinds.forEach((kd, i) => {
    const st = plan.starts[i];
    const end = plan.starts[i + 1] || frames;
    const tap = st + Math.max(16, Math.round((end - st) * 0.4));
    if (kd === "form") { pts.push([w * 0.8, h * 0.85, st + 4], [w * 0.5, w * 0.27 + w * 0.07 * 2 + w * 0.052 + w * 0.16 + w * 0.045 + w * 0.08, tap - 4]); taps.push(tap); }
    if (kd === "wa") { pts.push([w * 0.6, h * 0.7, st + 6], [w * 0.9, h - w * 0.12, tap - 3]); taps.push(tap); }
    if (kd === "check" || kd === "qr" || kd === "result") pts.push([w * 0.75, h * 0.8, st + 10]);
  });
  pts.sort((a, b) => a[2] - b[2]);
  return { pts, taps };
}

function UIDemoBase({ beat, palette, brand, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const plan = planFlow(beat, frames);
  const v = beat.variant;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 110 } });
  const cur = plan.starts.filter((t) => frame >= t).length - 1;
  if (v === "browser") {
    const bw = 940, bh = 860;
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={look === "bold" ? 96 : 76} index={index} />
        <div style={{ position: "absolute", left: (W - bw) / 2, top: 470, transform: `translateY(${(1 - enter) * 300}px) perspective(1600px) rotateX(${(1 - enter) * 18}deg) scale(${1 + 0.03 * ease(frame, 0, frames)})` }}>
          <BrowserFrame palette={palette} width={bw} height={bh} urlNode={<Typewriter text={beat.input || ""} start={plan.starts[0] + 4} cps={24} color={palette.isDark ? "#ddd" : "#333"} size={28} />}>
            <div style={{ position: "absolute", inset: 0 }}><Flow beat={beat} palette={palette} brand={brand} frames={frames} w={bw} h={bh - 92} plan={plan} /></div>
          </BrowserFrame>
        </div>
      </AbsoluteFill>
    );
  }
  const split = v === "steps" || look === "editorial";
  const pw = split ? 540 : 620;
  const ph = split ? 1000 : 920;
  const px = split ? W - pw - 70 : (W - pw) / 2;
  const py = split ? 330 : 420;
  const tilt = (1 - enter) * 24 + Math.sin(frame / 40) * 3;
  const { pts, taps } = fingerFor(plan, frames, pw - 32, ph - 32);
  return (
    <AbsoluteFill>
      {split ? (
        <div style={{ position: "absolute", left: SAFE.x - 4, top: 330, width: W - pw - 50 - SAFE.x - 10 }}>
          <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look={look} maxWidth={W - pw - 50 - SAFE.x - 10} maxLines={4} maxSize={look === "bold" ? 92 : 70} minSize={40} delay={2} />
          <div style={{ marginTop: 50, display: "flex", flexDirection: "column", gap: 34 }}>
            {plan.steps.map((s, i) => {
              const active = i === Math.min(cur, plan.steps.length - 1);
              const done = cur > i;
              const sp = spring({ frame: frame - (plan.starts[i] || 0) - 2, fps, config: SNAP });
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 20, opacity: 0.35 + 0.65 * sp, transform: `translateX(${(1 - sp) * -60}px) scale(${active ? 1.06 : 1})`, transformOrigin: "left center" }}>
                  <div style={{ width: 72, height: 72, borderRadius: look === "bold" ? 8 : 36, flexShrink: 0, background: done ? palette.success : active ? palette.accent : "transparent", border: `4px solid ${done ? palette.success : palette.accent}`, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: fam(look === "bold" ? ANTON : look === "editorial" ? SERIF : FONT), fontSize: 38, fontWeight: 800, color: done || active ? palette.onAccent : palette.text }}>
                    {done ? <Icon name="check" size={40} color="#fff" stroke={3.4} /> : i + 1}
                  </div>
                  <div style={{ width: W - pw - 50 - SAFE.x - 110 }}>
                    <Para text={s} palette={palette} maxWidth={W - pw - 50 - SAFE.x - 110} maxLines={2} maxSize={44} minSize={26} weight={700} color={palette.text} family={look === "editorial" ? SERIF : FONT} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <Head beat={beat} palette={palette} look={look} top={205} maxLines={2} maxSize={look === "bold" ? 84 : 68} index={index} />
      )}
      <div style={{ position: "absolute", left: px, top: py, transform: `translateY(${(1 - enter) * 500}px) perspective(1800px) rotateY(${split ? -tilt : tilt * 0.5}deg) rotateZ(${(1 - enter) * -6}deg)` }}>
        <PhoneFrame palette={palette} width={pw} height={ph}>
          <Flow beat={beat} palette={palette} brand={brand} frames={frames} w={pw - 32} h={ph - 32} plan={plan} />
          <Finger path={pts} tapAt={taps} color={palette.accent} ring="#15151c" />
        </PhoneFrame>
      </div>
    </AbsoluteFill>
  );
}

/* --------------------------------------------------------------- CHAT */
function TypingDots({ color = "#999", size = 16 }) {
  const frame = useCurrentFrame();
  return (
    <div style={{ display: "flex", gap: size * 0.6, padding: `${size * 0.4}px ${size * 0.3}px` }}>
      {[0, 1, 2].map((i) => <div key={i} style={{ width: size, height: size, borderRadius: size, background: color, transform: `translateY(${Math.sin((frame - i * 4) / 3.2) * size * 0.45}px)` }} />)}
    </div>
  );
}
function chatPlan(beat, frames) {
  const msgs = items(beat.messages, 3).map((m) => ({ from: m.from === "brand" ? "brand" : "customer", text: String(m.text || "") }));
  const at = voMoments(beat, msgs.length, frames).map((t, i) => Math.max(14 + i * 26, t + 6));
  return { msgs, at };
}
function ChatLegacy({ beat, palette, brand, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { msgs, at } = chatPlan(beat, frames);
  const dm = beat.variant === "dm";
  if (look === "bold") {
    // no device: giant bubbles on the color field, typing dots between
    let y = 0;
    const laidB = msgs.map((m) => {
      const { size, lines } = fitText(m.text, { maxWidth: 820, maxLines: 4, maxSize: 74, minSize: 50, weight: 800 });
      const hgt = lines.length * size * 1.18 + 84;
      const o = { size, lines, top: y, hgt };
      y += hgt + 40;
      return o;
    });
    // smooth auto-scroll: each new bubble pushes older ones up when the 820px stage is full
    let scrollS = 0;
    let prevW = 0;
    laidB.forEach((m, i) => {
      const w = Math.max(prevW, m.top + m.hgt - 820);
      scrollS += (w - prevW) * ease(frame, at[i] - 18, at[i] - 6);
      prevW = w;
    });
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={96} index={index} />
        <div style={{ position: "absolute", left: 0, right: 0, top: 520, height: 820, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: 0, right: 0, top: 0, transform: `translateY(${-scrollS}px)`, transition: "none" }}>
        {msgs.map((m, i) => {
          const brandSide = m.from === "brand";
          const { size, lines, top, hgt } = laidB[i];
          const typing = frame >= at[i] - 18 && frame < at[i];
          const s = spring({ frame: frame - at[i], fps, config: SNAP });
          if (frame < at[i] - 18) return null;
          return (
            <div key={i} style={{ position: "absolute", top, [brandSide ? "right" : "left"]: 60, maxWidth: 920, padding: "40px 52px", borderRadius: 52, [brandSide ? "borderBottomRightRadius" : "borderBottomLeftRadius"]: 10, background: brandSide ? palette.accent2 || "#111" : "#fff", color: brandSide ? palette.onAccent2 || "#fff" : "#111", fontFamily: FONT_STACK, fontWeight: 800, fontSize: size, lineHeight: 1.18, transform: `scale(${typing ? 1 : s}) rotate(${(brandSide ? 1.5 : -1.5) + Math.sin((frame + i * 20) / 24) * 0.8}deg) translate(${Math.cos((frame + i * 41) / 26) * 10}px, ${Math.sin((frame + i * 30) / 20) * 16}px)`, transformOrigin: brandSide ? "right bottom" : "left bottom", boxShadow: "0 24px 50px rgba(0,0,0,0.3)" }}>
              {typing ? <TypingDots color={brandSide ? palette.onAccent2 || "#fff" : "#111"} size={26} /> : lines.map((l, k) => <div key={k} style={{ whiteSpace: "nowrap" }}>{l}</div>)}
            </div>
          );
        })}
        </div>
        </div>
      </AbsoluteFill>
    );
  }
  const side = false; // editorial now uses the centered phone too (readable text beats the side layout)
  const pw = 680;
  const ph = 960;
  const px = (W - pw) / 2;
  const py = 380;
  const sw = pw - 32;
  const enter = spring({ frame, fps, config: { damping: 16, stiffness: 110 } });
  // layout bubbles in screen coords and scroll when needed
  let y = sw * 0.32;
  const laid = msgs.map((m, i) => {
    const { size, lines } = fitText(m.text, { maxWidth: sw * 0.7, maxLines: 6, maxSize: 40, minSize: 34, weight: 600 });
    const hgt = lines.length * size * 1.28 + sw * 0.07 + (m.from === "brand" ? 0 : size * 0.9);
    const o = { ...m, size, lines, top: y, hgt };
    y += hgt + sw * 0.035;
    return o;
  });
  const visibleBottom = laid.filter((m, i) => frame >= at[i] - 16).reduce((a, m) => Math.max(a, m.top + m.hgt), 0);
  const scroll = Math.max(0, visibleBottom - (ph - 32 - sw * 0.24));
  const headBg = dm ? `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})` : "#075e54";
  const custTyping = (i) => msgs[i].from === "customer" && frame >= at[i] - 22 && frame < at[i];
  const curType = msgs.findIndex((m, i) => custTyping(i));
  return (
    <AbsoluteFill>
      {side ? (
        <div style={{ position: "absolute", left: SAFE.x, top: 380, width: W - pw - 40 - SAFE.x - 10 }}>
          <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look={look} maxWidth={W - pw - 40 - SAFE.x} maxLines={5} maxSize={80} minSize={40} delay={2} />
        </div>
      ) : (
        <Head beat={beat} palette={palette} look={look} top={look === "editorial" ? 190 : 205} maxLines={look === "editorial" ? 2 : 1} maxSize={look === "editorial" ? 66 : 70} index={index} />
      )}
      <div style={{ position: "absolute", left: px, top: py, transform: `translateY(${(1 - enter) * 600}px) perspective(1800px) rotateY(${side ? -10 + Math.sin(frame / 50) * 2 : Math.sin(frame / 45) * 4}deg) rotateZ(${side ? 2 : 0}deg) scale(${1 + 0.04 * ease(frame, 0, frames)})` }}>
        <PhoneFrame palette={palette} width={pw} height={ph} screenBg={dm ? "#fff" : "#ece5dd"}>
          <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: sw * 0.27, background: headBg, zIndex: 5, display: "flex", alignItems: "flex-end", gap: sw * 0.03, padding: `0 ${sw * 0.05}px ${sw * 0.035}px`, boxSizing: "border-box" }}>
            <div style={{ width: sw * 0.11, height: sw * 0.11, borderRadius: "50%", background: palette.surface, color: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: sw * 0.055 }}>{String(brand.name || "?").charAt(0).toUpperCase()}</div>
            <div>
              <FitLine text={brand.name} maxWidth={sw * 0.7} maxSize={40} minSize={30} weight={800} color="#fff" />
              <FitLine text={msgs.some((m, i) => m.from === "brand" && frame >= at[i] - 18 && frame < at[i]) ? tx("typing…", "mengetik…") : "online"} maxWidth={sw * 0.5} maxSize={28} minSize={26} weight={600} color="#d8f5ee" />
            </div>
          </div>
          <div style={{ position: "absolute", left: 0, right: 0, top: 0, transform: `translateY(${-scroll}px)` }}>
            {laid.map((m, i) => {
              const brandSide = m.from === "brand";
              const typingBrand = brandSide && frame >= at[i] - 18 && frame < at[i];
              if (frame < at[i] && !typingBrand) return null;
              const s = spring({ frame: frame - at[i], fps, config: { damping: 13, stiffness: 190 } });
              const bg = brandSide ? "#fff" : dm ? palette.accent : "#dcf8c6";
              const fg = !brandSide && dm ? palette.onAccent : "#111";
              return (
                <div key={i} style={{ position: "absolute", top: m.top, [brandSide ? "left" : "right"]: sw * 0.04, maxWidth: sw * 0.76, background: bg, borderRadius: sw * 0.04, padding: `${sw * 0.025}px ${sw * 0.035}px`, fontFamily: FONT_STACK, fontWeight: 600, fontSize: m.size, lineHeight: 1.28, color: fg, boxShadow: "0 2px 6px rgba(0,0,0,0.12)", transform: `scale(${typingBrand ? 1 : s}) translate(${Math.cos((frame + i * 37) / 29) * 4}px, ${(typingBrand ? 0 : (1 - s) * 30) + Math.sin((frame + i * 31) / 21) * 6}px) rotate(${Math.sin((frame + i * 19) / 33) * 0.8}deg)`, transformOrigin: brandSide ? "left top" : "right top" }}>
                  {typingBrand ? <TypingDots size={sw * 0.025} /> : m.lines.map((l, k) => <div key={k} style={{ whiteSpace: "nowrap" }}>{l}</div>)}
                  {!typingBrand && !brandSide ? <div style={{ textAlign: "right", fontSize: m.size * 0.7, color: frame > at[i] + 14 ? "#34b7f1" : "#999", marginTop: -4 }}>✓✓</div> : null}
                </div>
              );
            })}
          </div>
          <div style={{ position: "absolute", left: sw * 0.03, right: sw * 0.03, bottom: sw * 0.04, height: sw * 0.13, display: "flex", gap: sw * 0.02, alignItems: "center", zIndex: 6 }}>
            <div style={{ flex: 1, height: "100%", borderRadius: sw * 0.07, background: "#fff", display: "flex", alignItems: "center", padding: `0 ${sw * 0.04}px`, overflow: "hidden", boxShadow: "0 2px 6px rgba(0,0,0,0.1)" }}>
              {curType >= 0 ? (
                <Typewriter text={msgs[curType].text.slice(0, 22) + (msgs[curType].text.length > 22 ? "…" : "")} start={at[curType] - 22} cps={Math.max(30, msgs[curType].text.length / 0.7)} color="#111" size={32} />
              ) : <span style={{ fontFamily: FONT_STACK, fontSize: 32, color: "#999" }}>{tx("Message", "Ketik pesan")}</span>}
            </div>
            <div style={{ width: sw * 0.13, height: sw * 0.13, borderRadius: "50%", background: dm ? palette.accent : "#128c7e", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${msgs.some((m, i) => m.from === "customer" && frame >= at[i] - 3 && frame < at[i] + 4) ? 0.85 : 1})` }}>
              <Icon name="send" size={sw * 0.06} color="#fff" />
            </div>
          </div>
        </PhoneFrame>
      </div>
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------- BEFORE/AFTER */
function BAList({ data, palette, good, width, color, start, size = 50, family = FONT, times, gap = 18 }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pts = items(data && data.points, 3);
  const T = pts.map((_, i) => (times && times[i] != null ? times[i] : start + i * 5));
  const active = times ? T.filter((t) => frame >= t).length - 1 : -1;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap }}>
      {pts.map((t, i) => {
        const s = spring({ frame: frame - T[i], fps, config: SNAP });
        const on = i === active;
        const shake = !good && frame > start + 12 + i * 5 && frame < start + 22 + i * 5 ? Math.sin(frame * 2.6) * 6 : 0;
        return (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, opacity: interpolate(s, [0, 0.3], [0, 1], clamp) * (active >= 0 && !on ? 0.72 : 1), transform: `translateX(${(1 - s) * (good ? 80 : -80) + shake + (on ? 14 : 0)}px) scale(${on ? 1.05 : 1})`, transformOrigin: "left center" }}>
            <div style={{ width: size * 1.2, height: size * 1.2, borderRadius: size, background: good ? palette.success : palette.danger, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, transform: `scale(${s})` }}>
              <Icon name={good ? "check" : "x"} size={size * 0.68} color="#fff" stroke={3.4} draw={ease(frame, T[i] + 4, T[i] + 14)} />
            </div>
            <FitLine text={t} maxWidth={width - 90} maxSize={size} minSize={26} weight={family === FONT ? 800 : 400} family={family} color={color} />
          </div>
        );
      })}
    </div>
  );
}
function BALegacy({ beat, palette, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const before = beat.before || {};
  const after = beat.after || {};
  const flip = hlAt(beat, (after.title || tx("now", "sekarang")), Math.round(frames * 0.45));
  const fam2 = look === "editorial" ? SERIF : look === "bold" ? ANTON : FONT;
  if (beat.variant === "swipe" || look === "bold") {
    const wp = ease(frame, flip - 6, flip + 14);
    const cw = W - 120;
    const top = 500;
    const hgt = 820;
    const nA = items(after.points, 3).length;
    const aT = voMoments({ ...beat, lead: flip, words: (beat.words || []).filter((w) => w[1] >= flip) }, nA, frames).map((t, i) => Math.max(flip + 6 + i * 8, t));
    const stamp = spring({ frame: frame - flip - 16, fps, config: { damping: 9, stiffness: 220, mass: 0.5 } });
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={look === "bold" ? 96 : 78} index={index} />
        <div style={{ position: "absolute", left: 60, top, width: cw, height: hgt, borderRadius: look === "bold" ? 0 : 48, overflow: "hidden", transform: `rotate(${look === "bold" ? -1.5 : 0}deg) scale(${0.96 + 0.04 * ease(frame, 0, 14)})`, boxShadow: "0 40px 90px rgba(0,0,0,0.35)" }}>
          <div style={{ position: "absolute", inset: 0, background: look === "bold" ? "#1a1a1f" : palette.surface, padding: 64, display: "flex", flexDirection: "column", justifyContent: "center", gap: 40, filter: `grayscale(${wp})` }}>
            <FitLine text={before.title || "Sebelum"} maxWidth={cw - 120} maxSize={look === "bold" ? 110 : 74} weight={look === "bold" ? 400 : 800} family={fam2} color={look === "bold" ? "#fff" : palette.surfaceMuted} upper={look === "bold"} />
            <BAList data={before} palette={palette} width={cw - 120} color={look === "bold" ? "#fff" : palette.surfaceText} start={6} family={fam2} size={look === "bold" ? 72 : 64} gap={48} />
          </div>
          <div style={{ position: "absolute", inset: 0, background: palette.accent, padding: 64, display: "flex", flexDirection: "column", justifyContent: "center", gap: 40, clipPath: `inset(0 ${(1 - wp) * 100}% 0 0)` }}>
            <FitLine text={after.title || "Sesudah"} maxWidth={cw - 120} maxSize={look === "bold" ? 110 : 74} weight={look === "bold" ? 400 : 800} family={fam2} color={palette.onAccent} upper={look === "bold"} />
            <BAList data={after} palette={{ ...palette, success: palette.onAccent === "#ffffff" ? "#15151c" : palette.success }} good width={cw - 120} color={palette.onAccent} start={flip + 4} times={aT} family={fam2} size={look === "bold" ? 72 : 64} gap={48} />
            <Shine every={70} offset={-flip} />
          </div>
          {wp > 0 && wp < 1 ? (
            <div style={{ position: "absolute", top: 0, bottom: 0, left: `${wp * 100}%`, width: 12, marginLeft: -6, background: "#fff", boxShadow: "0 0 30px rgba(0,0,0,0.4)" }}>
              <div style={{ position: "absolute", top: "50%", left: -44, width: 100, height: 100, marginTop: -50, borderRadius: 50, background: "#fff", display: "flex", alignItems: "center", justifyContent: "center", boxShadow: "0 10px 30px rgba(0,0,0,0.3)" }}>
                <Icon name="arrow" size={50} color="#111" stroke={3} />
              </div>
            </div>
          ) : null}
        </div>
        {stamp > 0.01 ? (
          <div style={{ position: "absolute", right: 70, top: top - 70, width: 190, height: 190, borderRadius: 95, background: look === "bold" ? "#111" : palette.surface, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${interpolate(stamp, [0, 1], [2.4, 1])}) rotate(${-12 + Math.sin(frame / 12) * 6}deg)`, opacity: interpolate(stamp, [0, 0.2], [0, 1], clamp), boxShadow: "0 20px 50px rgba(0,0,0,0.35)" }}>
            <Icon name="check" size={110} color={look === "bold" ? palette.accent2 || "#fff" : palette.success} stroke={3.4} draw={ease(frame, flip + 18, flip + 30)} />
          </div>
        ) : null}
      </AbsoluteFill>
    );
  }
  // split: before card, then after card slides over with an arrow; editorial uses two serif columns
  const s1 = spring({ frame: frame - 2, fps, config: { damping: 16 } });
  const s2 = spring({ frame: frame - flip, fps, config: { damping: 14, stiffness: 150 } });
  const cw = SAFE.width;
  if (look === "editorial") {
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={260} maxLines={3} maxSize={88} index={index} />
        {[before, after].map((d, i) => {
          const s = i ? s2 : s1;
          return (
            <div key={i} style={{ position: "absolute", left: SAFE.x, width: cw, top: 680 + i * 360, opacity: i ? s2 : 0.4 + 0.6 * s1 - 0.4 * (i ? 0 : ease(frame, flip, flip + 12)) }}>
              <div style={{ display: "flex", alignItems: "center", gap: 20, marginBottom: 20 }}>
                <div style={{ fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 64, color: i ? palette.accent : palette.muted, transform: `translateY(${(1 - s) * 40}px)` }}>{d.title || (i ? "Sesudah" : "Sebelum")}</div>
                <div style={{ flex: 1, height: 2, background: i ? palette.accent : palette.muted, transformOrigin: "left", transform: `scaleX(${s})` }} />
              </div>
              <BAList data={d} palette={palette} good={!!i} width={cw} color={palette.text} start={i ? flip + 4 : 6} family={SERIF} size={54} />
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill>
      <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={78} index={index} />
      <div style={{ position: "absolute", left: SAFE.x, top: 480, width: cw, padding: 50, boxSizing: "border-box", borderRadius: 44, background: palette.surface, transform: `translateY(${(1 - s1) * 200}px) scale(${1 - 0.06 * s2}) rotate(${-2 * s2}deg)`, filter: `grayscale(${s2})`, opacity: 1 - 0.3 * s2 }}>
        <FitLine text={before.title || "Sebelum"} maxWidth={cw - 100} maxSize={60} weight={800} color={palette.surfaceMuted} />
        <div style={{ height: 20 }} />
        <BAList data={before} palette={palette} width={cw - 100} color={palette.surfaceText} start={6} />
      </div>
      <div style={{ position: "absolute", left: SAFE.x, top: 900, width: cw, padding: 50, boxSizing: "border-box", borderRadius: 44, background: palette.accent, transform: `translateY(${(1 - s2) * 900}px) rotate(${(1 - s2) * 8 + 1}deg)`, boxShadow: "0 40px 90px rgba(0,0,0,0.35)" }}>
        <FitLine text={after.title || "Sesudah"} maxWidth={cw - 100} maxSize={60} weight={800} color={palette.onAccent} />
        <div style={{ height: 20 }} />
        <BAList data={after} palette={{ ...palette, success: palette.onAccent === "#ffffff" ? "#15151c" : palette.success }} good width={cw - 100} color={palette.onAccent} start={flip + 6} />
        <Shine every={60} offset={-flip} />
      </div>
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------ BENEFITS */
const BENEFIT_ICONS = ["bolt", "check", "star", "heart"];
function BenefitsLegacy({ beat, palette, frames, look, index, assets }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const list = items(beat.items, 4);
  const icons = items(beat.icons, 4);
  const at = voMoments(beat, list.length, frames).map((t, i) => Math.max(8 + i * 6, t - 2));
  const cur = Math.max(0, at.filter((t) => frame >= t).length - 1);
  const v = beat.variant;
  if (look === "bold") {
    // aligned slabs: number tile + text slab share one height and one type size; active slab lights up on the VO
    const rowH = list.length > 3 ? 175 : 205;
    const tw = W - 120 - 150 - 24;
    const common = Math.min(...list.map((t) => fitText(String(t).toUpperCase(), { maxWidth: tw - 64, maxLines: 1, maxSize: 86, minSize: 44, weight: 400, family: ANTON }).size));
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={230} maxLines={2} maxSize={90} index={index} />
        {list.map((t, i) => {
          if (frame < at[i] - 2) return null;
          const s = spring({ frame: frame - at[i], fps, config: SNAP });
          const active = i === cur;
          const y2 = palette.accent2 || "#ffd84d";
          return (
            <div key={i} style={{ position: "absolute", left: 60, width: W - 120, top: 560 + i * rowH, height: 150, display: "flex", alignItems: "stretch", gap: 24, transform: `translateX(${(1 - s) * (i % 2 ? 1 : -1) * 1100}px) scale(${active ? 1.03 : 0.97}) ${idle(frame, i, 5)}`, transformOrigin: "left center", opacity: active ? 1 : 0.82 }}>
              <div style={{ width: 150, flexShrink: 0, background: active ? y2 : "#111", display: "flex", alignItems: "center", justifyContent: "center", fontFamily: fam(ANTON), fontSize: 104, lineHeight: 1, color: active ? palette.onAccent2 || "#111" : y2, transform: `rotate(${active ? -3 + Math.sin(frame / 9) * 2 : 0}deg)` }}>{i + 1}</div>
              <div style={{ flex: 1, background: active ? "#111" : "rgba(0,0,0,0.28)", display: "flex", alignItems: "center", padding: "0 32px", overflow: "hidden", position: "relative" }}>
                <div style={{ fontFamily: fam(ANTON), fontSize: common, lineHeight: 1, color: active ? y2 : "#fff", whiteSpace: "nowrap" }}>{String(t).toUpperCase()}</div>
                {active ? <Shine every={36} offset={-at[i]} /> : null}
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  if (look === "editorial" || v === "list") {
    const ed = look === "editorial";
    const arch = ed ? firstPhoto(assets, 1) : null;
    const rw = arch ? 560 : SAFE.width;
    const am = ease(frame, 4, 26);
    return (
      <AbsoluteFill>
        {arch ? (
          <div style={{ position: "absolute", left: 640, top: 600, width: 380, height: 720, borderRadius: "190px 190px 0 0", overflow: "hidden", clipPath: `inset(${(1 - am) * 100}% 0 0 0 round 190px 190px 0 0)`, border: `4px solid ${palette.accent}`, transform: `translateY(${floatY(frame, 3, 8)}px)` }}>
            <Photo src={arch} frame={frame} dur={frames} kb="up" style={{ width: "100%", height: "100%" }} position="center 25%" />
          </div>
        ) : null}
        <Head beat={beat} palette={palette} look={look} top={250} maxLines={2} maxSize={ed ? 104 : 80} index={index} />
        {list.map((t, i) => {
          const s = spring({ frame: frame - at[i], fps, config: { damping: 15, stiffness: 160 } });
          const active = i === cur;
          return (
            <div key={i} style={{ position: "absolute", left: SAFE.x, width: rw, top: 620 + i * (arch ? 200 : 175), height: 150, display: "flex", alignItems: "center", gap: 30, opacity: interpolate(s, [0, 0.3], [0, 1], clamp), transform: `translateY(${(1 - s) * 80}px)` }}>
              {!ed ? <div style={{ position: "absolute", inset: 0, borderRadius: 34, background: palette.surface, opacity: active ? 1 : 0.14, transform: `scaleX(${active ? 1 : 0.98})` }} /> : <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 2, background: palette.text, opacity: 0.25 }} />}
              <div style={{ position: "relative", marginLeft: ed ? 0 : 28, width: 96, height: 96, borderRadius: ed ? 0 : 28, background: ed ? "transparent" : palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${pop(frame, fps, at[i] + 3)}) rotate(${(1 - pop(frame, fps, at[i] + 3)) * -40}deg)` }}>
                {ed ? <div style={{ fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 64, color: palette.accent }}>{String(i + 1).padStart(2, "0")}</div> : <Icon name={icons[i] || BENEFIT_ICONS[i % 4]} size={56} color={palette.onAccent} />}
              </div>
              <div style={{ position: "relative" }}>
                <FitLine text={t} maxWidth={rw - 140} maxSize={ed ? 72 : 56} minSize={28} weight={ed ? 400 : 800} family={ed ? SERIF : FONT} italic={ed && active} color={!ed && active ? palette.surfaceText : ed && active ? palette.accent : palette.text} />
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  if (v === "cards") {
    return (
      <AbsoluteFill>
        <Head beat={beat} palette={palette} look={look} top={240} maxLines={2} maxSize={80} index={index} />
        {list.map((t, i) => {
          const s = spring({ frame: frame - at[i], fps, config: { damping: 13, stiffness: 140 } });
          const rot = [-5, 4, -2, 5][i % 4];
          const active = i === cur;
          return (
            <div key={i} style={{ position: "absolute", left: SAFE.x + (i % 2) * 40, top: 560 + i * 190, width: SAFE.width - 40, height: 170, padding: "0 40px", boxSizing: "border-box", borderRadius: 40, background: i % 2 ? palette.surface : palette.accent, display: "flex", alignItems: "center", gap: 28, boxShadow: "0 30px 60px rgba(0,0,0,0.3)", transform: `perspective(1400px) translateY(${(1 - s) * 900}px) rotateX(${(1 - s) * 50}deg) rotate(${rot * s}deg) scale(${active ? 1.03 : 1})` }}>
              <Icon name={icons[i] || BENEFIT_ICONS[i % 4]} size={64} color={i % 2 ? palette.accent : palette.onAccent} />
              <FitLine text={t} maxWidth={SAFE.width - 220} maxSize={58} minSize={28} weight={800} color={i % 2 ? palette.surfaceText : palette.onAccent} />
              {active ? <Shine every={50} offset={-at[i]} /> : null}
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  // chips: burst from center, then float
  const POS = [[110, 640, -5], [360, 840, 4], [140, 1040, 2], [400, 1220, -4]];
  return (
    <AbsoluteFill>
      <div style={col({ top: 260 })}>
        <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look={look} maxLines={3} maxSize={108} align="center" delay={2} emphasisAt={hlAt(beat, beat.highlight, null)} />
      </div>
      {list.map((t, i) => {
        const s = spring({ frame: frame - at[i], fps, config: SNAP });
        const [x, y, r] = POS[i % 4];
        const { size, lines } = fitText(t, { maxWidth: 560, maxLines: 2, maxSize: 60, minSize: 32, weight: 800 });
        return (
          <div key={i} style={{ position: "absolute", left: interpolate(s, [0, 1], [W / 2 - 200, x]), top: interpolate(s, [0, 1], [1000, y]) + floatY(frame, i, 12), padding: "26px 40px", borderRadius: 999, background: i % 2 ? palette.surface : palette.accent, color: i % 2 ? palette.surfaceText : palette.onAccent, display: "flex", alignItems: "center", gap: 18, transform: `scale(${s}) rotate(${r}deg)`, boxShadow: "0 20px 44px rgba(0,0,0,0.28)", fontFamily: FONT_STACK, fontWeight: 800, fontSize: size, lineHeight: 1.1 }}>
            <Icon name={icons[i] || BENEFIT_ICONS[i % 4]} size={size} color={i % 2 ? palette.accent : palette.onAccent} />
            <div>{lines.map((l, k) => <div key={k} style={{ whiteSpace: "nowrap" }}>{l}</div>)}</div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------ SHOWCASE */
function photoUrls(beat, assets) {
  const ph = (assets && assets.photos) || {};
  return (beat.photos || []).map((id) => ph[id]).filter(Boolean);
}
function Caption({ text, palette, look, top = 1180, delay = 6, highlight }) {
  if (!text) return null;
  return (
    <div style={{ position: "absolute", left: SAFE.x, top, width: SAFE.width }}>
      <Kinetic text={text} highlight={highlight} palette={{ ...palette, text: "#fff" }} look={look} maxLines={2} maxSize={look === "bold" ? 110 : 84} minSize={40} delay={delay} mode={look === "bold" ? "slam" : "mask"} />
    </div>
  );
}
export function ShowcaseScene({ beat, palette, assets, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const urls = photoUrls(beat, assets);
  if (!urls.length) return <StatementScene beat={{ ...beat, variant: "center" }} palette={palette} frames={frames} look={look} index={index} />;
  const v = beat.variant === "grid" && urls.length < 2 ? "full" : beat.variant;
  const scrim = <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0.45) 0%, rgba(0,0,0,0) 22%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.78) 100%)" }} />;
  if (v === "grid") {
    // sub-shots on the VO phrases: staggered parallax strips -> full-bleed hero -> diagonal split; every photo keeps moving
    const sh = shotAt(beat, frame);
    const n = Math.min(3, urls.length);
    const order = ["strips", "hero", "split", "hero"];
    const layout = (name, k, f0) => {
      const f = frame - f0;
      if (name === "strips") {
        const cols = n;
        const cw = W / cols;
        return (
          <AbsoluteFill>
            {urls.slice(0, n).map((u, i) => {
              const s1 = spring({ frame: f + 8 - i * 4, fps, config: { damping: 16, stiffness: 120 } });
              const dir = i % 2 ? 1 : -1;
              return (
                <div key={i} style={{ position: "absolute", left: i * cw, top: 0, width: cw + 2, height: H, overflow: "hidden", transform: `translateY(${(1 - s1) * dir * H}px)` }}>
                  <div style={{ position: "absolute", left: -cw * 0.5, top: -160 + dir * ((frame * 1.6) % 160), width: cw * 2, height: H + 320 }}>
                    <Photo src={u} frame={frame + i * 25} dur={frames} kb={["in", "out", "in"][i]} style={{ width: "100%", height: "100%" }} position="center 30%" />
                  </div>
                  {i > 0 ? <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 8, background: palette.accent }} /> : null}
                </div>
              );
            })}
          </AbsoluteFill>
        );
      }
      if (name === "split") {
        const a1 = urls[(k + 1) % n];
        const a2 = urls[(k + 2) % n] || urls[0];
        const p = ease(f, 0, 12);
        return (
          <AbsoluteFill>
            <AbsoluteFill style={{ clipPath: "polygon(0 0, 100% 0, 100% 38%, 0 62%)", transform: `translateX(${(1 - p) * -W}px)` }}>
              <Photo src={a1} frame={frame} dur={frames} kb="pan" style={{ width: "100%", height: "100%" }} position="center 25%" />
            </AbsoluteFill>
            <AbsoluteFill style={{ clipPath: "polygon(0 63%, 100% 39%, 100% 100%, 0 100%)", transform: `translateX(${(1 - p) * W}px)` }}>
              <Photo src={a2} frame={frame} dur={frames} kb="panr" style={{ width: "100%", height: "100%" }} position="center 35%" />
            </AbsoluteFill>
            <div style={{ position: "absolute", left: -100, width: W + 200, top: 950 - 6, height: 12, background: palette.accent, transform: `rotate(-12.5deg) scaleX(${p})` }} />
          </AbsoluteFill>
        );
      }
      // hero
      return (
        <AbsoluteFill>
          <Photo src={urls[k % n]} frame={frame + 40} dur={Math.max(60, frames * 0.6)} kb={k % 2 ? "out" : "in"} style={{ width: "100%", height: "100%" }} position="center 25%" />
        </AbsoluteFill>
      );
    };
    const cur = order[sh.k % order.length];
    const prev = sh.k > 0 ? order[(sh.k - 1) % order.length] : null;
    const wipe = sh.k > 0 ? ease(sh.since, 0, 9) : 1;
    return (
      <AbsoluteFill style={{ background: "#0d0d10" }}>
        <AbsoluteFill style={{ filter: "blur(40px) brightness(0.5) saturate(1.2)", transform: "scale(1.25)" }}>
          <Photo src={urls[0]} frame={frame} dur={frames} kb="pan" style={{ width: "100%", height: "100%" }} />
        </AbsoluteFill>
        {prev && wipe < 1 ? layout(prev, sh.k - 1, beat.shots[sh.k - 1]) : null}
        <AbsoluteFill style={{ clipPath: wipe < 1 ? `circle(${wipe * 120}% at ${sh.k % 2 ? 80 : 20}% 40%)` : undefined }}>{layout(cur, sh.k, sh.start)}</AbsoluteFill>
        {scrim}
        <Caption text={beat.text} palette={palette} look={look} top={1160} delay={(beat.lead || 0) + 8} />
      </AbsoluteFill>
    );
  }
  if (v === "frame") {
    const s = spring({ frame: frame - 2, fps, config: { damping: 14, stiffness: 110 } });
    return (
      <AbsoluteFill>
        <AbsoluteFill style={{ filter: "blur(30px) brightness(0.55)", transform: "scale(1.2)" }}>
          <Photo src={urls[0]} frame={frame} dur={frames} kb="pan" style={{ width: "100%", height: "100%" }} />
        </AbsoluteFill>
        <div style={{ position: "absolute", left: 130, top: 300, width: 820, height: 1020, background: "#fff", padding: 26, paddingBottom: 110, boxSizing: "border-box", transform: `translateY(${(1 - s) * 900}px) rotate(${(1 - s) * 14 - 3 + Math.sin(frame / 40) * 1.5}deg)`, boxShadow: "0 40px 100px rgba(0,0,0,0.55)" }}>
          <Photo src={urls[0]} frame={frame} dur={frames} kb="in" style={{ width: "100%", height: "100%" }} position="center 30%" />
          <div style={{ position: "absolute", left: 30, right: 30, bottom: 26 }}>
            <FitLine text={beat.text} maxWidth={760} maxSize={52} weight={look === "editorial" ? 400 : 800} family={look === "editorial" ? SERIF : look === "bold" ? ANTON : FONT} color="#15151c" upper={look === "bold"} />
          </div>
        </div>
      </AbsoluteFill>
    );
  }
  // full: circular/rect mask reveal + Ken Burns; v8: a new shot every beat.shots entry (<= 2.8s, shotPlan) - the next
  // photo, or the same photo re-framed (punch-in on another area) when there are fewer photos than shots, so a long
  // showcase beat never reads as one frozen layout
  if (beat.fit === "contain") {
    // v9 (Nov 10 2026): photo with burned-in text (e.g. a frame of a sample promo): show the WHOLE frame as a floating 9:16
    // card. Each shot moves/tilts the card instead of cropping or punching into the photo, so its headline stays readable.
    const sh = shotAt(beat, frame);
    const s = spring({ frame: frame - 2, fps, config: { damping: 15, stiffness: 110 } });
    const u = urls[sh.k % urls.length];
    const POS = [[0, 0, -2, 1], [-34, 14, 3, 0.94], [34, -6, -3.5, 0.97], [0, 22, 2, 0.92]];
    const cur = POS[sh.k % POS.length];
    const prv = sh.k > 0 ? POS[(sh.k - 1) % POS.length] : cur;
    const m = sh.k > 0 ? ease(sh.since, 0, 12) : 1;
    const lp = (i) => prv[i] + (cur[i] - prv[i]) * m;
    const cw = 600, chh = Math.round((cw * 16) / 9);
    const flash = sh.k > 0 ? Math.max(0, 1 - sh.since / 5) * 0.3 : 0;
    return (
      <AbsoluteFill style={{ background: "#0d0d10" }}>
        <AbsoluteFill style={{ filter: "blur(40px) brightness(0.5) saturate(1.2)", transform: "scale(1.25)" }}>
          <Photo src={u} frame={frame} dur={frames} kb={sh.k % 2 ? "panr" : "pan"} style={{ width: "100%", height: "100%" }} />
        </AbsoluteFill>
        <div style={{ position: "absolute", left: (W - cw) / 2, top: 100, width: cw, height: chh, borderRadius: 34, overflow: "hidden", background: "#000", border: "6px solid rgba(255,255,255,0.92)", boxSizing: "border-box", boxShadow: "0 40px 100px rgba(0,0,0,0.55)", transform: `translate(${lp(0) + Math.sin(frame / 30) * 8}px, ${(1 - s) * 900 + lp(1) + Math.cos(frame / 37) * 8}px) rotate(${lp(2) + (1 - s) * 10}deg) scale(${lp(3) * (1 + 0.03 * ease(frame, 0, frames))})` }}>
          <Img src={u} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
        </div>
        {flash ? <AbsoluteFill style={{ background: "#fff", opacity: flash }} /> : null}
        <Caption text={beat.text} palette={palette} look={look} top={1250} delay={8} />
      </AbsoluteFill>
    );
  }
  const rev = ease(frame, 0, 18);
  const sh = shotAt(beat, frame);
  const reuse = sh.k >= urls.length;
  const FR = [["center 30%", 1], ["center 72%", 1.38], ["28% 40%", 1.3], ["72% 25%", 1.32]];
  const fr = reuse ? FR[1 + (sh.k % 3)] : FR[0];
  const flash = sh.k > 0 ? Math.max(0, 1 - sh.since / 5) * 0.35 : 0;
  return (
    <AbsoluteFill style={{ background: "#0d0d10" }}>
      <AbsoluteFill style={{ clipPath: look === "editorial" ? `inset(${(1 - rev) * 50}% 0 ${(1 - rev) * 50}% 0)` : `circle(${rev * 120}% at 50% 45%)` }}>
        <AbsoluteFill style={{ transform: `scale(${fr[1]})`, transformOrigin: fr[0] }}>
          <Photo src={urls[sh.k % urls.length]} frame={sh.k ? sh.since : frame} dur={Math.max(60, (sh.end == null ? frames : sh.end) - sh.start)} kb={sh.k % 2 ? "pan" : "in"} style={{ width: "100%", height: "100%" }} position={fr[0]} />
        </AbsoluteFill>
        {flash ? <AbsoluteFill style={{ background: "#fff", opacity: flash }} /> : null}
        {scrim}
      </AbsoluteFill>
      {look === "editorial" ? <div style={{ position: "absolute", inset: 40, border: "3px solid rgba(255,255,255,0.7)", clipPath: `inset(0 ${(1 - ease(frame, 10, 34)) * 100}% 0 0)` }} /> : null}
      <Caption text={beat.text} palette={palette} look={look} top={1170} delay={8} />
    </AbsoluteFill>
  );
}

/* ------------------------------------------------------------- FOOTAGE */
export function FootageScene({ beat, palette, assets, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const clip = assets && assets.clip;
  if (!clip) return <StatementScene beat={{ ...beat, variant: "center" }} palette={palette} frames={frames} look={look} index={index} />;
  const cf = Math.max(30, Number(assets.clipFrames) || 180);
  const vid = (
    <Loop durationInFrames={cf}>
      <OffthreadVideo src={clip} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
    </Loop>
  );
  const grade = (
    <>
      <AbsoluteFill style={{ background: `linear-gradient(160deg, ${palette.accent}55, transparent 55%, ${palette.accent2 || palette.accent}44)`, mixBlendMode: "soft-light" }} />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 45%, transparent 45%, rgba(0,0,0,0.55) 100%)" }} />
    </>
  );
  const s = spring({ frame: frame - 2, fps, config: { damping: 15, stiffness: 110 } });
  const sh = shotAt(beat, frame);
  const label = (
    look === "bold" ? (
      <div style={{ position: "absolute", left: 60, top: 1170, transform: `translateX(${(1 - ease(frame, 6, 18)) * -900}px) rotate(${-2 + Math.sin(frame / 20)}deg)`, background: palette.accent2 || palette.accent, padding: "16px 34px" }}>
        <FitLine text={beat.text} maxWidth={860} maxSize={96} minSize={44} family={ANTON} weight={400} color={palette.onAccent2 || "#111"} upper />
      </div>
    ) : <Caption text={beat.text} palette={palette} look={look} top={1150} delay={8} />
  );
  const order = look === "bold" ? ["full", "skew", "duo"] : look === "editorial" || beat.variant === "framed" ? ["framed", "full", "framed"] : ["full", "framed", "full"];
  const shotLayout = (name, f) => {
    const zoom = 1.06 + 0.1 * ease(f, 0, 84);
    if (name === "skew") {
      return (
        <div style={{ position: "absolute", left: -40, top: 230, width: W + 80, height: 1110, overflow: "hidden", clipPath: "polygon(0 8%, 100% 0, 100% 92%, 0 100%)" }}>
          <AbsoluteFill style={{ transform: `scale(${zoom}) translateX(${Math.sin(frame / 30) * 20}px)` }}>{vid}</AbsoluteFill>
          {grade}
        </div>
      );
    }
    if (name === "duo") {
      return (
        <>
          {[0, 1].map((i) => (
            <div key={i} style={{ position: "absolute", left: 50, width: W - 100, top: i ? 790 : 230, height: 520, overflow: "hidden", borderRadius: 0, transform: `translateX(${(1 - ease(f, i * 4, 12 + i * 4)) * (i ? 1 : -1) * W}px) rotate(${i ? 1.5 : -1.5}deg)`, boxShadow: "0 30px 60px rgba(0,0,0,0.4)" }}>
              <AbsoluteFill style={{ transform: `scale(${(i ? 1.5 : 1.15) + 0.08 * ease(f, 0, 84)}) translate(${i ? 8 : -4}%, ${i ? -10 : 6}%)` }}>{vid}</AbsoluteFill>
              {grade}
            </div>
          ))}
        </>
      );
    }
    if (name === "framed") {
      return (
        <div style={{ position: "absolute", left: 90, top: 280, width: W - 180, height: 1000, borderRadius: look === "editorial" ? 0 : 50, overflow: "hidden", border: `10px solid ${palette.surface}`, boxShadow: "0 40px 100px rgba(0,0,0,0.5)", transform: idle(frame, 1, 6) }}>
          <AbsoluteFill style={{ transform: `scale(${zoom})` }}>{vid}</AbsoluteFill>
          {grade}
        </div>
      );
    }
    return (
      <AbsoluteFill style={{ background: "#000" }}>
        <AbsoluteFill style={{ transform: `scale(${zoom + 0.06}) translate(${Math.sin(frame / 35) * 1.5}%, ${Math.cos(frame / 40) * 1.5}%)` }}>{vid}</AbsoluteFill>
        {grade}
        <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(0,0,0,0.35), transparent 25%, transparent 55%, rgba(0,0,0,0.7))" }} />
      </AbsoluteFill>
    );
  };
  const cur = order[sh.k % order.length];
  const wipe = sh.k > 0 ? ease(sh.since, 0, 8) : s;
  return (
    <AbsoluteFill>
      {sh.k > 0 && wipe < 1 ? shotLayout(order[(sh.k - 1) % order.length], frame - beat.shots[sh.k - 1]) : null}
      <AbsoluteFill style={{ clipPath: wipe < 1 ? `inset(0 0 0 ${(1 - wipe) * 100}%)` : undefined }}>{shotLayout(cur, sh.since)}</AbsoluteFill>
      {label}
    </AbsoluteFill>
  );
}
/* ---------------------------------------------------------------- STAT */
export function StatScene({ beat, palette, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const val = Number(beat.value) || 0;
  const start = hlAt(beat, String(val), (beat.lead || 0) + 6);
  const p = ease(frame, start, start + 30);
  const num = `${beat.prefix || ""}${Math.round(val * (1 - Math.pow(1 - p, 3))).toLocaleString(numLocale())}${beat.suffix || ""}`;
  const fm = look === "bold" ? ANTON : look === "editorial" ? SERIF : FONT;
  const { size } = fitText(`${beat.prefix || ""}${val.toLocaleString(numLocale())}${beat.suffix || ""}`, { maxWidth: beat.variant === "ring" ? 540 : W - 160, maxLines: 1, maxSize: look === "bold" ? 400 : 300, minSize: 120, weight: look === "device" ? 800 : 400, family: fm });
  const punch = spring({ frame: frame - start - 30, fps, config: { damping: 8, stiffness: 200 } });
  const ring = beat.variant === "ring";
  return (
    <AbsoluteFill>
      {beat.text ? <Head beat={beat} palette={palette} look={look} top={240} maxLines={2} maxSize={76} index={index} /> : null}
      {ring ? (
        <svg width={760} height={760} style={{ position: "absolute", left: 160, top: 470, transform: "rotate(-90deg)" }}>
          <circle cx={380} cy={380} r={330} stroke={palette.isDark ? "rgba(255,255,255,0.12)" : "rgba(0,0,0,0.08)"} strokeWidth={44} fill="none" />
          <circle cx={380} cy={380} r={330} stroke={palette.accent} strokeWidth={44} fill="none" strokeLinecap="round" strokeDasharray={2 * Math.PI * 330} strokeDashoffset={2 * Math.PI * 330 * (1 - p)} />
        </svg>
      ) : null}
      {Array.from({ length: 10 }).map((_, i) => {
        const d = frame - start - 30;
        if (d < 0 || d > 26) return null;
        const ang = (i / 10) * Math.PI * 2;
        const r = d * 22;
        return <div key={i} style={{ position: "absolute", left: W / 2 + Math.cos(ang) * r - 10, top: 850 + Math.sin(ang) * r - 10, width: 20, height: 20, borderRadius: 10, background: i % 2 ? palette.accent : palette.accent2, opacity: 1 - d / 26 }} />;
      })}
      <div style={{ position: "absolute", left: 0, width: W, top: 850 - size * 0.6, textAlign: "center", fontFamily: fam(fm), fontWeight: look === "device" ? 800 : 400, fontSize: size, lineHeight: 1.1, color: look === "bold" ? palette.accent2 || palette.text : palette.accent, transform: `scale(${1 + 0.1 * Math.sin(Math.min(1, punch) * Math.PI)})` }}>{num}</div>
      {beat.label ? (
        <div style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top: ring ? 1270 : 1060 }}>
          <Kinetic text={beat.label} palette={palette} look={look} maxLines={2} maxSize={60} minSize={34} align="center" delay={start + 12} />
        </div>
      ) : null}
    </AbsoluteFill>
  );
}

/* --------------------------------------------------------------- QUOTE */
export function QuoteScene({ beat, palette, frames, look, index }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - 2, fps, config: { damping: 15 } });
  const q = String(beat.quote || beat.text || "");
  const fm = look === "editorial" ? SERIF : FONT;
  const { size, lines } = fitText(`“${q}”`, { maxWidth: SAFE.width - 120, maxLines: 7, maxSize: 64, minSize: 32, weight: look === "editorial" ? 400 : 700, family: fm });
  const words = lines.join(" ").split(" ");
  const shown = Math.floor(interpolate(frame, [8, frames * 0.7], [0, words.length], clamp));
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: SAFE.x, top: 400, width: SAFE.width, padding: 60, boxSizing: "border-box", borderRadius: look === "bold" ? 0 : 44, background: palette.surface, transform: `translateY(${(1 - s) * 500}px) rotate(${(1 - s) * -6}deg)`, boxShadow: "0 40px 90px rgba(0,0,0,0.35)" }}>
        <div style={{ display: "flex", gap: 10, marginBottom: 28 }}>
          {[0, 1, 2, 3, 4].map((i) => <div key={i} style={{ transform: `scale(${pop(frame, fps, 10 + i * 3)})` }}><Icon name="star" size={50} color="#ffb400" /></div>)}
        </div>
        <div style={{ fontFamily: fam(fm), fontWeight: look === "editorial" ? 400 : 700, fontStyle: look === "editorial" ? "italic" : undefined, fontSize: size, lineHeight: 1.3, color: palette.surfaceText }}>
          {lines.map((l, i) => {
            const before = lines.slice(0, i).join(" ").split(" ").filter(Boolean).length;
            return <div key={i} style={{ whiteSpace: "nowrap" }}>{l.split(" ").map((w, k) => <span key={k} style={{ opacity: before + k < shown ? 1 : 0.15 }}>{w}{" "}</span>)}</div>;
          })}
        </div>
        {beat.author ? <div style={{ marginTop: 30, opacity: ease(frame, frames * 0.5, frames * 0.6) }}><FitLine text={`— ${beat.author}`} maxWidth={SAFE.width - 120} maxSize={40} weight={700} color={palette.surfaceMuted} /></div> : null}
      </div>
    </AbsoluteFill>
  );
}

/* ----------------------------------------------------------- STATEMENT */
/* v7 renderer rule: a statement never holds one composition > 2.5s. Shot 0 = kinetic text; later shots alternate
 * a full-field word hero (key word huge) and the alternate layout (marquee <-> center). Captions/VO unchanged. */
export function StatementScene(props) {
  const { beat, frames, look } = props;
  const frame = useCurrentFrame();
  const shots = ruleShotPlan(beat.cuts || [], frames, 36, UI_SHOT);
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  if (k === 0) return <StatementBase {...props} />;
  const wipe = ease(frame - shots[k], 0, 7);
  const body = k % 2
    ? <WordHero beat={beat} palette={props.palette} look={look} f0={shots[k]} assets={props.assets || {}} />
    : <StatementBase {...props} beat={{ ...beat, variant: beat.variant === "marquee" ? "center" : "marquee" }} />;
  return <AbsoluteFill style={shotTransition(look, wipe, k)}>{body}</AbsoluteFill>;
}
function StatementBase({ beat, palette, frames, look, index }) {
  const frame = useCurrentFrame();
  const emph = hlAt(beat, beat.highlight, (beat.lead || 0) + 14);
  const marquee = beat.variant === "marquee";
  return (
    <AbsoluteFill>
      {marquee ? (
        [0, 1].map((r) => (
          <div key={r} style={{ position: "absolute", left: -200, top: 1080 + r * 150, width: W + 400, height: 130, background: r ? palette.accent2 || palette.text : palette.accent, transform: `rotate(${r ? 4 : -4}deg)`, display: "flex", alignItems: "center", overflow: "hidden" }}>
            <div style={{ whiteSpace: "nowrap", fontFamily: fam(look === "editorial" ? SERIF : ANTON), fontSize: 84, color: r ? palette.onAccent2 || "#111" : palette.onAccent, transform: `translateX(${(r ? 1 : -1) * frame * 7 - 600}px)`, textTransform: look === "editorial" ? "none" : "uppercase" }}>
              {Array(8).fill(String(beat.text || "")).join("  ✦  ")}
            </div>
          </div>
        ))
      ) : null}
      <div style={{ position: "absolute", left: look === "bold" ? 60 : SAFE.x, width: look === "bold" ? W - 120 : SAFE.width, top: marquee ? 330 : 420, height: marquee ? 700 : 860, display: "flex", alignItems: "center", justifyContent: look === "bold" ? "center" : "flex-start", transform: `scale(${1 + 0.035 * ease(frame, 0, frames)})` }}>
        <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look={look} maxWidth={look === "bold" ? W - 120 : SAFE.width} maxLines={4} maxSize={look === "bold" ? 190 : 130} minSize={60} delay={2} emphasisAt={emph} />
      </div>
      {beat.sub ? <div style={{ position: "absolute", left: SAFE.x, top: 1290 }}><Para text={beat.sub} palette={palette} maxLines={2} delay={16} /></div> : null}
    </AbsoluteFill>
  );
}

/* ----------------------------------------------------------------- CTA */
function UrlPill({ text, palette, icon = "link", width = SAFE.width, bg, color, start = 10 }) {
  const shown = dispUrl(text);
  const { size } = fitText(shown, { maxWidth: width - 150, maxLines: 1, maxSize: 46, minSize: 18, weight: 700 });
  return (
    <div style={{ width, display: "flex", alignItems: "center", gap: 20, padding: "24px 32px", borderRadius: 34, background: bg || palette.surface, boxSizing: "border-box", overflow: "hidden" }}>
      <Icon name={icon} size={44} color={palette.accent} />
      <Typewriter text={shown} start={start} cps={30} color={color || palette.surfaceText} size={size} weight={700} />
    </div>
  );
}
export function CTAScene({ beat, palette, brand, frames, look, index, assets }) {
  // sub-shots: A headline/price hero -> B giant action button + tap -> C end card (brand, headline, button, typed url)
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // v6: CTA shots <= 2.5s, each a different layout: A hero, B button tap, E full-screen callout (price/link), C end card, D sign-off
  const shots = ruleShotPlan(beat.cuts || [], frames, 36, UI_SHOT);
  let shk = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) shk = i;
  const sh = { k: shk, n: shots.length, since: frame - shots[shk] };
  const phases = sh.n >= 5 ? ["A", "B", "E", "C", "D"] : sh.n === 4 ? ["A", "B", "E", "C"] : sh.n === 3 ? ["A", "B", "C"] : sh.n === 2 ? ["A", "C"] : ["C"];
  const phaseOf = (k) => (k < phases.length ? phases[k] : (k - phases.length) % 2 ? "D" : "E");
  // v8: the url/contact is typed ONCE (first shot that shows the pill) and then stays complete in every later shot
  const showsPill = (ph) => ph === "B" || ph === "C" || ph === "D" || (ph === "E" && !!beat.price);
  let urlStart = 10;
  for (let k = 0; k < shots.length; k++) if (showsPill(phaseOf(k))) { urlStart = shots[k] + 12; break; }
  const link = beat.url || beat.contact || "";
  const icon = beat.url ? "link" : "wa";
  const price = beat.price ? String(beat.price) : "";
  const action = beat.action || tx("Order now", "Pesan sekarang");
  const head = beat.headline || beat.text;
  const bold = look === "bold";
  const ed = look === "editorial";
  const Y2 = palette.accent2 || "#ffd84d";
  const btnBg = bold ? "#111" : palette.accent;
  const btnFg = bold ? "#fff" : palette.onAccent;
  const headFam = bold ? ANTON : ed ? SERIF : FONT;
  const tapIn = (since) => Math.min(Math.max(14, since), 18);

  const Button = ({ w, h, size, tapAt, f }) => {
    const tapS = interpolate(f, [tapAt - 3, tapAt, tapAt + 6], [1, 0.9, 1], clamp);
    return (
      <div style={{ position: "relative", width: w, height: h, borderRadius: bold ? 0 : ed ? 0 : h / 2, background: ed ? "transparent" : btnBg, border: ed ? `3px solid ${palette.text}` : "none", display: "flex", alignItems: "center", justifyContent: "center", gap: 22, transform: `scale(${tapS * (1 + 0.035 * Math.sin(frame / 5))}) rotate(${bold ? -1.5 : 0}deg)`, overflow: "hidden", boxShadow: ed ? "none" : "0 26px 60px rgba(0,0,0,0.35)" }}>
        <FitLine text={action} maxWidth={w - h - 60} maxSize={size} minSize={34} family={headFam} weight={bold || ed ? 400 : 800} color={ed ? palette.text : btnFg} upper={bold} />
        <div style={{ transform: `translateX(${Math.sin(frame / 4) * 9}px)` }}><Icon name="arrow" size={size * 0.9} color={ed ? palette.accent : bold ? Y2 : btnFg} stroke={3} /></div>
        {!ed ? <Shine every={40} /> : null}
        {f >= tapAt && f < tapAt + 18 ? <div style={{ position: "absolute", left: "50%", top: "50%", width: 40, height: 40, marginLeft: -20, marginTop: -20, borderRadius: 20, background: "rgba(255,255,255,0.5)", transform: `scale(${(f - tapAt) * 2.6})`, opacity: 1 - (f - tapAt) / 18 }} /> : null}
      </div>
    );
  };
  const Stamp = ({ f, size = 260, x, y }) => {
    if (!price) return null;
    const st = spring({ frame: f - 8, fps, config: { damping: 9, stiffness: 230, mass: 0.5 } });
    return (
      <div style={{ position: "absolute", left: x, top: y, width: size, height: size, borderRadius: size / 2, background: bold ? Y2 : ed ? "transparent" : palette.accent, border: ed ? `3px solid ${palette.accent}` : "none", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${interpolate(st, [0, 1], [2.6, 1])}) rotate(${-12 + Math.sin(frame / 10) * 4}deg)`, opacity: interpolate(st, [0, 0.2], [0, 1], clamp), zIndex: 3, boxShadow: ed ? "none" : "0 20px 50px rgba(0,0,0,0.35)" }}>
        <FitLine text={price} maxWidth={size * 0.8} maxSize={size * 0.32} minSize={30} family={headFam} weight={bold || ed ? 400 : 800} italic={ed} color={bold ? palette.onAccent2 || "#111" : ed ? palette.accent : palette.onAccent} align="center" />
      </div>
    );
  };
  const layout = (ph, f0) => {
    const f = frame - f0;
    if (ph === "A") {
      return (
        <AbsoluteFill>
          <div style={{ position: "absolute", left: 70, width: W - 140, top: 330, height: 760, display: "flex", alignItems: "center", justifyContent: bold ? "center" : "flex-start" }}>
            <Kinetic text={head} highlight={beat.highlight} palette={palette} look={look} maxWidth={W - 140} maxLines={4} maxSize={bold ? 190 : ed ? 150 : 140} minSize={70} align={bold ? "center" : "left"} delay={f0 + 2} emphasisAt={f0 + (beat.lead || 0) + 16} />
          </div>
          <Stamp f={f} x={W - 340} y={1040} />
          {ed && firstPhoto(assets, 1) ? (
            <div style={{ position: "absolute", right: 70, top: 880, width: 400, height: 460, borderRadius: "200px 200px 0 0", overflow: "hidden", border: `4px solid ${palette.accent}`, transform: `translate(${(1 - ease(f, 4, 16)) * 400 + Math.sin(frame / 22) * 10}px, ${Math.cos(frame / 19) * 12}px) rotate(${3 + Math.sin(frame / 30) * 2}deg)`, boxShadow: "0 30px 70px rgba(0,0,0,0.5)" }}>
              <Photo src={firstPhoto(assets, 1)} frame={f} dur={80} kb="in" style={{ width: "100%", height: "100%" }} position="center 25%" />
            </div>
          ) : null}
        </AbsoluteFill>
      );
    }
    if (ph === "B") {
      const tap = 16;
      const s1 = spring({ frame: f, fps, config: { damping: 14, stiffness: 140 } });
      return (
        <AbsoluteFill>
          <div style={{ position: "absolute", left: 0, width: W, top: 470, display: "flex", justifyContent: "center", opacity: ease(f, 0, 8) }}>
            <Chip palette={palette} bg={bold ? "#111" : palette.surface} color={bold ? "#fff" : palette.surfaceText} size={36}>{String(brand.name || "")}</Chip>
          </div>
          <div style={{ position: "absolute", left: 70, top: 640, transform: `scale(${0.6 + 0.4 * s1})` }}>
            <Button w={W - 140} h={220} size={bold ? 110 : ed ? 96 : 84} tapAt={tap + 10} f={f} />
          </div>
          <Finger path={[[880, 1330, f0 + 2], [600, 760, f0 + tap + 6], [640, 820, f0 + tap + 30]]} tapAt={[f0 + tap + 10]} color={palette.accent} ring="#15151c" />
          <Confetti at={f0 + tap + 10} x={W / 2} y={750} palette={palette} n={22} />
          {link ? <div style={{ position: "absolute", left: 90, top: 1010, opacity: ease(f, 10, 20), transform: `translateY(${(1 - ease(f, 10, 22)) * 80}px)` }}><UrlPill text={link} palette={palette} icon={icon} width={W - 180} start={urlStart} /></div> : null}
        </AbsoluteFill>
      );
    }
    if (ph === "E") {
      // off-device callout: giant price (or giant link) filling the frame
      const s4 = spring({ frame: f, fps, config: { damping: 9, stiffness: 200, mass: 0.6 } });
      const big = price || dispUrl(link) || action;
      const { size } = fitText(big, { maxWidth: W - 260, maxLines: 2, maxSize: price ? 300 : 130, minSize: 60, weight: bold || ed ? 400 : 800, family: headFam });
      return (
        <AbsoluteFill>
          {!ed ? <AbsoluteFill style={{ background: bold ? Y2 : palette.accent, clipPath: `circle(${ease(f, 0, 10) * 130}% at 50% 55%)` }} /> : null}
          <div style={{ position: "absolute", left: 0, right: 0, top: 420, display: "flex", justifyContent: "center", opacity: ease(f, 4, 12) }}>
            <FitLine text={price ? (beat.price_label || tx("only", "cuma")) : action} maxWidth={W - 200} maxSize={72} minSize={40} family={headFam} weight={bold || ed ? 400 : 800} color={ed ? palette.muted : bold ? "#111" : palette.onAccent} align="center" upper={bold} italic={ed} />
          </div>
          <div style={{ position: "absolute", left: 80, width: W - 160, top: 560, height: 520, display: "flex", alignItems: "center", justifyContent: "center", transform: `perspective(1400px) rotateY(${Math.sin(frame / 20) * 10}deg) rotateX(${Math.cos(frame / 26) * 6}deg) scale(${interpolate(s4, [0, 1], [1.3, 1]) + 0.02 * Math.sin(frame / 7)}) rotate(${bold ? -3 : 0}deg)` }}>
            <div style={{ textAlign: "center", fontFamily: fam(headFam), fontWeight: bold || ed ? 400 : 800, fontStyle: ed ? "italic" : undefined, fontSize: size, lineHeight: 1.02, color: ed ? palette.accent2 || palette.accent : bold ? "#111" : palette.onAccent, wordBreak: "break-word" }}>{big}</div>
          </div>
          {price && link ? <div style={{ position: "absolute", left: 90, top: 1130, transform: `translateY(${(1 - ease(f, 10, 22)) * 120}px)` }}><UrlPill text={link} palette={palette} icon={icon} width={W - 180} start={urlStart} /></div> : null}
        </AbsoluteFill>
      );
    }
    if (ph === "D") {
      // sign-off: floating 3D brand badge + giant link, different composition from the end card
      const s3 = spring({ frame: f, fps, config: { damping: 12, stiffness: 150 } });
      const initial = String(brand.name || "?").trim().charAt(0).toUpperCase();
      return (
        <AbsoluteFill>
          <div style={{ position: "absolute", left: W / 2 - 170, top: 300, width: 340, height: 340, borderRadius: bold ? 0 : ed ? "170px 170px 0 0" : 110, background: bold ? Y2 : palette.accent, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: fam(headFam), fontWeight: bold || ed ? 400 : 800, fontSize: 230, color: bold ? palette.onAccent2 || "#111" : palette.onAccent, transform: `perspective(1200px) rotateY(${Math.sin(frame / 18) * 16}deg) rotateX(${Math.cos(frame / 23) * 8}deg) scale(${s3}) translateY(${Math.sin(frame / 14) * 12}px)`, boxShadow: "0 40px 90px rgba(0,0,0,0.4)" }}>{initial}</div>
          <div style={{ position: "absolute", left: 70, width: W - 140, top: 720, display: "flex", justifyContent: "center", opacity: ease(f, 4, 12), transform: `translateY(${(1 - ease(f, 4, 14)) * 60}px)` }}>
            <FitLine text={brand.name || head} maxWidth={W - 140} maxSize={bold ? 130 : 104} minSize={56} family={headFam} weight={bold || ed ? 400 : 800} color={palette.text} align="center" upper={bold} italic={ed} />
          </div>
          <div style={{ position: "absolute", left: 70, width: W - 140, top: 900, display: "flex", justifyContent: "center", opacity: ease(f, 8, 16) }}>
            <FitLine text={action} maxWidth={W - 140} maxSize={56} minSize={36} family={FONT} weight={700} color={palette.accent2 && bold ? Y2 : palette.text} align="center" />
          </div>
          {link ? <div style={{ position: "absolute", left: 90, top: 1060, transform: `translateY(${(1 - ease(f, 10, 22)) * 120}px) scale(1.06)` }}><UrlPill text={link} palette={palette} icon={icon} width={W - 180} start={urlStart} /></div> : null}
        </AbsoluteFill>
      );
    }
    // C: end card, generous spacing, all inside 300..1340
    const s2 = spring({ frame: f, fps, config: { damping: 15, stiffness: 120 } });
    const cw = W - 140;
    return (
      <AbsoluteFill>
        <div style={{ position: "absolute", left: 70, top: 250, width: cw, height: 1090, display: "flex", flexDirection: "column", justifyContent: "center" }}>
        <div style={{ width: cw, padding: ed || bold ? "0" : "56px 50px", boxSizing: "border-box", borderRadius: 52, background: ed || bold ? "transparent" : palette.surface, boxShadow: ed || bold ? "none" : "0 50px 110px rgba(0,0,0,0.4)", display: "flex", flexDirection: "column", gap: 44, transform: `translateY(${(1 - s2) * 300}px) ${idle(frame, 2, 5)}`, opacity: s2 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <div style={{ width: 76, height: 76, borderRadius: 38, background: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: 40, color: palette.onAccent, flexShrink: 0 }}>{String(brand.name || "?").trim().charAt(0).toUpperCase()}</div>
            <FitLine text={brand.name} maxWidth={cw - 220} maxSize={44} weight={800} color={ed || bold ? palette.text : palette.surfaceText} />
          </div>
          <Kinetic text={head} highlight={beat.highlight} palette={ed || bold ? palette : { ...palette, text: palette.surfaceText }} look={look} maxWidth={ed || bold ? cw : cw - 100} maxLines={3} maxSize={bold ? 120 : 96} minSize={48} delay={f0 + 4} align="left" />
          <Button w={ed || bold ? cw : cw - 100} h={150} size={bold ? 76 : 58} tapAt={phases.length === 1 ? 30 : 9999} f={f} />
          {link ? <UrlPill text={link} palette={palette} icon={icon} width={ed || bold ? cw : cw - 100} bg={ed || bold ? palette.surface : palette.surface2} start={urlStart} /> : null}
        </div>
        </div>
        {price && (ed || bold) ? <Stamp f={f} size={210} x={W - 290} y={250} /> : null}
      </AbsoluteFill>
    );
  };
  const photo = ed ? firstPhoto(assets, 2) : null;
  const cur = phaseOf(sh.k);
  const prevPh = sh.k > 0 ? phaseOf(sh.k - 1) : null;
  const startOf = (k) => shots[k] || 0;
  const wipe = sh.k > 0 && prevPh !== cur ? ease(sh.since, 0, 9) : 1;
  return (
    <AbsoluteFill>
      {photo ? (
        <AbsoluteFill>
          <Photo src={photo} frame={frame} dur={frames} kb="panr" style={{ width: W, height: H, filter: "blur(3px) brightness(0.55) saturate(0.8)" }} position="center 20%" />
          <AbsoluteFill style={{ background: /^#[0-9a-f]{6}$/i.test(palette.bg) ? `linear-gradient(180deg, rgba(0,0,0,0.55) 0%, ${palette.bg}d9 35%, ${palette.bg}f2 60%, ${palette.bg} 100%)` : "rgba(0,0,0,0.75)" }} />
        </AbsoluteFill>
      ) : null}
      {bold ? (
        <div style={{ position: "absolute", left: -100, top: 90, width: W + 200, height: 120, background: "#111", transform: "rotate(-3deg)", display: "flex", alignItems: "center", overflow: "hidden" }}>
          <div style={{ whiteSpace: "nowrap", fontFamily: fam(ANTON), fontSize: 76, color: "#fff", transform: `translateX(${-frame * 6}px)` }}>
            {Array(12).fill(String(action).toUpperCase()).map((t, i) => <span key={i} style={{ color: i % 2 ? Y2 : "#fff" }}>{t}{"  ✦  "}</span>)}
          </div>
        </div>
      ) : null}
      {prevPh && wipe < 1 ? <AbsoluteFill style={{ transform: `translateX(${-wipe * 300}px)`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{layout(prevPh, startOf(sh.k - 1))}</AbsoluteFill> : null}
      <AbsoluteFill style={{ transform: wipe < 1 ? `translateX(${(1 - wipe) * W * 0.6}px) scale(${0.92 + 0.08 * wipe})` : undefined, opacity: wipe < 1 ? wipe : 1 }}>
        <AbsoluteFill style={{ transform: camMove(sh.k, sh.since), transformOrigin: "50% 45%" }}>{layout(cur, startOf(sh.k))}</AbsoluteFill>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}

/* ======================================================= v5 LIST EXPLODE
 * Renderer rule: every list (problem items, benefits, after-points) explodes into per-item shots.
 * Each shot is its own layout (one item big + icon/number/photo), foreground layers keep moving (float, 3D tilt,
 * parallax). Header and recap shots reuse the list layouts, mounted in a Sequence so their own animations restart.
 */
const lum = (c) => {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(c || "").trim());
  if (!m) return 0.2;
  const n = parseInt(m[1], 16);
  return (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
};
const fakeWords = (n) => Array.from({ length: n }, (_, i) => ["x", 2 + i * 5]);
const ITEM_FIELDS = (look, palette, i) => (look === "bold" ? [palette.accent, "#111116", palette.accent2 || palette.accent, palette.bg2 || palette.bg][i % 4] : null);

function ItemShot({ item, i, n, v, kind, look, palette, f0, alt, assets, icon, label, beatIndex = 0 }) {
  const vi = v == null ? i : v; // variant index: drives composition/colour/photo rotation across the whole list
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - f0;
  const bad = kind === "problem" || kind === "before";
  const ic = icon || (bad ? "x" : "check");
  const s = spring({ frame: f, fps, config: { damping: 13, stiffness: 170 } });
  const tiltX = Math.sin((frame + i * 13) / 22) * 6;
  const tiltY = Math.cos((frame + i * 17) / 27) * 8;
  const photos = Object.values((assets && assets.photos) || {}).filter(Boolean);
  const Y2 = palette.accent2 || "#ffd84d";
  const numTxt = String(i + 1).padStart(look === "editorial" ? 2 : 1, "0");
  if (look === "bold") {
    const bg = bad ? (vi % 2 ? "#111116" : palette.accent) : ITEM_FIELDS(look, palette, vi + beatIndex);
    const light = lum(bg) > 0.5;
    const onBg = light ? "#111" : "#fff";
    const hi = light ? "#111" : lum(Y2) > 0.45 ? Y2 : "#fff";
    const stamp = spring({ frame: f - 12, fps, config: { damping: 8, stiffness: 240, mass: 0.5 } });
    return (
      <AbsoluteFill style={{ background: bg, overflow: "hidden" }}>
        <div style={{ position: "absolute", left: -400, top: -400, width: W + 800, height: H + 800, backgroundImage: `repeating-linear-gradient(-28deg, rgba(0,0,0,0.10) 0 34px, transparent 34px 118px)`, transform: `translateX(${-((frame * 5) % 268)}px)` }} />
        <div style={{ position: "absolute", right: alt ? undefined : 50, left: alt ? 50 : undefined, top: 150, fontFamily: fam(ANTON), fontSize: 520, lineHeight: 1, color: "transparent", WebkitTextStroke: `8px ${hi}`, opacity: 0.55, transform: `translate(${Math.sin(frame / 18) * 26 - (1 - s) * 300}px, ${Math.cos(frame / 23) * 18}px) rotate(${-6 + Math.sin(frame / 30) * 3}deg)` }}>{i + 1}</div>
        <div style={{ position: "absolute", left: 60, width: W - 120, top: 700, height: 540, display: "flex", alignItems: "center", justifyContent: "center", transform: `perspective(1400px) rotateX(${tiltX * 0.5}deg) rotateY(${tiltY * 0.6}deg) ${idle(frame, i, 10)}` }}>
          <Kinetic text={item} palette={{ ...palette, text: onBg, accent: hi, onAccent: light ? "#fff" : "#111" }} look="bold" maxWidth={W - 120} maxLines={3} maxSize={170} minSize={84} align="center" delay={f0 + 2} stagger={3} highlight={String(item).split(" ").slice(-1)[0]} />
        </div>
        <div style={{ position: "absolute", left: alt ? W - 320 : 90, top: 300, width: 230, height: 230, borderRadius: 115, background: bad ? "#e5484d" : "#111", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${interpolate(stamp, [0, 1], [2.4, 1])}) rotate(${-14 + Math.sin(frame / 9) * 5}deg)`, opacity: interpolate(stamp, [0, 0.2], [0, 1], clamp), boxShadow: "0 24px 50px rgba(0,0,0,0.35)" }}>
          <Icon name={ic} size={140} color={bad ? "#fff" : Y2} stroke={3.4} draw={ease(f, 14, 26)} />
        </div>
        {label ? <div style={{ position: "absolute", left: 0, right: 0, top: 1250, display: "flex", justifyContent: "center", transform: `rotate(-2deg) translateY(${Math.sin(frame / 15) * 6}px)` }}><div style={{ background: "#111", padding: "12px 30px" }}><FitLine text={label} maxWidth={800} maxSize={56} family={ANTON} weight={400} color="#fff" upper /></div></div> : null}
      </AbsoluteFill>
    );
  }
  if (look === "editorial") {
    const ph = photos.length ? photos[(vi + (alt ? 1 : 0) + beatIndex) % photos.length] : null;
    const ph2 = photos.length > 1 ? photos[(vi + 1 + beatIndex) % photos.length] : null;
    const m = ease(f, 0, 12);
    return (
      <AbsoluteFill style={{ overflow: "hidden" }}>
        {ph ? (
          <>
            {/* parallax: blurred far layer drifts one way, sharp mid layer the other, text floats on top */}
            <AbsoluteFill style={{ transform: `translateX(${-30 - (frame % 400) * 0.12}px) scale(1.2)`, filter: `blur(${bad ? 2 : 0}px) saturate(${bad ? 0.35 : 1}) brightness(${bad ? 0.7 : 0.85})` }}>
              <Photo src={ph} frame={frame - f0 + 20} dur={70} kb={alt ? "out" : "in"} style={{ width: W, height: H }} position="center 25%" />
            </AbsoluteFill>
            {ph2 && !bad ? (
              <div style={{ position: "absolute", [vi % 2 ? "left" : "right"]: 90, top: 250 + Math.sin(frame / 20) * 14, width: 640, height: 760, borderRadius: "320px 320px 0 0", overflow: "hidden", border: `5px solid ${palette.accent}`, transform: `translateX(${(1 - m) * (vi % 2 ? -600 : 600) + Math.cos(frame / 25) * 14}px) perspective(1200px) rotateY(${-tiltY}deg)`, boxShadow: "0 30px 70px rgba(0,0,0,0.5)" }}>
                <Photo src={ph2} frame={frame} dur={90} kb="up" style={{ width: "100%", height: "100%" }} position="center 25%" />
              </div>
            ) : null}
            <AbsoluteFill style={{ background: /^#[0-9a-f]{6}$/i.test(palette.bg) ? `linear-gradient(180deg, ${palette.bg}22 0%, ${palette.bg}55 40%, ${palette.bg}e6 66%, ${palette.bg} 100%)` : "linear-gradient(180deg, transparent, rgba(0,0,0,0.85))" }} />
          </>
        ) : (
          <div style={{ position: "absolute", right: 30, top: 200, fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 640, lineHeight: 1, color: "transparent", WebkitTextStroke: `3px ${palette.accent}`, opacity: 0.4, transform: `translateY(${Math.sin(frame / 20) * 20}px)` }}>{numTxt}</div>
        )}
        <div style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top: ph2 && !bad ? 1040 : 820, transform: `translateY(${(1 - m) * 80 + Math.sin((frame + i * 9) / 21) * 8}px)` }}>
          <div style={{ display: "flex", alignItems: "center", gap: 20, marginBottom: 18 }}>
            <div style={{ fontFamily: fam(SERIF), fontStyle: "italic", fontSize: 72, color: palette.accent }}>{numTxt}</div>
            <div style={{ height: 3, width: 180 * m, background: palette.accent }} />
            <div style={{ fontFamily: FONT_STACK, fontWeight: 700, fontSize: 28, letterSpacing: "0.16em", color: palette.muted }}>{label ? String(label).toUpperCase() : `${i + 1} / ${n}`}</div>
          </div>
          <div style={{ position: "relative" }}>
            <Kinetic text={item} palette={palette} look="editorial" maxWidth={SAFE.width} maxLines={ph2 && !bad ? 2 : 3} maxSize={ph2 && !bad ? 104 : 130} minSize={60} delay={f0 + 3} mode="mask" />
            {bad ? <div style={{ position: "absolute", left: 0, top: "52%", height: 5, width: `${ease(f, 26, 40) * 70}%`, background: palette.accent }} /> : null}
          </div>
        </div>
      </AbsoluteFill>
    );
  }
  // device: three distinct compositions rotate per item (icon-top / text-top / colour panel), all floating in 3D
  const glow = bad ? palette.danger || "#e5484d" : palette.success || "#1fae66";
  const arr = (vi + (alt ? 1 : 0)) % 3;
  const chip = (top) => (
    <div style={{ position: "absolute", left: 0, right: 0, top, display: "flex", justifyContent: "center", opacity: ease(f, 0, 8) }}>
      <Chip palette={palette} bg={arr === 2 ? "#ffffff" : palette.surface} color={arr === 2 ? "#15151c" : palette.surfaceText} size={32}>{label ? `${label} · ${i + 1}/${n}` : `${i + 1} / ${n}`}</Chip>
    </div>
  );
  const textBlock = (top, color) => (
    <div style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top, minHeight: 380, display: "flex", alignItems: "center", justifyContent: "center", transform: `perspective(1400px) rotateX(${tiltX * 0.4}deg) rotateY(${-tiltY * 0.5}deg) translateY(${Math.cos((frame + i * 7) / 19) * 9}px)` }}>
      <div style={{ position: "relative" }}>
        <Kinetic text={item} palette={color ? { ...palette, text: color } : palette} look="device" maxWidth={SAFE.width} maxLines={3} maxSize={128} minSize={64} align="center" delay={f0 + 4} />
        {bad ? <div style={{ position: "absolute", left: "8%", right: "8%", top: "50%", height: 10, borderRadius: 5, background: arr === 2 ? "#fff" : glow, transformOrigin: "left", transform: `scaleX(${ease(f, 24, 36)}) rotate(-2deg)` }} /> : null}
      </div>
    </div>
  );
  const tile = (top, size, bg, fg) => (
    <div style={{ position: "absolute", left: W / 2 - size / 2, top, width: size, height: size, borderRadius: size * 0.27, background: bg, display: "flex", alignItems: "center", justifyContent: "center", transform: `perspective(1000px) rotateX(${tiltX * 1.6}deg) rotateY(${tiltY * 2.2}deg) scale(${s}) translateY(${Math.sin(frame / 16) * 14}px)`, boxShadow: `0 40px 90px rgba(0,0,0,0.35)` }}>
      <Icon name={ic} size={size * 0.57} color={fg} stroke={3.2} draw={ease(f, 6, 20)} />
    </div>
  );
  if (arr === 2) {
    // full colour panel sweeps in diagonally; giant icon + white text on it
    const pw = ease(f, 0, 9);
    return (
      <AbsoluteFill style={{ overflow: "hidden" }}>
        <AbsoluteFill style={{ background: glow, clipPath: `polygon(0 0, ${pw * 140}% 0, ${pw * 140 - 40}% 100%, 0 100%)` }} />
        <div style={{ position: "absolute", right: -120, top: 120, opacity: 0.18, transform: `rotate(${frame * 0.6}deg)` }}><Icon name={ic} size={760} color="#fff" stroke={2} /></div>
        {chip(250)}
        {tile(400, 340, "#ffffff", glow)}
        {textBlock(840, "#ffffff")}
      </AbsoluteFill>
    );
  }
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <div style={{ position: "absolute", left: W / 2 - 420, top: arr === 1 ? 700 : 260, width: 840, height: 840, borderRadius: "50%", background: `radial-gradient(circle, ${glow}55 0%, transparent 62%)`, transform: `scale(${0.9 + 0.1 * Math.sin(frame / 14)})` }} />
      {chip(250)}
      {tile(arr === 1 ? 860 : 380, 300, glow, "#fff")}
      {textBlock(arr === 1 ? 380 : 760)}
    </AbsoluteFill>
  );
}

function shotTransition(look, wipe, k) {
  if (wipe >= 1) return {};
  // v8: the outgoing shot fades out within the first 40% of the wipe, so two layouts' texts never overlap for long
  if (look === "bold") return { transform: `scale(${1.14 - 0.14 * wipe}) rotate(${(1 - wipe) * (k % 2 ? 3 : -3)}deg)`, opacity: Math.min(1, wipe * 2.2) };
  if (look === "editorial") return { clipPath: `inset(${(1 - wipe) * 100}% 0 0 0)` };
  return { transform: `translateY(${(1 - wipe) * 70}%) perspective(1600px) rotateX(${(1 - wipe) * -25}deg)`, opacity: Math.min(1, wipe * 2) };
}

/** Generic exploded list: header -> one shot per item -> recap. Head/recap are layouts rendered by the caller. */
function ListExplode({ beat, palette, look, frames, index, assets, items, kind, renderHead, renderRecap, headEnd, icons, label, kinds, labels, nums }) {
  const frame = useCurrentFrame();
  const plan = listPlan({ items, frames, lead: beat.lead || 0, words: beat.words || [], headEnd });
  const sg = segAt(plan, frame);
  const prev = sg.k > 0 ? plan[sg.k - 1] : null;
  const wipe = sg.k > 0 ? ease(sg.since, 0, 8) : 1;
  const draw = (seg, k) => {
    if (seg.kind === "head") return renderHead(seg, k);
    if (seg.kind === "recap") return renderRecap(seg, k);
    const nm = nums ? nums[seg.i] : [seg.i, items.length];
    return <ItemShot item={items[seg.i]} i={nm[0]} n={nm[1]} v={seg.i} kind={kinds ? kinds[seg.i] : kind} look={look} palette={palette} f0={seg.start - (seg.alt ? 20 : 0)} alt={seg.alt} assets={assets} icon={icons && icons[seg.i]} label={labels ? labels[seg.i] : label} beatIndex={index} />;
  };
  return (
    <AbsoluteFill>
      {prev && wipe < 1 ? <AbsoluteFill style={{ transform: `scale(${1 + 0.12 * wipe})`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{draw(prev, sg.k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill style={shotTransition(look, wipe, sg.k)}>{draw(sg, sg.k)}</AbsoluteFill>
    </AbsoluteFill>
  );
}
const inSeq = (seg, node) => <Sequence from={seg.start} durationInFrames={Math.max(1, seg.end - seg.start + 12)} layout="none">{node}</Sequence>;
const recapBeat = (beat, n) => ({ ...beat, lead: 0, words: fakeWords(n + 1), cuts: [] });

export function ProblemScene(props) {
  const { beat, palette, look, frames, index, assets } = props;
  const list = items(beat.items, 4);
  return (
    <ListExplode {...props} items={list} kind="problem"
      renderHead={(seg) => (seg.alt ? inSeq(seg, <ProblemLegacy {...props} beat={recapBeat(beat, list.length)} />) : <ProblemLegacy {...props} />)}
      renderRecap={(seg) => inSeq(seg, <ProblemLegacy {...props} beat={recapBeat(beat, list.length)} frames={seg.end - seg.start + 12} />)} />
  );
}
export function BenefitsScene(props) {
  const { beat } = props;
  const list = items(beat.items, 4);
  const icons = items(beat.icons, 4);
  return (
    <ListExplode {...props} items={list} kind="benefit" icons={list.map((t, i) => icons[i] || BENEFIT_ICONS[i % 4])}
      renderHead={(seg) => (seg.alt ? inSeq(seg, <BenefitsLegacy {...props} beat={recapBeat(beat, list.length)} />) : <BenefitsLegacy {...props} />)}
      renderRecap={(seg) => inSeq(seg, <BenefitsLegacy {...props} beat={recapBeat(beat, list.length)} frames={seg.end - seg.start + 12} />)} />
  );
}
/** Before/after: a 'before' shot (the old way, crossed out), the swipe to 'after', then one shot per after-point, recap. */
export function BeforeAfterScene(props) {
  // v6: title shot -> one shot per "before" point (red X) -> one shot per "after" point (check) -> recap
  const { beat } = props;
  const before = beat.before || {};
  const after = beat.after || {};
  const bp = items(before.points, 3);
  const ap = items(after.points, 3);
  const list = [...bp, ...ap];
  const kinds = [...bp.map(() => "before"), ...ap.map(() => "after")];
  const labels = [...bp.map(() => before.title || tx("Before", "Dulu")), ...ap.map(() => after.title || tx("Now", "Sekarang"))];
  const nums = [...bp.map((_, i) => [i, bp.length]), ...ap.map((_, i) => [i, ap.length])];
  return (
    <ListExplode {...props} items={list} kinds={kinds} labels={labels} nums={nums}
      renderHead={(seg) => inSeq(seg, <BALegacy {...props} beat={{ ...beat, lead: 0, words: [] }} frames={seg.end - seg.start + 400} />)}
      renderRecap={(seg) => inSeq(seg, <BALegacy {...props} beat={{ ...beat, lead: 0, words: [[after.title || tx("now", "sekarang"), -30]] }} frames={seg.end - seg.start + 12} />)} />
  );
}

/* ---------------------------------------------------------- v5 HOOK shots
 * Hook re-composes on each VO phrase: base headline -> highlight word hero -> alternate stack.
 */
function WordHero({ beat, palette, look, f0, assets }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - f0;
  const words = String(beat.text || "").split(/\s+/).filter(Boolean);
  const word = beat.highlight || words.reduce((a, w) => (w.length > a.length ? w : a), "");
  const rest = words.filter((w) => norm(w) !== norm(word)).join(" ");
  const s = spring({ frame: f, fps, config: { damping: 10, stiffness: 200, mass: 0.6 } });
  const fm = look === "bold" ? ANTON : look === "editorial" ? SERIF : FONT;
  const up = look === "bold";
  const { size } = fitText(up ? word.toUpperCase() : word, { maxWidth: W - 260, maxLines: 1, maxSize: 330, minSize: 90, weight: look === "device" ? 800 : 400, family: fm });
  const photo = look === "editorial" ? firstPhoto(assets, 0) : null;
  const bg = look === "bold" ? palette.accent2 || palette.accent : look === "device" ? palette.accent : null;
  const fg = look === "bold" ? palette.onAccent2 || "#111" : look === "device" ? palette.onAccent : palette.text;
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {bg ? <AbsoluteFill style={{ background: bg, clipPath: `circle(${ease(f, 0, 10) * 130}% at 50% 50%)` }} /> : null}
      {photo ? (
        <AbsoluteFill style={{ transform: `scale(${1.5 + 0.12 * ease(f, 0, 80)}) translate(${Math.sin(frame / 30) * 2}%, 8%)` }}>
          <Photo src={photo} frame={frame} dur={120} kb="in" style={{ width: W, height: H, filter: "brightness(0.55)" }} position="center 20%" />
        </AbsoluteFill>
      ) : null}
      <div style={{ position: "absolute", left: 0, width: W, top: 760 - size * 0.55, textAlign: "center", fontFamily: fam(fm), fontStyle: look === "editorial" ? "italic" : undefined, fontWeight: look === "device" ? 800 : 400, fontSize: size, lineHeight: 1.05, color: look === "editorial" ? palette.accent2 || palette.accent : fg, transform: `scale(${interpolate(s, [0, 1], [1.35, 1]) + 0.02 * Math.sin(frame / 8)}) rotate(${(1 - s) * -5 + Math.sin(frame / 20) * 1.2}deg)`, whiteSpace: "nowrap" }}>{up ? word.toUpperCase() : word}</div>
      <div style={{ position: "absolute", left: 80, width: W - 160, top: 1000, textAlign: "center", opacity: ease(f, 6, 14), transform: `translateY(${(1 - ease(f, 6, 16)) * 40 + Math.sin(frame / 17) * 6}px)` }}>
        <FitLine text={up ? rest.toUpperCase() : rest} maxWidth={W - 160} maxSize={64} minSize={34} family={fm} weight={look === "device" ? 800 : 400} color={fg} align="center" />
      </div>
    </AbsoluteFill>
  );
}
function AltStack({ beat, palette, look, f0, assets, brand }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - f0;
  const words = String(beat.text || "").split(/\s+/).filter(Boolean);
  if (look === "bold") {
    const lines = [];
    words.forEach((w, i) => { if (i % 2 === 0) lines.push([w]); else lines[lines.length - 1].push(w); });
    return (
      <AbsoluteFill style={{ background: "#111116", overflow: "hidden" }}>
        {lines.map((l, i) => {
          const s = spring({ frame: f - i * 3, fps, config: SNAP });
          const t = l.join(" ").toUpperCase();
          const on = i % 2 === 1;
          return (
            <div key={i} style={{ position: "absolute", left: 0, right: 0, top: 380 + i * 230, display: "flex", justifyContent: "center", transform: `translateX(${(1 - s) * (i % 2 ? 1 : -1) * 1100 + Math.sin((frame + i * 20) / 18) * 14}px) rotate(${i % 2 ? 2 : -2}deg)` }}>
              <div style={{ background: on ? palette.accent2 || palette.accent : "transparent", padding: "0 26px" }}>
                <FitLine text={t} maxWidth={W - 140} maxSize={190} minSize={80} family={ANTON} weight={400} color={on ? palette.onAccent2 || "#111" : "#fff"} align="center" />
              </div>
            </div>
          );
        })}
      </AbsoluteFill>
    );
  }
  if (look === "editorial") {
    const photo = firstPhoto(assets, 1) || firstPhoto(assets, 0);
    return (
      <AbsoluteFill style={{ overflow: "hidden" }}>
        {photo ? (
          <AbsoluteFill style={{ transform: `translateX(${Math.sin(frame / 40) * 20}px)` }}>
            <Photo src={photo} frame={f} dur={84} kb="out" style={{ width: W, height: H }} position="center 25%" />
            <AbsoluteFill style={{ background: /^#[0-9a-f]{6}$/i.test(palette.bg) ? `linear-gradient(180deg, transparent 30%, ${palette.bg}cc 62%, ${palette.bg} 90%)` : "rgba(0,0,0,0.5)" }} />
          </AbsoluteFill>
        ) : null}
        <div style={{ position: "absolute", left: SAFE.x, width: SAFE.width, top: 900, transform: `translateY(${Math.sin(frame / 22) * 8}px)` }}>
          <Kinetic text={beat.text} highlight={beat.highlight} palette={palette} look="editorial" maxWidth={SAFE.width} maxLines={3} maxSize={128} minSize={60} delay={f0 + 2} mode="mask" />
        </div>
      </AbsoluteFill>
    );
  }
  // device: headline typed into a big search/notification card
  const s = spring({ frame: f, fps, config: { damping: 14 } });
  const { size } = fitText(beat.text || "", { maxWidth: W - 300, maxLines: 3, maxSize: 70, minSize: 40, weight: 800 });
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", left: 70, width: W - 140, top: 520, padding: "44px 44px", boxSizing: "border-box", borderRadius: 48, background: palette.surface, boxShadow: "0 40px 90px rgba(0,0,0,0.4)", transform: `perspective(1400px) translateY(${(1 - s) * 500}px) rotateX(${Math.sin(frame / 22) * 5}deg) rotateY(${Math.cos(frame / 27) * 6}deg)`, display: "flex", gap: 26, alignItems: "flex-start" }}>
        <div style={{ width: 96, height: 96, borderRadius: 28, background: palette.accent, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}><Icon name="bell" size={56} color={palette.onAccent} /></div>
        <div style={{ flex: 1 }}>
          <div style={{ fontFamily: FONT_STACK, fontWeight: 700, fontSize: 30, color: palette.surfaceMuted, marginBottom: 10 }}>{(brand && brand.name) || ""} · {ui("now")}</div>
          <Typewriter text={beat.text || ""} start={f0 + 6} cps={34} color={palette.surfaceText} size={size} weight={800} />
        </div>
      </div>
    </AbsoluteFill>
  );
}
export function HookScene(props) {
  const { beat, palette, look, frames, assets, brand } = props;
  const frame = useCurrentFrame();
  const shots = ruleShotPlan(beat.cuts || [], frames, 34);
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  const since = frame - shots[k];
  const draw = (kk) => {
    const f0 = shots[kk];
    if (kk === 0) return <HookBase {...props} />;
    return kk % 2 === 1 ? <WordHero beat={beat} palette={palette} look={look} f0={f0} assets={assets} /> : <AltStack beat={beat} palette={palette} look={look} f0={f0} assets={assets} brand={brand} />;
  };
  const wipe = k > 0 ? ease(since, 0, 8) : 1;
  return (
    <AbsoluteFill>
      {k > 0 && wipe < 1 ? <AbsoluteFill style={{ transform: `scale(${1 + 0.15 * wipe})`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{draw(k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill style={shotTransition(look, wipe, k)}>{draw(k)}</AbsoluteFill>
    </AbsoluteFill>
  );
}


/* v5 chat: shots alternate the conversation view with a full-screen close-up of the newest message. */
function BubbleCloseup({ msg, palette, brand, look, f0, k }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - f0;
  const s = spring({ frame: f, fps, config: { damping: 12, stiffness: 170 } });
  const brandSide = msg.from === "brand";
  const name = brandSide ? brand.name || "" : tx("Customer", "Pelanggan");
  const bold = look === "bold";
  const ed = look === "editorial";
  const fam0 = ed ? SERIF : FONT;
  const { size } = fitText(msg.text, { maxWidth: 840, maxLines: 6, maxSize: bold ? 92 : 80, minSize: 46, weight: ed ? 400 : 800, family: fam0 });
  const fieldBg = bold ? (k % 4 === 1 ? palette.accent : palette.accent2 || palette.accent) : null;
  const bubbleBg = brandSide ? (bold ? "#111" : ed ? palette.surface : "#dcf8c6") : "#fff";
  const bubbleFg = brandSide && bold ? "#fff" : ed && brandSide ? palette.surfaceText : "#15151c";
  const driftX = Math.sin(frame / 21) * 12;
  const driftY = Math.cos(frame / 17) * 16;
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {fieldBg ? <AbsoluteFill style={{ background: fieldBg, clipPath: `circle(${ease(f, 0, 10) * 130}% at ${brandSide ? 80 : 20}% 60%)` }} /> : null}
      {ed ? <div style={{ position: "absolute", left: 50, top: 220, fontFamily: fam(SERIF), fontSize: 520, lineHeight: 1, color: palette.accent, opacity: 0.35, transform: `translateY(${Math.sin(frame / 25) * 14}px)` }}>“</div> : null}
      <div style={{ position: "absolute", left: 0, right: 0, top: 330, display: "flex", justifyContent: "center", gap: 18, alignItems: "center", opacity: ease(f, 2, 10) }}>
        <div style={{ width: 84, height: 84, borderRadius: 42, background: brandSide ? palette.accent : "#9aa0ad", display: "flex", alignItems: "center", justifyContent: "center", fontFamily: FONT_STACK, fontWeight: 800, fontSize: 42, color: brandSide ? palette.onAccent : "#fff", transform: `rotate(${Math.sin(frame / 12) * 6}deg)` }}>{String(name || "?").trim().charAt(0).toUpperCase()}</div>
        <div style={{ fontFamily: FONT_STACK, fontWeight: 800, fontSize: 40, color: bold ? "#111" : palette.text }}>{name}</div>
        <Icon name="wa" size={50} color={bold ? "#111" : palette.accent} />
      </div>
      <div style={{ position: "absolute", left: 80, width: W - 160, top: 520, display: "flex", justifyContent: brandSide ? "flex-end" : "flex-start", transform: `perspective(1500px) translate(${driftX}px, ${driftY + (1 - s) * 500}px) rotateY(${Math.sin(frame / 27) * 7}deg) rotateX(${Math.cos(frame / 31) * 5}deg) rotate(${brandSide ? 2 : -2}deg) scale(${0.7 + 0.3 * s})` }}>
        <div style={{ maxWidth: 920, padding: "52px 60px", borderRadius: 64, [brandSide ? "borderBottomRightRadius" : "borderBottomLeftRadius"]: 12, background: bubbleBg, color: bubbleFg, fontFamily: fam(fam0), fontStyle: ed ? "italic" : undefined, fontWeight: ed ? 400 : 800, fontSize: size, lineHeight: 1.2, boxShadow: "0 40px 90px rgba(0,0,0,0.35)" }}>
          {msg.text}
          <div style={{ marginTop: 18, textAlign: "right", fontFamily: FONT_STACK, fontStyle: "normal", fontWeight: 700, fontSize: 30, color: "#5aa8e6", opacity: ease(f, 14, 20) }}>✓✓</div>
        </div>
      </div>
    </AbsoluteFill>
  );
}
export function ChatScene(props) {
  const { beat, palette, brand, frames, look } = props;
  const frame = useCurrentFrame();
  const { msgs, at } = chatPlan(beat, frames);
  const shots = ruleShotPlan(beat.cuts || [], frames, 40);
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  const pick = (kk) => {
    // newest message that has arrived by the middle of shot kk
    const mid = shots[kk] + 20;
    let m = -1;
    at.forEach((t, i) => { if (t <= mid) m = i; });
    return m;
  };
  const closeup = (kk) => kk % 2 === 1 && pick(kk) >= 0;
  const draw = (kk) => (closeup(kk) ? <BubbleCloseup msg={msgs[pick(kk)]} palette={palette} brand={brand || {}} look={look} f0={shots[kk]} k={kk} /> : <ChatLegacy {...props} />);
  const since = frame - shots[k];
  const changed = k > 0 && closeup(k) !== closeup(k - 1);
  const wipe = changed ? ease(since, 0, 8) : 1;
  return (
    <AbsoluteFill>
      {changed && wipe < 1 ? <AbsoluteFill style={{ transform: `scale(${1 + 0.12 * wipe})`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{draw(k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill style={shotTransition(look, wipe, k)}>{draw(k)}</AbsoluteFill>
    </AbsoluteFill>
  );
}

/* ======================================================= v6 UI DEMO shots
 * Renderer rule: device/UI mock scenes never hold one composition > 2.5s. Shots rotate
 * full phone (camera push/pan) -> close-up crop of the active UI element (live UI, slow pan) -> off-device callout
 * (giant input / QRIS / send bubble / check) -> full ... CTA follows the same rule (see CTAScene).
 */
const UI_SHOT = 75;
function camMove(k, since) {
  const p = ease(since, 0, UI_SHOT);
  const m = k % 4;
  if (m === 0) return `scale(${1 + 0.07 * p})`;
  if (m === 1) return `scale(${1.08 - 0.07 * p}) rotate(${(1 - p) * 0.8}deg)`;
  if (m === 2) return `translateX(${22 - 44 * p}px) scale(1.04)`;
  return `translate(${-22 + 44 * p}px, ${-16 * p}px) scale(1.04) rotate(${-0.5 + 1 * p}deg)`;
}
function phoneGeom(beat, look) {
  if (beat.variant === "browser") return { px: 70, py: 470, pw: 940, ph: 860 };
  const split = beat.variant === "steps" || look === "editorial";
  const pw = split ? 540 : 620;
  const ph = split ? 1000 : 920;
  return { px: split ? W - pw - 70 : (W - pw) / 2, py: split ? 330 : 420, pw, ph };
}
const FOCUS_Y = { form: 0.3, wa: 0.78, qr: 0.42, check: 0.4, result: 0.42 };
function UICallout({ kind, beat, palette, look, f0, text }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const f = frame - f0;
  const s = spring({ frame: f, fps, config: { damping: 12, stiffness: 160 } });
  const bold = look === "bold";
  const ed = look === "editorial";
  const hf = bold ? ANTON : ed ? SERIF : FONT;
  const field = bold ? (kind === "qr" ? "#111116" : palette.accent2 || palette.accent) : null;
  const ink = bold ? (kind === "qr" ? "#fff" : palette.onAccent2 || "#111") : palette.text;
  const tilt = `perspective(1500px) rotateY(${Math.sin(frame / 21) * 9}deg) rotateX(${Math.cos(frame / 27) * 6}deg) translateY(${(1 - s) * 600 + Math.sin(frame / 15) * 12}px)`;
  const label = (t) => (
    <div style={{ position: "absolute", left: 80, width: W - 160, top: 1120, display: "flex", justifyContent: "center", opacity: ease(f, 6, 14) }}>
      <FitLine text={t} maxWidth={W - 160} maxSize={bold ? 110 : 84} minSize={44} family={hf} weight={bold || ed ? 400 : 800} color={ink} align="center" upper={bold} italic={ed} />
    </div>
  );
  let body = null;
  if (kind === "qr" && UI_LANG === "en") {
    body = (
      <>
        <div style={{ position: "absolute", left: W / 2 - 400, top: 300, width: 800, height: 720, borderRadius: 48, background: "#fff", padding: 60, boxSizing: "border-box", display: "flex", flexDirection: "column", justifyContent: "center", transform: tilt, boxShadow: "0 50px 110px rgba(0,0,0,0.45)" }}>
          <CardForm w={680} palette={palette} start={f0} />
          {f > 40 ? <div style={{ position: "absolute", right: -40, top: -40, width: 200, height: 200, borderRadius: 100, background: palette.success || "#1fae66", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${spring({ frame: f - 40, fps, config: SNAP })})` }}><Icon name="check" size={120} color="#fff" stroke={3.6} draw={ease(f, 42, 54)} /></div> : null}
        </div>
        {label(text || "Pay by card")}
      </>
    );
  } else if (kind === "qr") {
    const scan = ((f % 30) / 30) * 560;
    const ok = spring({ frame: f - 40, fps, config: SNAP });
    body = (
      <>
        <div style={{ position: "absolute", left: W / 2 - 330, top: 330, width: 660, height: 660, borderRadius: 48, background: "#fff", display: "flex", alignItems: "center", justifyContent: "center", transform: tilt, boxShadow: "0 50px 110px rgba(0,0,0,0.45)" }}>
          <QRCode size={560} draw={ease(f, 2, 18)} color="#15151c" />
          <div style={{ position: "absolute", left: 50, right: 50, top: 50 + scan, height: 8, borderRadius: 4, background: palette.accent, boxShadow: `0 0 30px ${palette.accent}` }} />
          {f > 40 ? <div style={{ position: "absolute", right: -40, top: -40, width: 200, height: 200, borderRadius: 100, background: palette.success || "#1fae66", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${ok})` }}><Icon name="check" size={120} color="#fff" stroke={3.6} draw={ease(f, 42, 54)} /></div> : null}
        </div>
        {label(text || "Bayar QRIS")}
      </>
    );
  } else if (kind === "form") {
    const input = String(beat.input || text || "").slice(0, 40);
    const { size } = fitText(input, { maxWidth: W - 330, maxLines: 1, maxSize: 76, minSize: 40, weight: 700 });
    body = (
      <>
        <div style={{ position: "absolute", left: 70, width: W - 140, top: 520, transform: tilt }}>
          <div style={{ height: 190, borderRadius: 40, background: "#fff", border: `8px solid ${palette.accent}`, display: "flex", alignItems: "center", gap: 26, padding: "0 40px", boxShadow: "0 40px 90px rgba(0,0,0,0.4)" }}>
            <Icon name="link" size={84} color={palette.accent} stroke={3} />
            <Typewriter text={input} start={f0 + 4} cps={40} color="#15151c" size={size} weight={700} />
          </div>
          <div style={{ marginTop: 50, height: 170, borderRadius: bold ? 0 : 85, background: bold ? "#111" : palette.accent, display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${interpolate(f, [30, 34, 40], [1, 0.9, 1], clamp)})` }}>
            <FitLine text={beat.button || tx("Continue", "Lanjut")} maxWidth={W - 300} maxSize={80} minSize={40} family={hf} weight={bold || ed ? 400 : 800} color={bold ? "#fff" : palette.onAccent} align="center" upper={bold} />
          </div>
        </div>
        <Finger path={[[900, 1500, f0 + 4], [560, 830, f0 + 28], [600, 900, f0 + 50]]} tapAt={[f0 + 32]} color={palette.accent} ring="#15151c" />
        {label(text || beat.input_label || "")}
      </>
    );
  } else if (kind === "wa") {
    const msg = String(beat.input || text || "").slice(0, 80);
    const { size } = fitText(msg, { maxWidth: 760, maxLines: 4, maxSize: 72, minSize: 42, weight: 700 });
    body = (
      <>
        <div style={{ position: "absolute", left: 90, width: W - 180, top: 430, display: "flex", justifyContent: "flex-end", transform: tilt }}>
          <div style={{ maxWidth: 860, padding: "46px 56px", borderRadius: 60, borderBottomRightRadius: 12, background: "#dcf8c6", color: "#15151c", fontFamily: FONT_STACK, fontWeight: 700, fontSize: size, lineHeight: 1.22, boxShadow: "0 40px 90px rgba(0,0,0,0.4)" }}>
            {msg}
            <div style={{ textAlign: "right", fontSize: 34, color: "#3aa0e8", marginTop: 12, opacity: ease(f, 24, 30) }}>✓✓</div>
          </div>
        </div>
        <div style={{ position: "absolute", left: W / 2 - 110, top: 900, width: 220, height: 220, borderRadius: 110, background: "#25d366", display: "flex", alignItems: "center", justifyContent: "center", transform: `scale(${spring({ frame: f - 10, fps, config: SNAP })}) rotate(${Math.sin(frame / 10) * 8}deg)` }}><Icon name="send" size={120} color="#fff" stroke={3} /></div>
        {label(text || tx("Send on WhatsApp", "Kirim ke WhatsApp"))}
      </>
    );
  } else {
    const ok = spring({ frame: f - 4, fps, config: { damping: 8, stiffness: 200, mass: 0.6 } });
    body = (
      <>
        <div style={{ position: "absolute", left: W / 2 - 230, top: 400, width: 460, height: 460, borderRadius: 230, background: palette.success || "#1fae66", display: "flex", alignItems: "center", justifyContent: "center", transform: `${tilt} scale(${interpolate(ok, [0, 1], [0.3, 1])})`, boxShadow: "0 50px 120px rgba(31,174,102,0.5)" }}>
          <Icon name="check" size={300} color="#fff" stroke={3.4} draw={ease(f, 6, 20)} />
        </div>
        <Confetti at={f0 + 10} x={W / 2} y={630} palette={palette} n={26} />
        {label(text || beat.result || tx("Done!", "Selesai!"))}
      </>
    );
  }
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {field ? <AbsoluteFill style={{ background: field, clipPath: `circle(${ease(f, 0, 10) * 130}% at 50% 50%)` }} /> : null}
      {!bold ? <div style={{ position: "absolute", left: W / 2 - 500, top: 200, width: 1000, height: 1000, borderRadius: "50%", background: `radial-gradient(circle, ${palette.accent}44 0%, transparent 65%)`, transform: `scale(${0.9 + 0.1 * Math.sin(frame / 13)})` }} /> : null}
      {body}
    </AbsoluteFill>
  );
}
export function UIDemoScene(props) {
  const { beat, palette, frames, look } = props;
  const frame = useCurrentFrame();
  const plan = planFlow(beat, frames);
  const shots = ruleShotPlan(beat.cuts || [], frames, 36, UI_SHOT);
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  const since = frame - shots[k];
  // v8: the wide browser mock is never zoom-cropped (its headline/url would be cut at the frame edge)
  const modeOf = (kk) => (kk === 0 ? "full" : (beat.variant === "browser" ? ["callout", "full"] : ["zoom", "callout", "full"])[(kk - 1) % (beat.variant === "browser" ? 2 : 3)]);
  const screenAt = (t) => { let c = 0; plan.starts.forEach((st, i) => { if (t >= st) c = i; }); return c; };
  const g = phoneGeom(beat, look);
  const draw = (kk) => {
    const mode = modeOf(kk);
    const sn = shots[kk];
    const sc = screenAt(sn + 12);
    const kind = plan.kinds[sc];
    if (mode === "callout") return <UICallout kind={kind} beat={beat} palette={palette} look={look} f0={sn} text={kind === "result" ? beat.result : plan.steps[sc] || null} />;
    if (mode === "zoom") {
      const p = ease(frame - sn, 0, UI_SHOT);
      const z = beat.variant === "browser" ? 1.12 + 0.08 * p : 1.85 + 0.2 * p;
      const fx = g.px + g.pw / 2 + (p - 0.5) * 40;
      const fy = g.py + g.ph * (FOCUS_Y[kind] || 0.4);
      return <AbsoluteFill style={{ transformOrigin: "0 0", transform: `translate(${W / 2 - z * fx}px, ${860 - z * fy}px) scale(${z})` }}><UIDemoBase {...props} /></AbsoluteFill>;
    }
    return <AbsoluteFill style={{ transform: camMove(kk, frame - sn), transformOrigin: "50% 45%" }}><UIDemoBase {...props} /></AbsoluteFill>;
  };
  const wipe = k > 0 ? ease(since, 0, 7) : 1;
  return (
    <AbsoluteFill>
      {k > 0 && wipe < 1 ? <AbsoluteFill style={{ transform: `scale(${1 + 0.12 * wipe})`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{draw(k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill style={shotTransition(look, wipe, k)}>{draw(k)}</AbsoluteFill>
    </AbsoluteFill>
  );
}

/* ======================================================= v8 WEBSITE (real screenshots)
 * Real captures of the customer's own website (mobile + desktop, hero + tall scroll) inside phone / browser mocks.
 * Shots <= 2.5s rotate: phone scroll -> browser scroll -> hero close-up -> phone zoom; the scroll position is continuous
 * across shots so it reads as one browsing session. assets.site = {m_full, m_hero, d_full, d_hero: {url, w, h}}.
 */
function SiteScroll({ img, w, h, p, from = 0, to = 0.85 }) {
  // image scaled to the screen width, scrolled from `from` to `to` of its scrollable height as p goes 0..1
  if (!img) return null;
  const ih = (w * img.h) / Math.max(1, img.w);
  const range = Math.max(0, ih - h);
  const y = range * (from + (to - from) * p);
  return <Img src={img.url} style={{ position: "absolute", left: 0, top: -y, width: w, height: ih }} />;
}
function PhoneSite({ img, sw, sh, pw, p, from, to }) {
  // Phone screen: status bar clears the notch, then the full-length capture (native aspect, width-fit) scrolls under it.
  const sb = Math.round(pw * 0.11);
  return (
    <>
      <div style={{ position: "absolute", left: 0, top: 0, width: sw, height: sb, background: "#fff", zIndex: 5, display: "flex", alignItems: "flex-end", justifyContent: "space-between", padding: `0 ${pw * 0.07}px ${pw * 0.015}px`, boxSizing: "border-box", fontFamily: FONT_STACK, fontWeight: 700, fontSize: pw * 0.03, color: "#111" }}>
        <span>9:41</span><span>●●● ▮</span>
      </div>
      <div style={{ position: "absolute", left: 0, top: sb, width: sw, height: sh - sb, overflow: "hidden" }}>
        <SiteScroll img={img} w={sw} h={sh - sb} p={p} from={from} to={to} />
      </div>
    </>
  );
}
function siteHost(beat, brand) {
  const u = String(beat.url || (brand && brand.site) || "").replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/.*$/, "");
  return u || String((brand && brand.name) || "");
}
export function WebsiteScene({ beat, palette, frames, look, index, assets, brand }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const site = (assets && assets.site) || {};
  const mob = site.m_full || site.m_hero;
  const desk = site.d_full || site.d_hero;
  const hero = site.m_hero || site.m_full;
  const bold = look === "bold";
  const ed = look === "editorial";
  const hf = bold ? ANTON : ed ? SERIF : FONT;
  const host = siteHost(beat, brand);
  const shots = ruleShotPlan(beat.cuts || [], frames, 36, UI_SHOT);
  let k = 0;
  for (let i = 0; i < shots.length; i++) if (frame >= shots[i]) k = i;
  const order = [mob && "phone", desk && "browser", hero && "closeup", mob && "zoom"].filter(Boolean);
  const kinds = order.length ? order : ["none"];
  const gp = ease(frame, 0, frames); // global browsing progress (continuous across shots)
  const label = (top, maxSize = bold ? 92 : 76) => (
    <div style={{ position: "absolute", left: 70, width: W - 140, top, display: "flex", justifyContent: "center" }}>
      <Kinetic text={beat.text || host} highlight={beat.highlight} palette={palette} look={look} maxWidth={W - 140} maxLines={2} maxSize={maxSize} minSize={44} align="center" delay={2} />
    </div>
  );
  const urlChip = (top) => (
    <div style={{ position: "absolute", left: 0, right: 0, top, display: "flex", justifyContent: "center", opacity: ease(frame, 4, 12) }}>
      <Chip palette={palette} bg={bold ? "#111" : palette.surface} color={bold ? "#fff" : palette.surfaceText} size={34}>{"🔗 " + host}</Chip>
    </div>
  );
  const draw = (kk) => {
    const kind = kinds[kk % kinds.length];
    const f0 = shots[kk];
    const f = frame - f0;
    const s = spring({ frame: f, fps, config: { damping: 15, stiffness: 140 } });
    const tilt = `perspective(1600px) rotateY(${Math.sin(frame / 24) * 7}deg) rotateX(${Math.cos(frame / 29) * 4}deg)`;
    if (kind === "phone") {
      const pw = 560, ph = 1060, sw = pw * 0.948, sh = ph - pw * 0.052;
      return (
        <AbsoluteFill>
          {label(200)}
          <div style={{ position: "absolute", left: (W - pw) / 2, top: 520, transform: `${tilt} translateY(${(1 - s) * 500}px)` }}>
            <PhoneFrame palette={palette} width={pw} height={ph} screenBg="#fff">
              <PhoneSite img={mob} sw={sw} sh={sh} pw={pw} p={gp} from={0} to={0.55} />
            </PhoneFrame>
          </div>
        </AbsoluteFill>
      );
    }
    if (kind === "browser") {
      const bw = 960, bh = 760;
      return (
        <AbsoluteFill>
          {label(210)}
          <div style={{ position: "absolute", left: (W - bw) / 2, top: 560, transform: `${tilt} scale(${0.7 + 0.3 * s})` }}>
            <BrowserFrame palette={palette} width={bw} height={bh} urlNode={<FitLine text={host} maxWidth={bw - 300} maxSize={30} minSize={18} weight={700} color={palette.isDark ? "#ddd" : "#333"} />}>
              <SiteScroll img={desk} w={bw} h={bh - 92} p={gp} from={0} to={0.6} />
            </BrowserFrame>
          </div>
          {urlChip(1380)}
        </AbsoluteFill>
      );
    }
    if (kind === "closeup") {
      const z = 1;
      const iw = W * z;
      const ih = hero ? (iw * hero.h) / Math.max(1, hero.w) : H;
      return (
        <AbsoluteFill style={{ overflow: "hidden", background: palette.bg }}>
          {/* the site's own text stays in the upper panel; our headline sits on a solid band below it (never on top of site text) */}
          <div style={{ position: "absolute", left: 0, top: 0, width: W, height: 1160, overflow: "hidden", background: "#fff" }}>
            {hero ? <Img src={hero.url} style={{ position: "absolute", left: 0, top: 190 - 120 * ease(f, 0, UI_SHOT), width: iw, height: ih, transform: `scale(${1 + 0.04 * ease(f, 0, UI_SHOT)})`, transformOrigin: "50% 0" }} /> : null}
            <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 160, background: `linear-gradient(180deg, rgba(0,0,0,0), ${palette.bg})` }} />
          </div>
          <div style={{ position: "absolute", left: 70, width: W - 140, top: 1200 }}>
            <Kinetic text={beat.text || host} highlight={beat.highlight} palette={palette} look={look} maxWidth={W - 140} maxLines={2} maxSize={bold ? 100 : 84} minSize={44} align="left" delay={f0 + 2} />
          </div>
          {urlChip(1480)}
        </AbsoluteFill>
      );
    }
    if (kind === "zoom") {
      const pw = 560, ph = 1060, sw = pw * 0.948, sh = ph - pw * 0.052;
      const z = 1.3 + 0.08 * ease(f, 0, UI_SHOT);
      const fx = W / 2, fy = 520 + ph * 0.42;
      return (
        <AbsoluteFill>
          <AbsoluteFill style={{ transformOrigin: "0 0", transform: `translate(${W / 2 - z * fx}px, ${820 - z * fy}px) scale(${z})` }}>
            <div style={{ position: "absolute", left: (W - pw) / 2, top: 520 }}>
              <PhoneFrame palette={palette} width={pw} height={ph} screenBg="#fff">
                <PhoneSite img={mob} sw={sw} sh={sh} pw={pw} p={gp} from={0.2} to={0.85} />
              </PhoneFrame>
            </div>
          </AbsoluteFill>
          {urlChip(1560)}
        </AbsoluteFill>
      );
    }
    return <StatementBase beat={beat} palette={palette} frames={frames} look={look} index={index} />;
  };
  const since = frame - shots[k];
  const wipe = k > 0 ? ease(since, 0, 7) : 1;
  return (
    <AbsoluteFill>
      {k > 0 && wipe < 1 ? <AbsoluteFill style={{ transform: `scale(${1 + 0.12 * wipe})`, opacity: Math.max(0, 1 - wipe * 2.5) }}>{draw(k - 1)}</AbsoluteFill> : null}
      <AbsoluteFill style={shotTransition(look, wipe, k)}>{draw(k)}</AbsoluteFill>
    </AbsoluteFill>
  );
}

export const SCENES = {
  hook: HookScene,
  problem: ProblemScene,
  ui_demo: UIDemoScene,
  chat: ChatScene,
  stat: StatScene,
  before_after: BeforeAfterScene,
  benefits: BenefitsScene,
  showcase: ShowcaseScene,
  quote: QuoteScene,
  statement: StatementScene,
  footage: FootageScene,
  cta: CTAScene,
  website: WebsiteScene,
};
