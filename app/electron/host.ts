// Hosting a game for a friend (the share-code mode). Your PC runs the match on a second match server, online-only and
// reachable only from this PC (127.0.0.1). Cloudflare's free Quick Tunnel (cloudflared, shipped with the app) gives it a
// temporary https address; its random name (fancy-moon-river-cat) is the code your friend types in. No account, no router setup.
import { app, ipcMain } from 'electron';
import { spawn, type ChildProcess } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';

type Spawn = (env: NodeJS.ProcessEnv, onExit?: (code: number | null, err: string) => void) => Promise<{ port: number; proc: ChildProcess }>;
interface Hosting { port: number; local: string; url: string | null; code: string | null; server: ChildProcess; tunnel: ChildProcess | null; error: string | null }
let hosting: Hosting | null = null;
let starting: Promise<Hosting> | null = null;

function cloudflared() {
  if (process.env.IGNARIS_TUNNEL_CMD) return process.env.IGNARIS_TUNNEL_CMD;                 // tests: a stand-in tunnel
  const exe = process.platform === 'win32' ? 'cloudflared.exe' : 'cloudflared';
  if (app.isPackaged) return path.join(process.resourcesPath, 'cloudflared', exe);
  const local = path.join(app.getAppPath(), 'build', 'cloudflared', exe);
  return fs.existsSync(local) ? local : 'cloudflared';                                         // from source: the build folder, or PATH
}

/** Open a Quick Tunnel to the host server. Resolves with its https address once Cloudflare has registered it. */
function openTunnel(port: number): Promise<{ url: string; proc: ChildProcess }> {
  return new Promise((resolve, reject) => {
    const p = spawn(cloudflared(), ['tunnel', '--no-autoupdate', '--url', `http://127.0.0.1:${port}`], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
    let out = '', url: string | null = null, done = false;
    const finish = (u: string) => { if (!done) { done = true; clearTimeout(timer); resolve({ url: u, proc: p }); } };
    const timer = setTimeout(() => {
      if (url) return finish(url);                    // the address is known; the connection should follow shortly
      done = true; p.kill(); reject(new Error("Couldn't open a connection through Cloudflare within 40 seconds. Check your internet connection and try again."));
    }, 40000);
    const read = (d: Buffer) => {
      out = (out + String(d)).slice(-6000);
      const m = /https:\/\/([a-z0-9-]+)\.trycloudflare\.com/.exec(out);
      if (m && !url) { url = m[0]; setTimeout(() => url && finish(url), 8000); }      // in case the "registered" line is missed
      if (url && /Registered tunnel connection|Connection [0-9a-f-]+ registered/i.test(out)) finish(url);
    };
    p.stdout?.on('data', read); p.stderr?.on('data', read);
    p.on('error', (e) => { if (!done) { done = true; clearTimeout(timer); reject(new Error(`The connection helper (cloudflared) could not start: ${e.message}`)); } });
    p.on('exit', (code) => {
      if (!done) {
        done = true; clearTimeout(timer);
        reject(new Error(/quick Tunnel|no such host|dial tcp|timeout/i.test(out)
          ? "Couldn't reach Cloudflare to open your game. Check your internet connection; a firewall or antivirus may be blocking cloudflared."
          : `The connection helper stopped (code ${code}). ${out.trim().split('\n').slice(-1)[0] || ''}`));
      }
      else if (hosting && hosting.tunnel === p) { hosting.error = 'The connection to Cloudflare closed. Click Host again for a new code.'; hosting.url = hosting.code = null; }
    });
  });
}

async function startHosting(spawnServer: Spawn): Promise<Hosting> {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'ignaris-host-'));
  const { port, proc } = await spawnServer({ IGNARIS_PUBLIC: '1', IGNARIS_BIND: '127.0.0.1', IGNARIS_FRIEND_HOST: '1', IGNARIS_ONLINE_DATA: data, PORT: '0' },
    () => { if (hosting?.server === proc) hosting.error = 'The hosted game stopped. Click Host again.'; });
  const h: Hosting = { port, local: `http://127.0.0.1:${port}`, url: null, code: null, server: proc, tunnel: null, error: null };
  hosting = h;
  try {
    const t = await openTunnel(port);
    h.tunnel = t.proc; h.url = t.url; h.code = /https:\/\/([a-z0-9-]+)\./.exec(t.url)![1];
  } catch (e) { stopHosting(); throw e; }
  return h;
}

export function stopHosting() {
  if (!hosting) return;
  hosting.tunnel?.kill(); hosting.server.kill(); hosting = null;
}

const info = (h: Hosting | null) => (h ? { local: h.local, url: h.url, code: h.code, error: h.error } : null);

export function registerHosting(spawnServer: Spawn) {
  ipcMain.handle('host:start', async () => {
    if (hosting && hosting.code && !hosting.error) return info(hosting);
    if (hosting) stopHosting();
    if (!starting) starting = startHosting(spawnServer).finally(() => { starting = null; });
    return info(await starting);
  });
  ipcMain.handle('host:status', () => info(hosting));
  ipcMain.handle('host:stop', () => { stopHosting(); return null; });
}
