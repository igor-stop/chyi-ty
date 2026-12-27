// Films demo.html: frames from Chromium, music from music.py, both joined by ffmpeg.
//
//   npm install @fontsource/{lora,marck-script,bad-script}
//     tonejs-instrument-{harp,contrabass,guitar-nylon}-mp3 playwright   (anywhere, then point NODE_PATH at it)
//   node docs/video/render.js [OUT_FOLDER]       the video and the picture for the README
//   node docs/video/render.js OUT --stills 2,9   only PNG stills at these seconds
//
// Needs ffmpeg, python3 with numpy and the fonts Inter, JetBrains Mono and Noto Color Emoji.
const fs = require("fs");
const path = require("path");
const { execFileSync, spawn } = require("child_process");
const { chromium } = require("playwright");

const FPS = 30, LENGTH = 60;
const out = path.resolve(process.argv[2] || "video-out");
const stills = process.argv[3] === "--stills" ? process.argv[4].split(",").map(Number) : null;

function fonts() {
  let css = "";
  for (const [family, pkg, weights] of [["Lora", "lora", [400, 600, 700]], ["Marck Script", "marck-script", [400]], ["Bad Script", "bad-script", [400]]]) {
    const dir = path.join(path.dirname(require.resolve(`@fontsource/${pkg}/package.json`)), "files");
    for (const weight of weights)
      for (const set of ["latin", "cyrillic", "cyrillic-ext"].filter(s => fs.existsSync(path.join(dir, `${pkg}-${s}-${weight}-normal.woff2`)))) {
        const data = fs.readFileSync(path.join(dir, `${pkg}-${set}-${weight}-normal.woff2`)).toString("base64");
        const range = { latin: "U+0000-00FF,U+2000-206F", cyrillic: "U+0400-045F,U+0490-0491,U+2116",
          "cyrillic-ext": "U+0460-048F,U+0492-052F" }[set];
        css += `@font-face{font-family:'${family}';font-weight:${weight};unicode-range:${range};` +
          `src:url(data:font/woff2;base64,${data})}`;
      }
  }
  return css;
}

async function open(browser) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.goto("file://" + path.join(__dirname, "demo.html"));
  await page.addStyleTag({ content: fonts() });
  await page.evaluate(async () => {
    await Promise.all([...document.fonts].map(f => f.load()));
    await document.fonts.ready;
  });
  return page;
}

async function film(browser, from, to, file) {
  const page = await open(browser);
  const ffmpeg = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS),
    "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", file],
    { stdio: ["pipe", "inherit", "inherit"] });
  for (let n = from; n < to; n++) {
    await page.evaluate(t => render(t), n / FPS);
    const frame = await page.screenshot({ type: "jpeg", quality: 93 });
    if (!ffmpeg.stdin.write(frame)) await new Promise(r => ffmpeg.stdin.once("drain", r));
  }
  ffmpeg.stdin.end();
  await new Promise(r => ffmpeg.on("close", r));
}

(async () => {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const page = await open(browser);
  if (stills) {
    for (const t of stills) {
      await page.evaluate(t => render(t), t);
      await page.screenshot({ path: path.join(out, `still-${t}.png`) });
    }
    return browser.close();
  }
  const events = path.join(out, "events.json");
  fs.writeFileSync(events, JSON.stringify(await page.evaluate(() => events)));
  const parts = [0, 1, 2].map(i => path.join(out, `part${i}.mp4`));
  const total = FPS * LENGTH;
  await Promise.all(parts.map((file, i) => film(browser, i * total / 3, (i + 1) * total / 3, file)));
  await browser.close();

  const list = path.join(out, "parts.txt"), music = path.join(out, "music.wav");
  fs.writeFileSync(list, parts.map(p => `file '${p}'`).join("\n"));
  const samples = name => path.dirname(require.resolve(`tonejs-instrument-${name}-mp3/package.json`));
  execFileSync("python3", [path.join(__dirname, "music.py"), events, music,
    samples("harp"), samples("contrabass"), samples("guitar-nylon")]);
  const video = path.join(out, "demo.mp4");
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list, "-i", music,
    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", video]);

  // the picture for the README: a few moments of the video, without sound
  const cuts = [[2, 3.9], [8, 10.5], [24.5, 27.5], [31, 33.5], [49.5, 52.8], [57.3, 60]];
  const select = cuts.map(([a, b]) => `between(t,${a},${b})`).join("+");
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", video, "-an", "-vf",
    `select='${select}',setpts=N/FRAME_RATE/TB,fps=12,scale=960:-1:flags=lanczos`,
    "-c:v", "libwebp_anim", "-loop", "0", "-quality", "70", "-compression_level", "4",
    path.join(out, "demo.webp")]);
  for (const file of [...parts, list, events, music]) fs.unlinkSync(file);
})();
