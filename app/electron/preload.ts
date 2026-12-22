import { contextBridge, ipcRenderer } from 'electron';

contextBridge.exposeInMainWorld('ignarisDesktop', {
  isDesktop: true,
  version: () => ipcRenderer.invoke('app:version'),
  toggleFullscreen: () => ipcRenderer.invoke('app:fullscreen'),
  quit: () => ipcRenderer.invoke('app:quit'),
  // hosting a game for a friend: a second match server on this PC, reachable through a free Cloudflare tunnel
  host: {
    start: () => ipcRenderer.invoke('host:start'),
    status: () => ipcRenderer.invoke('host:status'),
    stop: () => ipcRenderer.invoke('host:stop'),
  },
});
