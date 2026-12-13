import React from "react";
import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { SingleSlide } from "./SingleSlide";
import { colors } from "./theme";

export const CarouselVideo = ({
  slides = [],
  handle = "",
  durationPerSlide = 90,
}) => {
  const { fps } = useVideoConfig();
  const framesPerSlide = durationPerSlide || Math.round(fps * 3);

  return (
    <AbsoluteFill style={{ backgroundColor: colors.bg }}>
      {slides.map((slide, index) => (
        <Sequence
          key={`${slide.type}-${slide.slideNumber ?? index}`}
          from={index * framesPerSlide}
          durationInFrames={framesPerSlide}
          name={`slide-${slide.slideNumber ?? index + 1}`}
        >
          <SingleSlide
            type={slide.type}
            heading={slide.heading}
            body={slide.body}
            chartData={slide.chartData}
            slideNumber={slide.slideNumber ?? index + 1}
            handle={handle}
            animate
          />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
