/// <reference types="vite/client" />
declare const __BUILD__: string;
interface HostInfo { local: string; url: string | null; code: string | null; error: string | null }
interface Window {
  ignarisDesktop?: {
    isDesktop: boolean; version(): Promise<string>; toggleFullscreen(): Promise<void>; quit(): Promise<void>;
    host: { start(): Promise<HostInfo>; status(): Promise<HostInfo | null>; stop(): Promise<null> };
  };
}
