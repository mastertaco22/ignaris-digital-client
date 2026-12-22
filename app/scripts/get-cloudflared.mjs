// Fetch Cloudflare's tunnel program (cloudflared) for the platform being packaged, into build/cloudflared/. The app uses it
// to give a hosted game a free, temporary https address (Play a Friend). Skips the download when it is already there.
import { createWriteStream, existsSync, mkdirSync, chmodSync, renameSync } from 'node:fs';
import { pipeline } from 'node:stream/promises';
import { Readable } from 'node:stream';
import path from 'node:path';

const platform = process.env.IGNARIS_TARGET_PLATFORM || process.platform;      // win32 | linux | darwin
const asset = { win32: 'cloudflared-windows-amd64.exe', linux: 'cloudflared-linux-amd64' }[platform];
if (!asset) { console.log(`cloudflared: no download for ${platform}; hosting will use cloudflared from PATH`); process.exit(0); }
const dir = path.join(path.dirname(new URL(import.meta.url).pathname.replace(/^\/(\w:)/, '$1')), '..', 'build', 'cloudflared');
const out = path.join(dir, platform === 'win32' ? 'cloudflared.exe' : 'cloudflared');
if (existsSync(out)) { console.log(`cloudflared: ${out} already there`); process.exit(0); }
mkdirSync(dir, { recursive: true });
const url = `https://github.com/cloudflare/cloudflared/releases/latest/download/${asset}`;
const res = await fetch(url);
if (!res.ok) throw new Error(`cloudflared download failed: ${res.status} ${url}`);
await pipeline(Readable.fromWeb(res.body), createWriteStream(out + '.part'));
renameSync(out + '.part', out);
if (platform !== 'win32') chmodSync(out, 0o755);
console.log(`cloudflared: downloaded ${asset}`);
