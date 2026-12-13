import React from "react";
import {
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { colors, AccentHeading, Pill, SlideShell } from "./theme";

export const SlideHook = ({ heading, handle, animate = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const delay = 10;
  const progress = animate
    ? spring({
        frame: frame - delay,
        fps,
        config: { damping: 200 },
      })
    : 1;

  const opacity = animate
    ? interpolate(frame - delay, [0, 20], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;

  const translateY = interpolate(progress, [0, 1], [48, 0]);
  const scale = interpolate(progress, [0, 1], [0.96, 1]);

  return (
    <SlideShell pill={<Pill>Hook</Pill>} handle={handle}>
      {/* soft coral ambient glow behind the headline */}
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: "50%",
          width: 760,
          height: 760,
          borderRadius: "50%",
          transform: "translate(-50%, -50%)",
          background:
            "radial-gradient(circle, rgba(255, 107, 74, 0.10) 0%, transparent 65%)",
          zIndex: 0,
        }}
      />
      <div
        style={{
          opacity,
          transform: `translateY(${translateY}px) scale(${scale})`,
          zIndex: 1,
          width: "100%",
        }}
      >
        <AccentHeading text={heading} fontSize={124} align="center" />
      </div>
    </SlideShell>
  );
};
