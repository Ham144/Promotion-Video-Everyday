import React from "react";
import { AbsoluteFill } from "remotion";
import { SlideHook } from "./SlideHook";
import { SlidePoint } from "./SlidePoint";
import { SlideData } from "./SlideData";
import { SlideCTA } from "./SlideCTA";
import { colors } from "./theme";

export const COMPOSITION_IDS = {
  hook: "SlideHook",
  point: "SlidePoint",
  data: "SlideData",
  cta: "SlideCTA",
};

export const getCompositionIdForSlide = (slide) => {
  switch (slide?.type) {
    case "hook":
      return COMPOSITION_IDS.hook;
    case "point":
      return COMPOSITION_IDS.point;
    case "data":
      return COMPOSITION_IDS.data;
    case "cta":
      return COMPOSITION_IDS.cta;
    default:
      return COMPOSITION_IDS.point;
  }
};

export const SingleSlide = ({
  type,
  heading,
  body,
  chartData,
  slideNumber,
  handle,
  animate = false,
}) => {
  switch (type) {
    case "hook":
      return (
        <SlideHook heading={heading} handle={handle} animate={animate} />
      );
    case "point":
      return (
        <SlidePoint
          heading={heading}
          body={body}
          slideNumber={slideNumber}
          handle={handle}
          animate={animate}
        />
      );
    case "data":
      return (
        <SlideData
          heading={heading}
          chartData={chartData}
          slideNumber={slideNumber}
          handle={handle}
          animate={animate}
        />
      );
    case "cta":
      return (
        <SlideCTA
          heading={heading}
          body={body}
          handle={handle}
          animate={animate}
        />
      );
    default:
      return (
        <AbsoluteFill style={{ backgroundColor: colors.bg }}>
          <SlidePoint
            heading={heading || "Untitled"}
            body={body}
            slideNumber={slideNumber}
            handle={handle}
            animate={animate}
          />
        </AbsoluteFill>
      );
  }
};
