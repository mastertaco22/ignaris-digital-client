// Bundles Card Studio's renderer (src/render, src/model, src/platform) into studio-render.js for render_cards.py.
// Usage: node tools/studio_sync/build-renderer.mjs <path to Card Studio checkout>
import { build } from 'esbuild';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = dirname(fileURLToPath(import.meta.url));
const studio = resolve(process.argv[2] || resolve(here, '../../../affinity-card-automator'), 'src');
await build({
  entryPoints: [resolve(here, 'render-entry.ts')], bundle: true, format: 'iife', target: 'chrome120',
  outfile: resolve(here, 'studio-render.js'), alias: { studio }, define: { __BUILD__: '"render"' }, logLevel: 'info',
  banner: { js: '// Generated from Ignaris Card Studio (src/render, src/model, src/platform) by build-renderer.mjs. Do not edit.' },
});
