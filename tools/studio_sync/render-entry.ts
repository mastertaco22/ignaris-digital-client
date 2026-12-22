// Card Studio's own renderer, bundled for tools/studio_sync/render_cards.py. The page defines window.studio (file reads
// through the Python side) before this runs, so the Studio code reads the project, art and fonts straight from the PC.
// Build: npx esbuild tools/studio_sync/render-entry.ts --bundle --format=iife --outfile=tools/studio_sync/studio-render.js
//        (with STUDIO_SRC pointing at Card Studio's src folder; see build-renderer.mjs)
import { normalizeProject } from 'studio/model/defaults';
import { ImageIndex } from 'studio/render/images';
import { registerFonts } from 'studio/render/fonts';
import { renderToCanvas, canvasToBytes } from 'studio/render/renderCard';
import { templateForCard } from 'studio/model/resolve';
import { autoLinkArt } from 'studio/model/art';
import { api, path } from 'studio/platform';
import type { Card, Project } from 'studio/model/types';

let project: Project, env: { project: Project; index: ImageIndex };

async function open(file: string) {
  project = normalizeProject(JSON.parse(await api.readText(file)));
  const index = new ImageIndex(path.dirname(file));
  await index.build(project);
  await registerFonts(project.assets, path.dirname(file));
  autoLinkArt(project, index);                       // as the Studio does when it opens a project
  env = { project, index };
  return project.cards.map((c: Card) => ({ id: c.id, values: c.values, sheet: c.sheet ?? '', template: !!templateForCard(project, c) }));
}

async function render(id: string) {
  const card = project.cards.find((c: Card) => c.id === id)!;
  const tpl = templateForCard(project, card);
  if (!tpl) return null;
  const c = await renderToCanvas(tpl, card, env, { scale: 1, bleed: false });
  const bytes = await canvasToBytes(c, 'image/png');
  let s = ''; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

(window as unknown as { studioRender: unknown }).studioRender = { open, render };
