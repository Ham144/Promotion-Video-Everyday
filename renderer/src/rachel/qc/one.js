const path = require("path");
const { bundle } = require("@remotion/bundler");
const { renderStill, selectComposition } = require("@remotion/renderer");
(async () => {
  const props = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
  const serveUrl = await bundle({ entryPoint: "/workspace/rdev/src/index.jsx" });
  const comp = await selectComposition({ serveUrl, id: "RachelMotion", inputProps: props });
  for (const f of process.argv.slice(4).map(Number)) await renderStill({ composition: comp, serveUrl, output: `${process.argv[3]}_${f}.png`, frame: f, inputProps: props, scale: 0.5 });
})();
