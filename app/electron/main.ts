// Ignaris TCG Digital: the desktop window. It starts the match server (the Ignaris rules engine, bundled as its own program)
// in the background and shows the app's screens, which the server serves on 127.0.0.1.
import { app, BrowserWindow, ipcMain, shell, dialog } from 'electron';
import { spawn, type ChildProcess } from 'node:child_process';
import * as path from 'node:path';
import * as fs from 'node:fs';
import { registerHosting, stopHosting } from './host';

const isDev = !!process.env.VITE_DEV_SERVER_URL;
let win: BrowserWindow | null = null;
let server: ChildProcess | null = null;

/** The window shown while the match server starts: just the Ignaris logo. */
function splash(): string {
  let logo = '';
  try {
    const f = app.isPackaged ? path.join(process.resourcesPath, 'assets', 'brand', 'logos', 'ignaris.webp')
      : path.join(app.getAppPath(), '..', 'assets', 'brand', 'logos', 'ignaris.webp');
    logo = 'data:image/webp;base64,' + fs.readFileSync(f).toString('base64');
  } catch { /* no logo file: a plain black window */ }
  return `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><head><style>
    @keyframes in { from { opacity: 0; transform: scale(.94); } } @keyframes glow { 50% { filter: drop-shadow(0 0 34px rgba(143,227,255,.55)); } }
    </style></head><body style="margin:0;height:100vh;display:grid;place-items:center;background:#000;overflow:hidden">
    ${logo ? `<img src="${logo}" alt="Ignaris" style="width:min(440px,46vw);animation:in .6s ease both, glow 2.4s ease-in-out infinite;filter:drop-shadow(0 0 18px rgba(143,227,255,.3))">` : ''}
    </body></html>`)}`;
}

/** Start a match server process. It prints IGNARIS_PORT <port> when ready. extraEnv: e.g. the friend-host settings. */
export function spawnServer(extraEnv: NodeJS.ProcessEnv = {}, onExit?: (code: number | null, err: string) => void): Promise<{ port: number; proc: ChildProcess }> {
  return new Promise((resolve, reject) => {
    let cmd: string, args: string[];
    const env: NodeJS.ProcessEnv = { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8', ...extraEnv };
    if (app.isPackaged) {
      const dir = path.join(process.resourcesPath, 'server');
      cmd = path.join(dir, process.platform === 'win32' ? 'ignaris-server.exe' : 'ignaris-server'); args = ['0'];
      env.IGNARIS_UI = path.join(process.resourcesPath, 'ui');
      env.IGNARIS_ASSETS = path.join(process.resourcesPath, 'assets');
    } else {
      cmd = process.env.IGNARIS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
      args = [path.join(app.getAppPath(), '..', 'server', 'run_server.py'), '0'];
    }
    let err = '', ready = false;
    const p = spawn(cmd, args, { windowsHide: true, env, stdio: ['ignore', 'pipe', 'pipe'] });
    const timer = setTimeout(() => reject(new Error('The game server did not start within 90 seconds.\n' + err.slice(-800))), 90000);
    p.on('error', (e) => { clearTimeout(timer); reject(e); });
    p.stderr?.on('data', (d) => { err = (err + String(d)).slice(-8000); });
    p.stdout?.on('data', (d) => {
      const m = /IGNARIS_PORT (\d+)/.exec(String(d));
      if (m && !ready) { ready = true; clearTimeout(timer); resolve({ port: Number(m[1]), proc: p }); }
    });
    p.on('exit', (code) => {
      clearTimeout(timer);
      if (ready) onExit?.(code, err);
      else reject(new Error(`The game server stopped (code ${code}).\n${err.slice(-800)}`));
    });
  });
}

async function startServer(): Promise<number> {
  if (process.env.IGNARIS_DEV_PORT) return Number(process.env.IGNARIS_DEV_PORT);       // npm run dev started one
  const { port, proc } = await spawnServer({}, (code, err) => {
    if (!quitting) dialog.showErrorBox('Ignaris TCG Digital', `The game server stopped (code ${code}).\n\n${err.slice(-1500)}`);
  });
  server = proc; return port;
}

let quitting = false;

async function createWindow() {
  win = new BrowserWindow({
    width: 1600, height: 900, minWidth: 1180, minHeight: 680, backgroundColor: '#000000', title: 'Ignaris TCG Digital', show: false,
    autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false },
  });
  win.removeMenu();
  win.once('ready-to-show', () => { win?.maximize(); win?.show(); });
  await win.loadURL(splash());
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  try {
    const port = await startServer();
    await win.loadURL(isDev ? process.env.VITE_DEV_SERVER_URL! : `http://127.0.0.1:${port}/`);
  } catch (e) {
    dialog.showErrorBox('Ignaris TCG Digital', `Could not start the game.\n\n${(e as Error).message}`);
    app.quit();
  }
  win.webContents.on('before-input-event', (_e, input) => {
    if (input.type === 'keyDown' && input.key === 'F11') win?.setFullScreen(!win.isFullScreen());
    if (input.type === 'keyDown' && input.key === 'F12' && isDev) win?.webContents.toggleDevTools();
  });
}

ipcMain.handle('app:version', () => app.getVersion());
ipcMain.handle('app:fullscreen', () => win?.setFullScreen(!win.isFullScreen()));
ipcMain.handle('app:quit', () => app.quit());
registerHosting(spawnServer);

// Saved data stays in the folder the app used under its first name, 'Ignaris Digital', so nothing is lost by the rename.
app.setPath('userData', path.join(app.getPath('appData'), 'Ignaris Digital'));

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(createWindow);
  app.on('before-quit', () => { quitting = true; server?.kill(); stopHosting(); });
  app.on('window-all-closed', () => app.quit());
}
