import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import {
  colors,
  fonts,
  radius,
  AccentHeading,
  Pill,
  SlideShell,
} from "./theme";

const BAR_DELAY = 8;
const BAR_DURATION = 20;

export const SlideData = ({
  heading,
  chartData = [],
  slideNumber,
  handle,
  animate = true,
}) => {
  const frame = useCurrentFrame();
  const maxValue = Math.max(...chartData.map((d) => d.value), 1);
  const num = String(slideNumber ?? "").padStart(2, "0");

  return (
    <SlideShell
      pill={
        <Pill>
          <span style={{ color: colors.accent }}>{num}</span>
          <span>&nbsp;Data</span>
        </Pill>
      }
      handle={handle}
      contentStyle={{ flexDirection: "column", justifyContent: "center" }}
    >
      <div style={{ width: "100%", marginBottom: 64 }}>
        <AccentHeading text={heading} fontSize={78} align="left" />
      </div>

      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 34,
          width: "100%",
        }}
      >
        {chartData.map((item, index) => {
          const barStart = index * BAR_DELAY;
          const widthPct = (item.value / maxValue) * 100;
          const isHighest = item.value === maxValue;

          const progress = animate
            ? interpolate(frame - barStart, [0, BAR_DURATION], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              })
            : 1;

          const labelOpacity = animate
            ? interpolate(frame - barStart, [0, 10], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              })
            : 1;

          return (
            <div
              key={`${item.label}-${index}`}
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 12,
                opacity: labelOpacity,
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "baseline",
                  gap: 16,
                }}
              >
                <div
                  style={{
                    color: colors.paper,
                    fontFamily: fonts.body,
                    fontSize: 26,
                    fontWeight: 600,
                    lineHeight: 1.25,
                    flex: 1,
                  }}
                >
                  {item.label}
                </div>
                <div
                  style={{
                    color: isHighest ? colors.accent : colors.paper,
                    fontFamily: fonts.headline,
                    fontSize: 34,
                    fontWeight: 400,
                    flexShrink: 0,
                    letterSpacing: "0.02em",
                    textShadow: isHighest
                      ? `0 0 18px ${colors.accentGlow}`
                      : "none",
                  }}
                >
                  {item.value}%
                </div>
              </div>

              <div
                style={{
                  height: 30,
                  backgroundColor: colors.track,
                  borderRadius: radius.bar,
                  overflow: "hidden",
                  border: `1px solid ${colors.hairline}`,
                }}
              >
                <div
                  style={{
                    width: `${widthPct * progress}%`,
                    height: "100%",
                    background: isHighest
                      ? `linear-gradient(90deg, ${colors.accentDeep}, ${colors.accent})`
                      : "rgba(255, 255, 255, 0.72)",
                    borderRadius: radius.bar,
                    boxShadow: isHighest
                      ? `0 0 22px ${colors.accentGlow}`
                      : "none",
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </SlideShell>
  );
};
