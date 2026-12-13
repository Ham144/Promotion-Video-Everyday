// Renders SETTLED stills (25 frames after each shot start, as planned by rules.shotPlan) for collision/clipping QC.
// usage: node collide.js <dir-with-props> <outdir>
const path = require("path"); const fs = require("fs");
const { bundle } = require("@remotion/bundler");
const { renderStill, selectComposition } = require("@remotion/renderer");
(async () => {
  const dir = process.argv[2], out = process.argv[3];
  fs.mkdirSync(out, { recursive: true });
  const entry = process.env.RACHEL_ENTRY || [path.join(__dirname, "..", "src/index.jsx"), path.join(__dirname, "..", "..", "index.jsx")].find((p) => fs.existsSync(p));
  const serveUrl = await bundle({ entryPoint: entry });
  for (const f of fs.readdirSync(dir).filter((x) => /^props_.*\.json$/.test(x)).sort()) {
    const props = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
    const comp = await selectComposition({ serveUrl, id: "RachelMotion", inputProps: props });
    let from = 0;
    for (let i = 0; i < props.beats.length; i++) {
      const b = props.beats[i];
      const pts = [0, ...(b.cuts || [])].map((c) => Math.min(b.frames - 6, c + 26));
      for (const p of pts) {
        await renderStill({ composition: comp, serveUrl, output: path.join(out, `${f.replace(".json", "")}__b${i}__${String(p).padStart(3, "0")}.png`), frame: from + p, inputProps: props, scale: 0.5 });
      }
      from += b.frames;
    }
    console.log("done", f);
  }
})().catch((e) => { console.error(e); process.exit(1); });
