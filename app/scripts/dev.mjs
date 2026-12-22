// Development: the match server from source, the Vite dev server (proxying /api and /assets to it), and Electron.
import { spawn, execSync } from 'node:child_process';
import { createServer } from 'vite';
import electronPath from 'electron';

execSync('node scripts/build-main.mjs', { stdio: 'inherit' });
const py = process.env.IGNARIS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const srv = spawn(py, ['../server/run_server.py', '0'], { stdio: ['ignore', 'pipe', 'inherit'] });
const port = await new Promise((res) => srv.stdout.on('data', (d) => { const m = /IGNARIS_PORT (\d+)/.exec(String(d)); if (m) res(m[1]); }));
process.env.IGNARIS_PORT = port;
const vite = await createServer({ configFile: 'vite.config.ts' });
await vite.listen();
const child = spawn(electronPath, ['.'], { stdio: 'inherit', env: { ...process.env, IGNARIS_DEV_PORT: port, VITE_DEV_SERVER_URL: 'http://localhost:5174/' } });
child.on('exit', () => { vite.close(); srv.kill(); process.exit(0); });
