import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The screens are served by the match server (same origin as /api and /assets). In development the Vite server proxies
// those two paths to a running match server (scripts/dev.mjs starts one and passes its port).
const server = `http://127.0.0.1:${process.env.IGNARIS_PORT || 8765}`;

export default defineConfig({
  root: 'src',
  base: '/',
  plugins: [react()],
  define: {
    __BUILD__: JSON.stringify((process.env.GITHUB_SHA || 'dev').slice(0, 7)),
    __ONLINE_URL__: JSON.stringify(process.env.IGNARIS_ONLINE_URL || ''),      // the online server the app connects to by default
  },
  // the match server serves card art under /assets, so the app's own bundle goes elsewhere
  build: { outDir: '../dist', emptyOutDir: true, assetsDir: 'ui-bundle', chunkSizeWarningLimit: 2000 },
  server: { port: 5174, strictPort: true, proxy: { '/api': server, '/assets': server } },
});
