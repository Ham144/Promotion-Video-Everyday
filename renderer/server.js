require("dotenv").config();

const path = require("path");
const fs = require("fs");
const crypto = require("crypto");
const express = require("express");
const cors = require("cors");
const { v4: uuidv4 } = require("uuid");
const Database = require("better-sqlite3");
const { bundle } = require("@remotion/bundler");
const {
  renderStill,
  renderMedia,
  selectComposition,
} = require("@remotion/renderer");
const { buildSceneVoiceovers, getApiKey } = require("./lib/elevenlabs");

const renderStillAsync = renderStill;
const renderMediaAsync = renderMedia;
const {
  renderMediaOnLambda,
  renderStillOnLambda,
  getRenderProgress,
  downloadMedia,
} = require("@remotion/lambda");

// --- Lambda render engine (AWS ap-southeast-1). Set RENDER_ENGINE=local to use VPS Chromium. ---
const LAMBDA_REGION = process.env.LAMBDA_REGION || "ap-southeast-1";
const LAMBDA_FUNCTION_NAME =
  process.env.LAMBDA_FUNCTION_NAME ||
  "remotion-render-4-0-536-mem2048mb-disk2048mb-120sec";
const LAMBDA_SERVE_URL =
  process.env.LAMBDA_SERVE_URL ||
  "https://remotionlambda-REGION-XXXXXXXXXX.s3.ap-southeast-1.amazonaws.com/sites/sahira-renderer/index.html";
const RENDER_ENGINE = (process.env.RENDER_ENGINE || "lambda").toLowerCase();
const LAMBDA_PROGRESS_TIMEOUT_MS = 10 * 60 * 1000;
// New AWS accounts are limited to 10 concurrent Lambdas; raise via LAMBDA_CONCURRENCY
// env once AWS approves the quota increase request (currently pending).
const LAMBDA_CONCURRENCY = Number(process.env.LAMBDA_CONCURRENCY) || 8;

async function lambdaRenderStill({ composition, inputProps, frame, outputPath }) {
  const { renderId, bucketName } = await renderStillOnLambda({
    region: LAMBDA_REGION,
    functionName: LAMBDA_FUNCTION_NAME,
    serveUrl: LAMBDA_SERVE_URL,
    composition,
    inputProps,
    imageFormat: "png",
    frame,
    privacy: "public",
  });
  await downloadMedia({
    region: LAMBDA_REGION,
    bucketName,
    renderId,
    outPath: outputPath,
  });
}

async function lambdaRenderVideo({ inputProps, outputPath }) {
  const { renderId, bucketName } = await renderMediaOnLambda({
    region: LAMBDA_REGION,
    functionName: LAMBDA_FUNCTION_NAME,
    serveUrl: LAMBDA_SERVE_URL,
    composition: "RemotionShort",
    inputProps,
    codec: "h264",
    privacy: "public",
    concurrency: LAMBDA_CONCURRENCY,
  });
  const started = Date.now();
  for (;;) {
    const progress = await getRenderProgress({
      renderId,
      bucketName,
      functionName: LAMBDA_FUNCTION_NAME,
      region: LAMBDA_REGION,
    });
    if (progress.done) break;
    if (progress.fatalErrorEncountered) {
      const msg =
        (progress.errors && progress.errors[0] && progress.errors[0].message) ||
        "Lambda render failed";
      throw new Error(msg);
    }
    if (Date.now() - started > LAMBDA_PROGRESS_TIMEOUT_MS) {
      throw new Error("Lambda render timed out after 10 minutes");
    }
    await new Promise((r) => setTimeout(r, 3000));
  }
  await downloadMedia({
    region: LAMBDA_REGION,
    bucketName,
    renderId,
    outPath: outputPath,
  });
}

const PORT = Number(process.env.PORT) || 3001;
const PUBLIC_BASE_URL =
  process.env.PUBLIC_BASE_URL || `http://localhost:${PORT}`;
const API_KEY = (process.env.API_KEY || "").replace(/^["']|["']$/g, "").trim();
const OUTPUT_DIR = path.join(__dirname, "public", "output");
const DATA_DIR = path.join(__dirname, "data");
const DB_PATH = path.join(DATA_DIR, "renderer.db");
const ENTRY_POINT = path.join(__dirname, "src", "index.jsx");
const CLEANUP_AGE_MS = 7 * 24 * 60 * 60 * 1000; // 7 days — Nest mirrors on approve; keep safety buffer
const STILL_FRAME = 60;

const COMPOSITION_BY_TYPE = {
  hook: "SlideHook",
  point: "SlidePoint",
  data: "SlideData",
  cta: "SlideCTA",
};

if (!fs.existsSync(OUTPUT_DIR)) {
  fs.mkdirSync(OUTPUT_DIR, { recursive: true });
}
if (!fs.existsSync(DATA_DIR)) {
  fs.mkdirSync(DATA_DIR, { recursive: true });
}

const db = new Database(DB_PATH);
db.pragma("journal_mode = WAL");
db.exec(`
  CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    key_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
  );

  CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    handle TEXT,
    slide_count INTEGER DEFAULT 0,
    result_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
  );
`);

function hashKey(key) {
  return crypto.createHash("sha256").update(key).digest("hex");
}

function syncEnvApiKey() {
  if (!API_KEY) {
    console.warn(
      "WARNING: API_KEY is not set. Protected endpoints will reject all requests."
    );
    return;
  }

  const keyHash = hashKey(API_KEY);
  const existing = db
    .prepare("SELECT id FROM api_keys WHERE name = ?")
    .get("env");

  if (existing) {
    db.prepare("UPDATE api_keys SET key_hash = ? WHERE name = ?").run(
      keyHash,
      "env"
    );
  } else {
    db.prepare("INSERT INTO api_keys (name, key_hash) VALUES (?, ?)").run(
      "env",
      keyHash
    );
  }
}

syncEnvApiKey();

function extractApiKey(req) {
  const headerKey = req.headers["x-api-key"];
  if (typeof headerKey === "string" && headerKey.trim()) {
    return headerKey.trim();
  }

  const auth = req.headers.authorization;
  if (typeof auth === "string" && auth.toLowerCase().startsWith("bearer ")) {
    return auth.slice(7).trim();
  }

  return "";
}

function requireApiKey(req, res, next) {
  const provided = extractApiKey(req);
  if (!provided) {
    return res.status(401).json({
      error: "Missing API key. Send header x-api-key: <API_KEY>",
    });
  }

  const row = db
    .prepare("SELECT id, name FROM api_keys WHERE key_hash = ?")
    .get(hashKey(provided));

  if (!row) {
    return res.status(401).json({ error: "Invalid API key" });
  }

  req.apiKeyName = row.name;
  return next();
}

function insertJob({ id, type, handle, slideCount }) {
  db.prepare(
    `INSERT INTO jobs (id, type, status, handle, slide_count)
     VALUES (?, ?, 'running', ?, ?)`
  ).run(id, type, handle || null, slideCount || 0);
}

function finishJob(id, { status, result, error }) {
  db.prepare(
    `UPDATE jobs
     SET status = ?, result_json = ?, error = ?, finished_at = datetime('now')
     WHERE id = ?`
  ).run(
    status,
    result ? JSON.stringify(result) : null,
    error || null,
    id
  );
}

let bundleLocationPromise = null;

async function getBundle() {
  if (!bundleLocationPromise) {
    console.log("Bundling Remotion project...");
    bundleLocationPromise = bundle({
      entryPoint: ENTRY_POINT,
      webpackOverride: (config) => config,
    })
      .then((location) => {
        console.log("Bundle ready:", location);
        return location;
      })
      .catch((err) => {
        bundleLocationPromise = null;
        throw err;
      });
  }
  return bundleLocationPromise;
}

function getCompositionId(slide) {
  return COMPOSITION_BY_TYPE[slide?.type] || "SlidePoint";
}

function buildSlideInputProps(slide, handle, animate = false) {
  return {
    type: slide.type,
    heading: slide.heading || "",
    body: slide.body || "",
    chartData: slide.chartData || [],
    slideNumber: slide.slideNumber,
    handle: handle || "",
    animate,
  };
}

function publicUrl(jobId, filename) {
  return `${PUBLIC_BASE_URL.replace(/\/$/, "")}/output/${jobId}/${filename}`;
}

function ensureJobDir(jobId) {
  const dir = path.join(OUTPUT_DIR, jobId);
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

function cleanupOldOutputs() {
  const now = Date.now();
  let removed = 0;

  if (!fs.existsSync(OUTPUT_DIR)) return;

  for (const entry of fs.readdirSync(OUTPUT_DIR, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue;
    const dirPath = path.join(OUTPUT_DIR, entry.name);
    try {
      const stat = fs.statSync(dirPath);
      if (now - stat.mtimeMs > CLEANUP_AGE_MS) {
        fs.rmSync(dirPath, { recursive: true, force: true });
        removed += 1;
      }
    } catch {
      // ignore
    }
  }

  if (removed > 0) {
    console.log(`Cleanup: removed ${removed} expired job folder(s)`);
  }
}

const app = express();
app.use(cors());
app.use(express.json({ limit: "10mb" }));
app.use("/output", express.static(OUTPUT_DIR));
app.use(express.static(path.join(__dirname, "public")));

app.get("/health", (_req, res) => {
  res.json({ ok: true, service: "remotion-render-server" });
});

app.get("/api/docs.json", (_req, res) => {
  res.json({
    baseUrl: PUBLIC_BASE_URL.replace(/\/$/, ""),
    auth: {
      header: "x-api-key",
      env: "API_KEY",
      alsoAccepted: "Authorization: Bearer <API_KEY>",
    },
    endpoints: [
      {
        method: "POST",
        path: "/render/carousel",
        description: "Render each slide to PNG 1080x1080",
        body: {
          slides: "array (required)",
          theme: "string (optional)",
          handle: "string (optional)",
        },
        response: { urls: "string[]", jobId: "uuid" },
      },
      {
        method: "POST",
        path: "/render/video",
        description:
          "Render slides to a silent 9:16 MP4 (RemotionShort 1080x1920)",
        body: {
          slides: "array (required)",
          data: "any (optional)",
          theme: "string (optional)",
          handle: "string (optional)",
          durationPerSlide:
            "number frames per scene (optional override; default dynamic from text)",
        },
        response: { url: "string", jobId: "uuid" },
      },
      {
        method: "POST",
        path: "/render/rachel-motion",
        description: "Rachel shop: render a RachelMotion scene spec (silent 1080x1920 MP4) from local files to a local outputPath",
        body: { props: "object (beats, palette, brand, captions)", files: "{photos:{id:path}, clip?:path}", outputPath: "absolute .mp4 path" },
        response: { ok: "boolean", frames: "number", renderMs: "number", outputPath: "string" },
      },
      {
        method: "GET",
        path: "/health",
        description: "Health check (no auth)",
        auth: false,
      },
    ],
  });
});

app.post("/render/carousel", requireApiKey, async (req, res) => {
  const jobId = uuidv4();
  
  try {
    const { slides, theme, handle } = req.body || {};

    if (!Array.isArray(slides) || slides.length === 0) {
      return res.status(400).json({
        error: "Request body must include a non-empty slides array",
        jobId,
      });
    }

    insertJob({
      id: jobId,
      type: "carousel",
      handle,
      slideCount: slides.length,
    });

    const jobDir = ensureJobDir(jobId);
    const serveUrl = RENDER_ENGINE === "lambda" ? null : await getBundle();
    const urls = [];

    for (let i = 0; i < slides.length; i++) {
      const slide = slides[i];
      const compositionId = getCompositionId(slide);
      const inputProps = buildSlideInputProps(slide, handle, false);
      void theme;

      const filename = `slide-${slide.slideNumber ?? i + 1}.png`;
      const output = path.join(jobDir, filename);

      if (RENDER_ENGINE === "lambda") {
        await lambdaRenderStill({
          composition: compositionId,
          inputProps,
          frame: STILL_FRAME,
          outputPath: output,
        });
      } else {
        const composition = await selectComposition({
          serveUrl,
          id: compositionId,
          inputProps,
        });

        await renderStillAsync({
          composition,
          serveUrl,
          output,
          inputProps,
          frame: STILL_FRAME,
          imageFormat: "png",
        });
      }

      urls.push(publicUrl(jobId, filename));
    }

    const result = { urls, jobId };
    finishJob(jobId, { status: "success", result });
    return res.json(result);
  } catch (err) {
    console.error(`[${jobId}] carousel render failed:`, err);
    finishJob(jobId, {
      status: "error",
      error: err.message || "Carousel render failed",
    });
    return res.status(500).json({
      error: err.message || "Carousel render failed",
      jobId,
    });
  }
});

app.post("/render/video", requireApiKey, async (req, res) => {
  const jobId = uuidv4();

  try {
    const {
      slides,
      data,
      theme,
      handle,
      durationPerSlide,
      language,
      voiceover = false,
      bgm = true,
      assets = {},
      voiceEnvelopes = [],
      captions = [],
      brandName = "",
      accentColor = "#ff6b4a",
      backgroundColor = "#161616",
      styleSeed = 0,
    } = req.body || {};

    if (!Array.isArray(slides) || slides.length === 0) {
      return res.status(400).json({
        error: "Request body must include a non-empty slides array",
        jobId,
      });
    }

    // Reject >45s instead of silently trimming copy. Keep timing in sync with
    // RemotionShort.jsx; transitions overlap by 12 frames. Lambda needs every
    // supplied image/audio asset to be reachable over public HTTPS.
    const validHttps = (v) => typeof v === "string" && /^https:\/\/[^\s/]+\//i.test(v);
    const cleanPhoto = (p) => p && validHttps(p.url) ? {
      url: p.url, caption: String(p.caption || "").slice(0, 120), price: String(p.price || "").slice(0, 60),
    } : null;
    const cleanNamed = (p) => p && validHttps(p.url) ? {
      url: p.url, name: String(p.name || "").slice(0, 100), note: String(p.note || "").slice(0, 220),
    } : null;
    const cleanAssets = {
      logoUrl: validHttps(assets?.logoUrl) ? assets.logoUrl : "",
      mascotUrl: validHttps(assets?.mascotUrl) ? assets.mascotUrl : "",
      clipUrl: /^https:\/\/rachel\.pethalvoid\.com\/assets\/pkg-[\w.-]+-ai-video\.mp4$/i.test(String(assets?.clipUrl || "")) ? assets.clipUrl : "",
      mediaLibrary: (Array.isArray(assets?.mediaLibrary) ? assets.mediaLibrary : []).map(cleanNamed).filter(Boolean).slice(0, 8),
      productPhotos: (Array.isArray(assets?.productPhotos) ? assets.productPhotos : []).map(cleanPhoto).filter(Boolean).slice(0, 12),
    };
    const cleanSlides = slides.map((s) => ({ ...s, product: cleanPhoto(s?.product),
      asset: cleanNamed(s?.asset), heroAsset: cleanNamed(s?.heroAsset) }));
    const durationFrames = (s) => {
      if (Number(s?.durationFrames) > 0) return Math.max(20, Math.round(Number(s.durationFrames)));
      if (durationPerSlide != null && Number(durationPerSlide) > 0) return Math.max(20, Math.round(Number(durationPerSlide)));
      const len = String(s?.heading || "").length + String(s?.body || "").length +
        (Array.isArray(s?.chartData) ? s.chartData.map((d) => `${d.label ?? ""}${d.value ?? ""}`).join(" ").length : 0);
      let sec = 2.4 + Math.min(3.2, len / 55);
      if (s?.type === "hook") sec = Math.max(2.6, Math.min(sec, 4.2));
      else if (s?.type === "data" && Array.isArray(s?.chartData) && s.chartData.length) sec = Math.max(3.2, Math.min(5.2, 2.8 + s.chartData.length * 0.55));
      else if (s?.type === "cta") sec = Math.max(2.8, Math.min(sec, 4.2));
      else sec = Math.max(2.4, Math.min(sec, 5));
      return Math.round(sec * 30);
    };
    const frames = cleanSlides.reduce((sum, s) => sum + durationFrames(s), 0) - (cleanSlides.length - 1) * 12;
    if (frames > 1350) return res.status(400).json({ error: `Video exceeds 45 seconds (${(frames / 30).toFixed(1)}s). Shorten slides or durationPerSlide.`, jobId });

    void theme;
    void data;

    insertJob({
      id: jobId,
      type: "video",
      handle,
      slideCount: slides.length,
    });

    const jobDir = ensureJobDir(jobId);
    const serveUrl = RENDER_ENGINE === "lambda" ? null : await getBundle();

    const wantVo =
      voiceover === true ||
      voiceover === "true" ||
      voiceover === 1 ||
      voiceover === "1";
    const wantBgm = !(bgm === false || bgm === "false" || bgm === 0 || bgm === "0");
    if (RENDER_ENGINE === "lambda" && wantVo) {
      throw new Error(
        "voiceover=true is not supported on the Lambda render engine yet: voiceover audio files are served from localhost, which Lambda cannot reach. Render without voiceover, or set RENDER_ENGINE=local."
      );
    }
    let sceneAudio = null;
    try {
      sceneAudio = await buildSceneVoiceovers({
        slides,
        language: language || "indonesia",
        jobDir,
        publicBaseUrl: `http://127.0.0.1:${PORT}`,
        jobId,
        fps: 30,
        enabled: wantVo,
      });
    } catch (voErr) {
      console.error(`[${jobId}] voiceover failed, continuing silent:`, voErr);
      sceneAudio = null;
    }
    const finalFrames = cleanSlides.reduce((sum, s, i) =>
      sum + Math.max(durationFrames(s), Number(sceneAudio?.[i]?.durationInFrames) || 0), 0
    ) - (cleanSlides.length - 1) * 12;
    if (finalFrames > 1350) {
      throw new Error(`Video exceeds 45 seconds after voiceover (${(finalFrames / 30).toFixed(1)}s). Shorten slides or voiceover.`);
    }

    const inputProps = {
      slides: cleanSlides,
      handle: handle || "",
      brandName: String(brandName || "").slice(0, 80),
      assets: cleanAssets,
      voiceEnvelopes: (Array.isArray(voiceEnvelopes) ? voiceEnvelopes : []).slice(0, cleanSlides.length).map(e =>
        (Array.isArray(e) ? e : []).slice(0, 450).map(v => Math.max(0, Math.min(1, Number(v) || 0)))),
      captions: Array.isArray(captions) ? captions.filter(c => c && typeof c.text === "string" && Number.isFinite(Number(c.startFrame)) && Number.isFinite(Number(c.endFrame))).map(c => ({ text: c.text.slice(0, 150), startFrame: Math.max(0, Number(c.startFrame)), endFrame: Math.min(finalFrames, Number(c.endFrame)) })).slice(0, 40) : [],
      data: data || null,
      sceneAudio: sceneAudio || undefined,
      bgm: wantBgm,
      accentColor: /^#[0-9a-fA-F]{6}$/.test(String(accentColor)) ? String(accentColor) : "#ff6b4a",
      backgroundColor: /^#[0-9a-fA-F]{6}$/.test(String(backgroundColor)) ? String(backgroundColor) : "#161616",
      styleSeed: Number.isInteger(Number(styleSeed)) ? Math.abs(Number(styleSeed)) % 100000 : 0,
    };

    // Optional override: fixed frames per scene. Omit for dynamic duration.
    if (durationPerSlide != null && Number(durationPerSlide) > 0) {
      inputProps.durationPerSlide = Number(durationPerSlide);
    }

    const filename = "video.mp4";
    const outputLocation = path.join(jobDir, filename);

    if (RENDER_ENGINE === "lambda") {
      await lambdaRenderVideo({ inputProps, outputPath: outputLocation });
    } else {
      const composition = await selectComposition({
        serveUrl,
        id: "RemotionShort",
        inputProps,
      });

      await renderMediaAsync({
        composition,
        serveUrl,
        codec: "h264",
        outputLocation,
        inputProps,
      });
    }

    const result = {
      url: publicUrl(jobId, filename),
      jobId,
      voiceover: Boolean(sceneAudio?.some((a) => a?.src)),
      bgm: wantBgm,
      elevenLabsConfigured: Boolean(getApiKey()),
    };
    finishJob(jobId, { status: "success", result });
    return res.json(result);
  } catch (err) {
    console.error(`[${jobId}] video render failed:`, err);
    finishJob(jobId, {
      status: "error",
      error: err.message || "Video render failed",
    });
    return res.status(500).json({
      error: err.message || "Video render failed",
      jobId,
    });
  }
});

// ---------------------------------------------------------------------------
// Rachel shop: RachelMotion motion-graphic shorts (additive endpoint; the
// existing /render/video, /render/carousel and their compositions are untouched).
// Input files are local paths under RACHEL_FILE_ROOTS (same host), copied into
// the job dir and served to Chromium via 127.0.0.1; the job dir is deleted after.
// ---------------------------------------------------------------------------
const RACHEL_FILE_ROOTS = (process.env.RACHEL_FILE_ROOTS || "/opt/sahira/app/data")
  .split(",").map((s) => s.trim().replace(/\/$/, "")).filter(Boolean);
const RACHEL_CONCURRENCY = Number(process.env.RACHEL_CONCURRENCY) || 2;
const RACHEL_MAX_FRAMES = 45 * 30;
function rachelUnderRoots(real) {
  return RACHEL_FILE_ROOTS.some((r) => real === r || real.startsWith(r + "/"));
}
function rachelInputPath(p, exts) {
  if (typeof p !== "string" || !path.isAbsolute(p)) return null;
  let real;
  try { real = fs.realpathSync(p); } catch { return null; }
  if (!rachelUnderRoots(real) || !exts.test(real)) return null;
  return real;
}
function rachelOutputPath(p) {
  if (typeof p !== "string" || !path.isAbsolute(p) || !/\.mp4$/i.test(p)) return null;
  let dir;
  try { dir = fs.realpathSync(path.dirname(p)); } catch { return null; }
  return rachelUnderRoots(dir) ? path.join(dir, path.basename(p)) : null;
}
let rachelQueue = Promise.resolve();
app.post("/render/rachel-motion", requireApiKey, (req, res) => {
  const jobId = uuidv4();
  const run = async () => {
    const jobDir = ensureJobDir(jobId);
    const t0 = Date.now();
    try {
      const { props, files, outputPath } = req.body || {};
      const out = rachelOutputPath(outputPath);
      if (!out) throw Object.assign(new Error("outputPath must be an .mp4 inside RACHEL_FILE_ROOTS"), { status: 400 });
      if (!props || !Array.isArray(props.beats) || props.beats.length < 1 || props.beats.length > 10) {
        throw Object.assign(new Error("props.beats must be an array of 1-10 beats"), { status: 400 });
      }
      const frames = props.beats.reduce((a, b) => a + Math.max(30, Math.round(Number(b && b.frames) || 90)), 0);
      if (frames > RACHEL_MAX_FRAMES) throw Object.assign(new Error(`video exceeds 45s (${frames} frames)`), { status: 400 });
      insertJob({ id: jobId, type: "rachel-motion", handle: (props.brand && props.brand.name) || "", slideCount: props.beats.length });
      const inDir = path.join(jobDir, "in");
      fs.mkdirSync(inDir, { recursive: true });
      const base = `http://127.0.0.1:${PORT}/output/${jobId}/in/`;
      const photos = {};
      for (const [id, p] of Object.entries((files && files.photos) || {}).slice(0, 12)) {
        const real = rachelInputPath(p, /\.(jpe?g|png|webp)$/i);
        if (!real || !/^[\w-]{1,20}$/.test(id)) throw Object.assign(new Error(`photo ${id} not allowed`), { status: 400 });
        const name = `${id}${path.extname(real).toLowerCase()}`;
        fs.copyFileSync(real, path.join(inDir, name));
        photos[id] = base + name;
      }
      let clip = null;
      if (files && files.clip) {
        const real = rachelInputPath(files.clip, /\.mp4$/i);
        if (!real) throw Object.assign(new Error("clip not allowed"), { status: 400 });
        fs.copyFileSync(real, path.join(inDir, "clip.mp4"));
        clip = base + "clip.mp4";
      }
      const inputProps = { ...props, assets: { clipFrames: Number(props.assets && props.assets.clipFrames) || null, photos, clip } };
      const serveUrl = await getBundle();
      const composition = await selectComposition({ serveUrl, id: "RachelMotion", inputProps });
      const tmpOut = path.join(jobDir, "visual.mp4");
      await renderMediaAsync({
        composition, serveUrl, codec: "h264", outputLocation: tmpOut, inputProps, muted: true,
        concurrency: RACHEL_CONCURRENCY, x264Preset: "veryfast", crf: 20, imageFormat: "jpeg", jpegQuality: 92,
        timeoutInMilliseconds: 90000,
      });
      fs.copyFileSync(tmpOut, out);
      const result = { ok: true, jobId, frames: composition.durationInFrames, renderMs: Date.now() - t0, outputPath: out };
      finishJob(jobId, { status: "success", result });
      res.json(result);
    } catch (err) {
      console.error(`[${jobId}] rachel-motion render failed:`, err);
      try { finishJob(jobId, { status: "error", error: err.message || "render failed" }); } catch {}
      res.status(err.status || 500).json({ ok: false, error: err.message || "render failed", jobId });
    } finally {
      fs.rmSync(jobDir, { recursive: true, force: true });
    }
  };
  rachelQueue = rachelQueue.then(run, run);
});

cleanupOldOutputs();
setInterval(cleanupOldOutputs, 15 * 60 * 1000);

app.listen(PORT, async () => {
  console.log(`Remotion render server listening on port ${PORT}`);
  console.log(`PUBLIC_BASE_URL=${PUBLIC_BASE_URL}`);
  console.log(`API auth: ${API_KEY ? "enabled (API_KEY)" : "DISABLED"}`);
  try {
    await getBundle();
  } catch (err) {
    console.error("Initial bundle failed:", err);
  }
});
