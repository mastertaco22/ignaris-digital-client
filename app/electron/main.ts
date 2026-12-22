// Ignaris Digital: the desktop window. It starts the match server (the Ignaris rules engine, bundled as its own program)
// in the background and shows the app's screens, which the server serves on 127.0.0.1.
import { app, BrowserWindow, ipcMain, shell, dialog } from 'electron';
import { spawn, type ChildProcess } from 'node:child_process';
import * as path from 'node:path';

const isDev = !!process.env.VITE_DEV_SERVER_URL;
let win: BrowserWindow | null = null;
let server: ChildProcess | null = null;

const SPLASH = `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><body style="margin:0;height:100vh;display:grid;place-items:center;
  background:radial-gradient(circle at 50% 45%,#0b4a5e,#000 70%);color:#8fe3ff;font:600 15px/1.4 'Segoe UI',sans-serif;letter-spacing:.2em;text-transform:uppercase">
  <div style="text-align:center"><div style="font-size:42px;letter-spacing:.12em;color:#d9f7ff;text-shadow:0 0 24px #8fe3ff">IGNARIS</div>Summoning…</div></body></html>`)}`;

function startServer(): Promise<number> {
  if (process.env.IGNARIS_DEV_PORT) return Promise.resolve(Number(process.env.IGNARIS_DEV_PORT));   // npm run dev started one
  return new Promise((resolve, reject) => {
    let cmd: string, args: string[];
    const env: NodeJS.ProcessEnv = { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' };
    if (app.isPackaged) {
      const dir = path.join(process.resourcesPath, 'server');
      cmd = path.join(dir, process.platform === 'win32' ? 'ignaris-server.exe' : 'ignaris-server'); args = ['0'];
      env.IGNARIS_UI = path.join(process.resourcesPath, 'ui');
      env.IGNARIS_ASSETS = path.join(process.resourcesPath, 'assets');
    } else {
      cmd = process.env.IGNARIS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
      args = [path.join(app.getAppPath(), '..', 'server', 'run_server.py'), '0'];
    }
    let err = '';
    const p = spawn(cmd, args, { windowsHide: true, env, stdio: ['ignore', 'pipe', 'pipe'] });
    const timer = setTimeout(() => reject(new Error('The game server did not start within 90 seconds.\n' + err.slice(-800))), 90000);
    p.on('error', (e) => { clearTimeout(timer); reject(e); });
    p.stderr?.on('data', (d) => { err = (err + String(d)).slice(-8000); });
    p.stdout?.on('data', (d) => {
      const m = /IGNARIS_PORT (\d+)/.exec(String(d));
      if (m) { clearTimeout(timer); server = p; resolve(Number(m[1])); }
    });
    p.on('exit', (code) => {
      clearTimeout(timer);
      if (server === p && !quitting) dialog.showErrorBox('Ignaris Digital', `The game server stopped (code ${code}).\n\n${err.slice(-1500)}`);
      if (server !== p) reject(new Error(`The game server stopped (code ${code}).\n${err.slice(-800)}`));
    });
  });
}

let quitting = false;

async function createWindow() {
  win = new BrowserWindow({
    width: 1600, height: 900, minWidth: 1180, minHeight: 680, backgroundColor: '#000000', title: 'Ignaris Digital', show: false,
    autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false },
  });
  win.removeMenu();
  win.once('ready-to-show', () => { win?.maximize(); win?.show(); });
  await win.loadURL(SPLASH);
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  try {
    const port = await startServer();
    await win.loadURL(isDev ? process.env.VITE_DEV_SERVER_URL! : `http://127.0.0.1:${port}/`);
  } catch (e) {
    dialog.showErrorBox('Ignaris Digital', `Could not start the game.\n\n${(e as Error).message}`);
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

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(createWindow);
  app.on('before-quit', () => { quitting = true; server?.kill(); });
  app.on('window-all-closed', () => app.quit());
}
