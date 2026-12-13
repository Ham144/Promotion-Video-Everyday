const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const ELEVEN_BASE = "https://api.elevenlabs.io/v1";

/**
 * Preferred voices by form language (n8n Bahasa → indonesia | english).
 * Indonesian library voices need a paid ElevenLabs plan. Any provider/plan error
 * is surfaced to the renderer; never silently downgrade to a different voice.
 */
const DEFAULT_VOICE_ID = {
  // Arunika - National TV Voice Over (id) — paid API only
  indonesia: "o5s6XRBkPSTD4syv6mZg",
  // Alice - Clear, Engaging Educator (en) — premade, works on free
  english: "Xb7hH8MSUJpSbSDYk0k2",
};

function normalizeLanguage(language = "indonesia") {
  const lang = String(language || "").toLowerCase().trim();
  if (lang.startsWith("en")) return "english";
  return "indonesia";
}

/** Prefer user's API_KEY_ELEVENLABS; accept ELEVENLABS_API_KEY as alias. */
function getApiKey() {
  return (
    process.env.API_KEY_ELEVENLABS ||
    process.env.ELEVENLABS_API_KEY ||
    ""
  )
    .replace(/^["']|["']$/g, "")
    .trim();
}

function getVoiceId(language = "indonesia", preferredVoiceId = "") {
  if (preferredVoiceId && /^[A-Za-z0-9_-]{8,64}$/.test(String(preferredVoiceId))) {
    return String(preferredVoiceId);
  }
  const norm = normalizeLanguage(language);
  const specific =
    norm === "english"
      ? process.env.ELEVENLABS_VOICE_ID_EN
      : process.env.ELEVENLABS_VOICE_ID_ID;
  // Do NOT fall back to a shared ELEVENLABS_VOICE_ID across languages —
  // that caused English voices reading Indonesian (bad accent).
  const fallback = DEFAULT_VOICE_ID[norm];
  return String(specific || fallback)
    .replace(/^["']|["']$/g, "")
    .trim();
}

function getModelId(language = "indonesia") {
  const norm = normalizeLanguage(language);
  const override = process.env.ELEVENLABS_MODEL_ID;
  if (override && String(override).trim()) {
    return String(override).replace(/^["']|["']$/g, "").trim();
  }
  // English: monolingual/turbo (no multilingual accent bleed)
  // Indonesian: multilingual_v2 required for id voices/text quality
  if (norm === "english") {
    return (
      process.env.ELEVENLABS_MODEL_ID_EN || "eleven_turbo_v2_5"
    )
      .replace(/^["']|["']$/g, "")
      .trim();
  }
  return (
    process.env.ELEVENLABS_MODEL_ID_ID || "eleven_multilingual_v2"
  )
    .replace(/^["']|["']$/g, "")
    .trim();
}

/** Build spoken script for one slide (language-aware phrasing). */
function narrationForSlide(slide, language = "indonesia") {
  const norm = normalizeLanguage(language);
  const heading = String(slide?.heading || "").trim();
  const body = String(slide?.body || "").trim();
  const type = String(slide?.type || "point").toLowerCase();
  const pctWord = norm === "english" ? "percent" : "persen";

  if (type === "data") {
    const chart = Array.isArray(slide?.chartData) ? slide.chartData : [];
    const parts = chart
      .slice(0, 6)
      .map((d) => {
        const label = String(d.label || "").trim();
        const value = d.value;
        if (!label) return "";
        return Number.isFinite(Number(value))
          ? `${label}, ${value} ${pctWord}`
          : label;
      })
      .filter(Boolean);
    return [heading, parts.join(". ")].filter(Boolean).join(". ");
  }

  const cleanBody = body
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l && !/^https?:\/\//i.test(l))
    .join(". ");

  if (type === "cta") {
    return [heading, cleanBody.replace(/kurasi\.pethalvoid\.com/gi, "Kurasi")]
      .filter(Boolean)
      .join(". ");
  }

  return [heading, cleanBody].filter(Boolean).join(". ");
}

function probeDurationSeconds(filePath) {
  const out = execFileSync(
    "ffprobe",
    [
      "-v",
      "error",
      "-show_entries",
      "format=duration",
      "-of",
      "default=noprint_wrappers=1:nokey=1",
      filePath,
    ],
    { encoding: "utf8" }
  ).trim();
  const sec = Number(out);
  if (!Number.isFinite(sec) || sec <= 0) {
    throw new Error(`ffprobe failed for ${filePath}: ${out}`);
  }
  return sec;
}

function languageCode(language = "indonesia") {
  return normalizeLanguage(language) === "english" ? "en" : "id";
}

async function requestTts(apiKey, voiceId, modelId, text, langCode) {
  const url = `${ELEVEN_BASE}/text-to-speech/${voiceId}`;
  const body = {
    text,
    model_id: modelId,
    voice_settings: {
      stability: 0.45,
      similarity_boost: 0.75,
      style: 0.15,
      use_speaker_boost: true,
    },
  };
  // Helps pronunciation when voice is not native to the script language
  if (langCode) body.language_code = langCode;

  const res = await fetch(url, {
    method: "POST",
    headers: {
      "xi-api-key": apiKey,
      Accept: "audio/mpeg",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  const errText = res.ok ? "" : await res.text().catch(() => "");
  return { res, errText };
}

/**
 * Synthesize one MP3 via ElevenLabs.
 * Picks the configured high-quality voice. A provider/plan error is surfaced;
 * never silently downgrades to a free voice.
 * @returns {Promise<{ path: string, durationSec: number }>}
 */
async function synthesizeToFile(text, outPath, { language, voiceId: preferredVoiceId } = {}) {
  const apiKey = getApiKey();
  if (!apiKey) {
    throw new Error("API_KEY_ELEVENLABS is not set");
  }
  const norm = normalizeLanguage(language);
  let voiceId = getVoiceId(language, preferredVoiceId);
  const modelId = getModelId(language);
  const langCode = languageCode(language);
  const trimmed = String(text || "").trim().slice(0, 2500);
  if (!trimmed) {
    throw new Error("Empty narration text");
  }

  console.log(
    `[voiceover] lang=${norm} voice=${voiceId} model=${modelId} language_code=${langCode}`
  );

  let { res, errText } = await requestTts(
    apiKey,
    voiceId,
    modelId,
    trimmed,
    langCode
  );

  if (!res.ok) {
    throw new Error(
      `ElevenLabs TTS failed (${res.status}): ${errText.slice(0, 400)}`
    );
  }

  const buf = Buffer.from(await res.arrayBuffer());
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, buf);
  const durationSec = probeDurationSeconds(outPath);
  return { path: outPath, durationSec };
}

/**
 * Generate per-scene VO files for a short.
 * @returns {Promise<null | Array<{ src: string|null, durationInFrames: number, durationSec: number }>>}
 */
async function buildSceneVoiceovers({
  slides,
  language,
  jobDir,
  publicBaseUrl,
  jobId,
  fps = 30,
  enabled = true,
}) {
  if (!enabled) return null;
  if (!getApiKey()) {
    console.warn(
      "[voiceover] API_KEY_ELEVENLABS missing — rendering silent short"
    );
    return null;
  }

  const list = Array.isArray(slides) ? slides : [];
  if (!list.length) return null;

  const padFrames = Math.round(fps * 0.35);
  const sceneAudio = [];

  for (let i = 0; i < list.length; i++) {
    const text = narrationForSlide(list[i], language);
    if (!text.trim()) {
      sceneAudio.push({ src: null, durationInFrames: 0, durationSec: 0 });
      continue;
    }
    const filename = `vo-${i}.mp3`;
    const outPath = path.join(jobDir, filename);
    console.log(
      `[voiceover] scene ${i + 1}/${list.length} (${normalizeLanguage(language)}): synthesizing…`
    );
    const { durationSec } = await synthesizeToFile(text, outPath, {
      language,
    });
    const durationInFrames = Math.max(
      1,
      Math.ceil(durationSec * fps) + padFrames
    );
    const src = `${String(publicBaseUrl).replace(/\/$/, "")}/output/${jobId}/${filename}`;
    sceneAudio.push({ src, durationInFrames, durationSec });
  }

  return sceneAudio;
}

module.exports = {
  getApiKey,
  getVoiceId,
  getModelId,
  normalizeLanguage,
  languageCode,
  narrationForSlide,
  synthesizeToFile,
  buildSceneVoiceovers,
};
