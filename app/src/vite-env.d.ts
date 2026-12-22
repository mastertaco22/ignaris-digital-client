/// <reference types="vite/client" />
declare const __BUILD__: string;
interface Window { ignarisDesktop?: { isDesktop: boolean; version(): Promise<string>; toggleFullscreen(): Promise<void>; quit(): Promise<void> } }
