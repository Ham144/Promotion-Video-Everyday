import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import {
  colors,
  fonts,
  AccentHeading,
  Pill,
  SlideShell,
} from "./theme";

export const SlidePoint = ({
  heading,
  body,
  slideNumber,
  handle,
  animate = true,
}) => {
  const frame = useCurrentFrame();
  const num = String(slideNumber ?? "").padStart(2, "0");

  const headingOpacity = animate
    ? interpolate(frame, [0, 15], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

  const headingY = animate
    ? interpolate(frame, [0, 15], [28, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  const bodyOpacity = animate
    ? interpolate(frame, [15, 30], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

  const bodyY = animate
    ? interpolate(frame, [15, 30], [24, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 0;

  return (
    <SlideShell
      pill={
        <Pill>
          <span style={{ color: colors.accent }}>{num}</span>
          <span>&nbsp;Poin</span>
        </Pill>
      }
      handle={handle}
    >
      {/* giant ghost numeral */}
      <div
        style={{
          position: "absolute",
          right: 36,
          top: 96,
          fontFamily: fonts.headline,
          fontSize: 380,
          lineHeight: 1,
          color: "rgba(255, 255, 255, 0.05)",
          zIndex: 0,
          pointerEvents: "none",
        }}
      >
        {num}
      </div>

      <div style={{ position: "relative", zIndex: 1, width: "100%" }}>
        <div
          style={{
            opacity: headingOpacity,
            transform: `translateY(${headingY}px)`,
          }}
        >
          <AccentHeading text={heading} fontSize={92} align="left" />
        </div>

        <p
          style={{
            color: colors.smoke,
            fontFamily: fonts.body,
            fontSize: 31,
            fontWeight: 400,
            lineHeight: 1.6,
            margin: "38px 0 0 0",
            maxWidth: 860,
            opacity: bodyOpacity,
            transform: `translateY(${bodyY}px)`,
          }}
        >
          {body}
        </p>
      </div>
    </SlideShell>
  );
};
