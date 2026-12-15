// Renders the graphics overlay as a transparent ProRes 4444 video.
// Usage: node render.mjs --props props.json --public <dir> --out overlay.mov [--scale 0.5] [--browser /path/to/chrome]
import path from 'node:path';
import os from 'node:os';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {bundle} from '@remotion/bundler';
import {renderMedia, selectComposition, ensureBrowser} from '@remotion/renderer';

const here = path.dirname(fileURLToPath(import.meta.url));
const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, arr) => (a.startsWith('--') ? [...acc, [a.slice(2), arr[i + 1]]] : acc), [])
);
const props = JSON.parse(fs.readFileSync(args.props, 'utf8'));
const scale = parseFloat(args.scale || '1');

// Prefer an explicit browser, then a preinstalled headless shell, else let Remotion download its own once.
let browserExecutable = args.browser || process.env.STUDIO_CHROME || null;
for (const p of ['/opt/pw-browsers/chromium_headless_shell', '/opt/pw-browsers/chromium']) {
  if (!browserExecutable && fs.existsSync(p)) browserExecutable = p;
}
if (!browserExecutable) await ensureBrowser();

const t0 = Date.now();
const serveUrl = await bundle({entryPoint: path.join(here, 'src/index.ts'), publicDir: args.public});
const composition = await selectComposition({serveUrl, id: 'Overlay', inputProps: props, browserExecutable});
let last = -1;
await renderMedia({
  composition,
  serveUrl,
  inputProps: props,
  codec: 'prores',
  proResProfile: '4444',
  imageFormat: 'png',
  pixelFormat: 'yuva444p10le',
  outputLocation: args.out,
  scale,
  browserExecutable,
  concurrency: Math.max(1, Math.min(os.cpus().length, 8)),
  chromiumOptions: {gl: 'swiftshader'},
  overwrite: true,
  onProgress: ({progress}) => {
    const pct = Math.floor(progress * 10) * 10;
    if (pct !== last) {
      last = pct;
      process.stdout.write(`  graphics ${pct}%\n`);
    }
  },
});
console.log(`  overlay rendered in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
