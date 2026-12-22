import { contextBridge, ipcRenderer } from 'electron';

contextBridge.exposeInMainWorld('ignarisDesktop', {
  isDesktop: true,
  version: () => ipcRenderer.invoke('app:version'),
  toggleFullscreen: () => ipcRenderer.invoke('app:fullscreen'),
  quit: () => ipcRenderer.invoke('app:quit'),
});
