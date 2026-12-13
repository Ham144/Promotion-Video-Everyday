import React from "react";
import {
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import {
  colors,
  fonts,
  radius,
  AccentHeading,
  Pill,
  SlideShell,
} from "./theme";

export const SlideCTA = ({ heading, body, handle, animate = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const scale = animate
    ? spring({
        frame,
        fps,
        config: { damping: 14, stiffness: 100, mass: 0.6 },
        from: 0.92,
        to: 1,
      })
    : 1;

  const opacity = animate
    ? interpolate(frame, [0, 12], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

  const bodyLines = String(body || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

  return (
    <SlideShell pill={<Pill>Follow</Pill>} handle={handle}>
      {/* soft coral ambient glow */}
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: "42%",
          width: 720,
          height: 720,
          borderRadius: "50%",
          transform: "translate(-50%, -50%)",
          background:
            "radial-gradient(circle, rgba(255, 107, 74, 0.09) 0%, transparent 65%)",
          zIndex: 0,
        }}
      />

      <div
        style={{
          opacity,
          transform: `scale(${scale})`,
          textAlign: "center",
          width: "100%",
          zIndex: 1,
        }}
      >
        <AccentHeading text={heading} fontSize={100} align="center" />

        {bodyLines.length > 0 ? (
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 16,
              marginTop: 40,
              alignItems: "center",
            }}
          >
            {bodyLines.map((line, i) => {
              const isUrl =
                /pethalvoid\.com/i.test(line) ||
                /^https?:\/\//i.test(line) ||
                /^Source:/i.test(line);
              return (
                <p
                  key={`${i}-${line.slice(0, 24)}`}
                  style={{
                    color: isUrl ? colors.accent : colors.smoke,
                    fontFamily: fonts.body,
                    fontSize: isUrl ? 30 : 28,
                    fontWeight: isUrl ? 700 : 400,
                    lineHeight: 1.5,
                    margin: 0,
                    wordBreak: "break-word",
                    maxWidth: 820,
                    textShadow: isUrl
                      ? `0 0 16px ${colors.accentGlow}`
                      : "none",
                  }}
                >
                  {line}
                </p>
              );
            })}
          </div>
        ) : null}

        {handle ? (
          <div
            style={{
              display: "inline-block",
              marginTop: 48,
              padding: "20px 54px",
              borderRadius: radius.pill,
              background: `linear-gradient(135deg, ${colors.accentDeep}, ${colors.accent})`,
              color: "#161616",
              fontFamily: fonts.body,
              fontSize: 30,
              fontWeight: 700,
              letterSpacing: "0.06em",
              boxShadow: `0 0 34px ${colors.accentGlow}`,
            }}
          >
            {handle}
          </div>
        ) : null}
      </div>
    </SlideShell>
  );
};
