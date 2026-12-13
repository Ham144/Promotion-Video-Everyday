import { loadFont as loadInstrumentSerif } from "@remotion/google-fonts/InstrumentSerif";
import { loadFont as loadDMSans } from "@remotion/google-fonts/DMSans";
import { loadFont as loadAnton } from "@remotion/google-fonts/Anton";

const { fontFamily: displayFontFamily } = loadInstrumentSerif("normal", {
  weights: ["400"],
  subsets: ["latin"],
});

const { fontFamily: bodyFontFamily } = loadDMSans("normal", {
  weights: ["400", "500", "600", "700"],
  subsets: ["latin"],
});

const { fontFamily: headlineFontFamily } = loadAnton("normal", {
  weights: ["400"],
  subsets: ["latin"],
});

/** Instrument Serif — kept for legacy (RemotionShort) */
export const DISPLAY_FONT = displayFontFamily;

/** DM Sans — body, UI, meta, chart labels */
export const BODY_FONT = bodyFontFamily;

/** Anton — big bold condensed headlines for the new dark carousel system */
export const HEADLINE_FONT = headlineFontFamily;

/** @deprecated Prefer BODY_FONT or DISPLAY_FONT */
export const FONT_FAMILY = bodyFontFamily;
