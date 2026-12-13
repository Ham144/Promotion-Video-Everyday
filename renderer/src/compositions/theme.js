import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { DISPLAY_FONT, BODY_FONT, HEADLINE_FONT } from "./fonts";

export const colors = {
  /* ---------- New dark system ("Sudi Mampir" style) ---------- */
  bg: "var(--brand-bg, #161616)",
  bgDeep: "color-mix(in srgb, var(--brand-bg, #161616) 72%, black)",
  accent: "var(--rachel-accent, #ff6b4a)",
  accentDeep: "color-mix(in srgb, var(--rachel-accent, #ff6b4a) 75%, black)",
  accentSoft: "color-mix(in srgb, var(--rachel-accent, #ff6b4a) 10%, transparent)",
  accentLine: "color-mix(in srgb, var(--rachel-accent, #ff6b4a) 55%, transparent)",
  accentGlow: "color-mix(in srgb, var(--rachel-accent, #ff6b4a) 50%, transparent)",
  smoke: "rgba(255, 255, 255, 0.62)",
  ash: "rgba(255, 255, 255, 0.32)",
  card: "rgba(255, 255, 255, 0.045)",
  hairline: "rgba(255, 255, 255, 0.10)",
  track: "rgba(255, 255, 255, 0.08)",
  /* ---------- Legacy paper/forest tokens (kept for RemotionShort) ---------- */
  paper: "#F7F4EE",
  ink: "#14201A",
  cream: "#F7F4EE",
  forest: "#1F6B4A",
  forestSoft: "#2A8F63",
  forestMuted: "#D8E8DF",
  muted: "#5C6B63",
  mutedSoft: "#8A968F",
  barTrack: "#E8E2D8",
};

export const spacing = {
  padX: 72,
  padY: 80,
  chromeTop: 56,
  chromeBottom: 52,
  chromeSide: 64,
};

export const radius = {
  sm: 6,
  md: 10,
  bar: 8,
  pill: 999,
};

export const fonts = {
  display: DISPLAY_FONT,
  body: BODY_FONT,
  headline: HEADLINE_FONT,
};

/** Subtle paper grain via CSS repeating radial gradients (no image asset). */
export const paperGrainStyle = {
  backgroundImage: `
    radial-gradient(circle at 20% 30%, rgba(20, 32, 26, 0.035) 0.6px, transparent 1px),
    radial-gradient(circle at 80% 70%, rgba(20, 32, 26, 0.03) 0.5px, transparent 1px),
    linear-gradient(180deg, ${colors.paper} 0%, #F3EFE6 100%)
  `,
  backgroundSize: "12px 12px, 18px 18px, 100% 100%",
};

export const inkGrainStyle = {
  backgroundImage: `
    radial-gradient(circle at 25% 35%, rgba(247, 244, 238, 0.04) 0.6px, transparent 1px),
    radial-gradient(circle at 75% 65%, rgba(247, 244, 238, 0.03) 0.5px, transparent 1px),
    linear-gradient(165deg, #14201A 0%, #1A2B22 55%, #12241C 100%)
  `,
  backgroundSize: "14px 14px, 20px 20px, 100% 100%",
};

/** Dark charcoal vignette + faint grain — base layer of every new slide. */
export const darkBgStyle = {
  backgroundColor: colors.bg,
  backgroundImage: `
    radial-gradient(130% 95% at 50% 16%, color-mix(in srgb, var(--brand-bg, #161616) 85%, white) 0%, var(--brand-bg, #161616) 46%, color-mix(in srgb, var(--brand-bg, #161616) 72%, black) 100%),
    radial-gradient(circle at 22% 28%, rgba(255, 255, 255, 0.028) 0.7px, transparent 1.2px),
    radial-gradient(circle at 78% 72%, rgba(255, 255, 255, 0.022) 0.6px, transparent 1px)
  `,
  backgroundSize: "100% 100%, 14px 14px, 20px 20px",
};

/** Faint dot-grid overlay for the HUD feel. Render as an absolutely-positioned layer. */
export const dotGridStyle = {
  position: "absolute",
  inset: 0,
  backgroundImage:
    "radial-gradient(rgba(255, 255, 255, 0.055) 1.1px, transparent 1.6px)",
  backgroundSize: "30px 30px",
  pointerEvents: "none",
};

/**
 * Small pill badge, e.g. "HOOK", "02 POIN", "DATA".
 * tone="accent" (coral) or "ghost" (neutral).
 */
export const Pill = ({ children, tone = "accent" }) => {
  const isAccent = tone === "accent";
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        border: `1.5px solid ${
          isAccent ? colors.accentLine : colors.hairline
        }`,
        backgroundColor: isAccent
          ? colors.accentSoft
          : "rgba(255, 255, 255, 0.04)",
        color: isAccent ? colors.accent : colors.smoke,
        borderRadius: radius.pill,
        padding: "13px 30px",
        fontFamily: fonts.body,
        fontSize: 24,
        fontWeight: 700,
        letterSpacing: "0.22em",
        textTransform: "uppercase",
        lineHeight: 1,
        whiteSpace: "nowrap",
      }}
    >
      {children}
    </div>
  );
};

/** Top-right HUD chip, e.g. "FRAME 0600". Auto-reads the current frame. */
export const HudFrame = ({ label }) => {
  const frame = useCurrentFrame();
  const text = label ?? `FRAME ${String(frame).padStart(4, "0")}`;
  return (
    <div
      style={{
        border: `1px solid ${colors.hairline}`,
        backgroundColor: "rgba(255, 255, 255, 0.04)",
        borderRadius: radius.pill,
        padding: "12px 24px",
        fontFamily: fonts.body,
        fontSize: 22,
        fontWeight: 600,
        letterSpacing: "0.24em",
        color: colors.ash,
        lineHeight: 1,
        whiteSpace: "nowrap",
      }}
    >
      {text}
    </div>
  );
};

const glowTextStyle = {
  color: colors.accent,
  textShadow: `0 0 26px ${colors.accentGlow}, 0 0 80px rgba(255, 107, 74, 0.28)`,
};

/**
 * Big bold condensed headline with automatic coral accent:
 * - multi-line heading  -> the LAST line glows coral
 * - single-line heading -> the LAST word glows coral
 */
export const AccentHeading = ({
  text,
  fontSize = 112,
  align = "center",
  lineHeight = 1.04,
  style,
}) => {
  const lines = String(text ?? "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

  return (
    <div style={{ textAlign: align, ...style }}>
      {lines.map((line, i) => {
        const isLast = i === lines.length - 1;
        let content;
        if (isLast && lines.length === 1) {
          const words = line.split(/\s+/);
          const lastWord = words.pop();
          content = (
            <>
              {words.length > 0 ? (
                <span style={{ color: colors.paper }}>
                  {words.join(" ")}{" "}
                </span>
              ) : null}
              <span style={glowTextStyle}>{lastWord}</span>
            </>
          );
        } else {
          content = (
            <span
              style={isLast ? glowTextStyle : { color: colors.paper }}
            >
              {line}
            </span>
          );
        }
        return (
          <div
            key={i}
            style={{
              fontFamily: fonts.headline,
              fontSize,
              lineHeight,
              textTransform: "uppercase",
              letterSpacing: "0.01em",
            }}
          >
            {content}
          </div>
        );
      })}
    </div>
  );
};

/**
 * Shared slide frame: dark bg + dot grid, top row (pill | HUD),
 * centered content area, bottom row (handle | RACHEL wordmark).
 */
export const SlideShell = ({
  pill,
  hudLabel,
  handle,
  children,
  contentStyle,
}) => {
  return (
    <AbsoluteFill style={{ ...darkBgStyle, fontFamily: fonts.body }}>
      <div style={dotGridStyle} />

      <div
        style={{
          position: "absolute",
          top: 64,
          left: 64,
          right: 64,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          zIndex: 3,
        }}
      >
        <div>{pill}</div>
        <HudFrame label={hudLabel} />
      </div>

      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "170px 72px 150px",
          zIndex: 2,
          ...contentStyle,
        }}
      >
        {children}
      </div>

      <div
        style={{
          position: "absolute",
          bottom: 54,
          left: 64,
          right: 64,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          zIndex: 3,
        }}
      >
        <div
          style={{
            fontFamily: fonts.body,
            fontSize: 22,
            fontWeight: 600,
            letterSpacing: "0.12em",
            color: colors.ash,
          }}
        >
          {handle}
        </div>
        <div
          style={{
            fontFamily: fonts.body,
            fontSize: 20,
            fontWeight: 700,
            letterSpacing: "0.34em",
            color: colors.ash,
          }}
        >
          RACHEL
        </div>
      </div>
    </AbsoluteFill>
  );
};

export const SlideChrome = ({
  slideNumber,
  handle,
  variant = "paper",
}) => {
  const isInk = variant === "ink";
  const color = isInk ? "rgba(247, 244, 238, 0.45)" : colors.mutedSoft;

  return (
    <>
      {slideNumber != null ? (
        <div
          style={{
            position: "absolute",
            top: spacing.chromeTop,
            left: spacing.chromeSide,
            color,
            fontFamily: fonts.body,
            fontSize: 22,
            fontWeight: 600,
            letterSpacing: "0.08em",
            zIndex: 2,
          }}
        >
          {String(slideNumber).padStart(2, "0")}
        </div>
      ) : null}
      {handle ? (
        <div
          style={{
            position: "absolute",
            bottom: spacing.chromeBottom,
            right: spacing.chromeSide,
            color,
            fontFamily: fonts.body,
            fontSize: 20,
            fontWeight: 500,
            zIndex: 2,
          }}
        >
          {handle}
        </div>
      ) : null}
    </>
  );
};
