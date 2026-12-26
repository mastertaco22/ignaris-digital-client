// Talking to the match server (same origin): the card catalogue, decks, and matches.

export type CardType = 'BEAST' | 'WARRIOR' | 'LORD' | 'RUNE' | 'SYMBIOTE' | 'SPARR';
export interface CardDef {
  name: string; rulesName: string; set: string; setName: string; number: string | null;
  type: CardType; rarity: string; level: number | null; summon: string | null; gy_cost: number | null; seals: number | null;
  hp: number | null; hp_weak: number | null; atk: number | null; effect: string | null;
  image: string | null; thumb: string | null; imageSource: string | null;
}
export interface SetDef { slug: string; name: string; label: string; logo: string; logoPlain?: string }
export interface Catalog { sets: SetDef[]; cards: CardDef[] }
export interface Deck { id?: string; name: string; cards: Record<string, number> }

// ---------- views (server/ignaris_server/view.py) ----------
export interface VCard { uid: number; name: string; rulesName: string; type: CardType; rarity: string; level: number | null }
export interface VEnt {
  slot: number; uid: number | null; name: string; rulesName: string; type: string; baseType: string; owner: number; ctrl: number;
  level: number | null; seals: number; atk: number; hp: number; baseAtk: number; baseHp: number; weakHp: number; weakened: boolean;
  exerted: boolean; attacked: boolean; summonedTurn: number; symbiotes: VCard[]; token: boolean; noSlot: boolean;
  paralysed: boolean; blinded: boolean; protected: boolean; negated: boolean; mount: VEnt | null; canAttack: boolean;
  gained?: { name: string; rulesName: string } | null;   // Kelegrin: the Beast whose effect it gained
}
export interface VLife { index: number; pos: number; up: boolean; card: VCard | null; chip: boolean }
export interface VPlayer {
  seat: number; deck: number; handCount: number; hand: VCard[] | null; life: VLife[]; field: VEnt[]; graveyard: VCard[];
  runes: { kind: string; card: VCard; lifePos?: number | null }[]; sparr: { charged: number; exerted: number; level: number; effectiveLevel: number; mirror: number | null };
  noAttack: boolean;
}
export interface View {
  turn: number; current: number | null; first: number; winner: number | null; reason: string | null; you: number | null;
  players: [VPlayer, VPlayer]; log: string[]; names: string[]; mode: 'solo' | 'watch';
}
export interface Option {
  kind: string; label: string; uid?: number | null; name?: string; hand?: number; gy?: number; slot?: number | null; target?: any;
  attackers?: number[]; ctrl?: number; owner?: number; index?: number; pos?: number; card?: string; value?: any; ability?: string; type?: string;
}
export interface Decision {
  id: number; seat: number; what: 'mulligan' | 'main' | 'strike' | 'discard' | 'pick' | 'respond' | 'counter';
  options: Option[]; view: View; prompt?: string; text?: string; when?: string; names: string[]; mode: string;
  seconds?: number;            // online: time limit for this decision
}
/** A move as the client shows it: who made it, in words, and the cards involved (field slots of the mover; target as in options). */
export type Action = { seat: number; label: string; what: string; kind?: string; attackers?: number[]; target?: (string | number)[]; slot?: number; uid?: number; card?: string };
export type Msg =
  | { type: 'state'; seq: number; view: View; action: Action | null; step?: string }
  | { type: 'decision'; seq: number; decision: Decision }
  | { type: 'over'; seq: number; view: View; winner: number | null; reason: string | null; ratings?: { rating: number; change: number }[] | null }
  | { type: 'control'; seq: number; paused: boolean; speed: string }
  | { type: 'error'; seq: number; message: string };

export class ApiError extends Error { constructor(msg: string, public status: number, public body: any) { super(msg); } }

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try { r = await fetch(url, { ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) } }); }
  catch { throw new ApiError('Could not reach the server.', 0, {}); }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(body.error || `${r.status} ${r.statusText}`, r.status, body);
  return body as T;
}

/** Where an online match lives: the online server's address and your token there. Local matches have none. */
export interface Remote { base: string; token: string }
const auth = (r?: Remote) => (r ? { Authorization: `Bearer ${r.token}` } : undefined);
const at = (r?: Remote) => (r ? r.base : '');

export const api = {
  catalog: () => j<Catalog>('/api/catalog'),
  info: () => j<{ engine: string; cards: { kind: string; folder: string } }>('/api/info'),
  decks: () => j<{ starters: Deck[]; decks: Deck[] }>('/api/decks'),
  saveDecks: (decks: Deck[]) => j<{ ok: boolean }>('/api/decks', { method: 'PUT', body: JSON.stringify({ decks }) }),
  startMatch: (body: Record<string, unknown>) => j<{ id: string; seed: number }>('/api/match', { method: 'POST', body: JSON.stringify(body) }),
  answer: (id: string, decision: number, index: number, r?: Remote) =>
    j<{ ok: boolean }>(`${at(r)}/api/match/${id}/answer`, { method: 'POST', headers: auth(r), body: JSON.stringify({ decision, index }) }),
  control: (id: string, action: string, extra: Record<string, unknown> = {}, r?: Remote) =>
    j<{ ok: boolean }>(`${at(r)}/api/match/${id}/control`, { method: 'POST', headers: auth(r), body: JSON.stringify({ action, ...extra }) }),
  /** Follow a match's messages. Returns a function that stops listening. A local match is a live stream; a friend's game
   *  is polled, because Cloudflare's free tunnel can't carry a live stream. Either way a dropped line is picked up again. */
  follow(id: string, on: (m: Msg) => void, r?: Remote, onDrop?: (down: boolean) => void): () => void {
    if (!r) {
      const es = new EventSource(`/api/match/${id}/events?after=0`);
      es.onmessage = (e) => { onDrop?.(false); on(JSON.parse(e.data)); };
      es.onerror = () => onDrop?.(true);
      return () => es.close();
    }
    let alive = true, seq = 0;
    (async () => {
      while (alive) {
        try {
          const res = await j<{ messages: (Msg & { seq: number })[]; closed: boolean }>(
            `${r.base}/api/match/${id}/poll?after=${seq}&token=${encodeURIComponent(r.token)}`);
          if (!alive) return;
          onDrop?.(false);
          for (const m of res.messages) { seq = Math.max(seq, m.seq); on(m); }
          if (res.closed) return;
        } catch {
          if (!alive) return;
          onDrop?.(true); await new Promise((ok) => setTimeout(ok, 1500));
        }
      }
    })();
    return () => { alive = false; };
  },
};

// ---------- playing a friend (a game server on the host's PC: server/ignaris_server/online.py) ----------
export interface Profile { id: string; name: string; tag: string; handle: string }
export interface OnlineMatch { id: string; seat: number; opponent: { handle: string; rating: number; deck: string }; over: boolean }
export interface GameStatus {
  profile: Profile; room: { code: string; deck: string; expires: number } | null; match: OnlineMatch | null;
}

/** Talk to one game server: the one this PC hosts, or a friend's. Remembers the profile made there for this address. */
export function gameServer(base: string) {
  base = base.replace(/\/$/, '');
  const key = `ignaris.friend.token:${base}`;
  const token = () => localStorage.getItem(key) || '';
  const headers = () => ({ Authorization: `Bearer ${token()}` });
  return {
    base, token,
    remote: (): Remote => ({ base, token: token() }),
    info: () => j<{ app: string; public: boolean; protocol: number }>(`${base}/api/info`),
    async signIn(name: string) {
      if (token()) {
        try { return await j<GameStatus>(`${base}/api/online/status`, { headers: headers() }); }
        catch (e) { if (!(e instanceof ApiError && e.status === 401)) throw e; }
      }
      const r = await j<{ token: string }>(`${base}/api/online/register`, { method: 'POST', body: JSON.stringify({ name }) });
      localStorage.setItem(key, r.token);
      return j<GameStatus>(`${base}/api/online/status`, { headers: headers() });
    },
    status: () => j<GameStatus>(`${base}/api/online/status`, { headers: headers() }),
    post: (what: string, body: Record<string, unknown> = {}) =>
      j<GameStatus>(`${base}/api/online/${what}`, { method: 'POST', headers: headers(), body: JSON.stringify(body) }),
  };
}
export type GameServer = ReturnType<typeof gameServer>;

/** The share code is the random name of the host's free Cloudflare address (fancy-moon-river-cat.trycloudflare.com). */
export function codeToAddress(code: string): string | null {
  const c = code.trim();
  if (/^https?:\/\/\S+$/i.test(c)) return c.replace(/\/$/, '');                    // a full address works too
  const w = c.toLowerCase().replace(/\.trycloudflare\.com.*$/, '').replace(/[^a-z0-9-]/g, '');
  return /^[a-z0-9]+(-[a-z0-9]+)+$/.test(w) ? `https://${w}.trycloudflare.com` : null;
}

// ---------- catalogue lookups ----------
let CAT: Catalog = { sets: [], cards: [] };
const byName = new Map<string, CardDef>();
export function setCatalog(c: Catalog) {
  CAT = c; byName.clear();
  for (const x of c.cards) { byName.set(x.rulesName.toLowerCase(), x); byName.set(x.name.toLowerCase(), x); }
}
export const catalog = () => CAT;
export const card = (name: string | undefined | null) => (name ? byName.get(String(name).toLowerCase()) : undefined);
export const img = (c: CardDef | undefined, small = true) => (c && (small ? c.thumb : c.image) ? '/assets/' + (small ? c.thumb : c.image) : null);
export const icon = (type: string) => `/assets/icons/${String(type).toLowerCase()}.png`;
export const cap = (s: string) => String(s).charAt(0).toUpperCase() + String(s).slice(1).toLowerCase();
export const ENTITY = ['BEAST', 'WARRIOR', 'LORD'];
export const TYPES: CardType[] = ['BEAST', 'WARRIOR', 'LORD', 'RUNE', 'SYMBIOTE', 'SPARR'];
export const RARITY_LIMIT: Record<string, number> = { COMMON: 3, PRIME: 3, GOLDEN: 2, ANCIENT: 1 };   // the engine's decks.LIMIT

/** The engine's deck rules (decks.legal), for showing problems while building. The server checks again before a match. */
export function validate(cards: Record<string, number>) {
  const total = Object.values(cards).reduce((a, b) => a + b, 0), sparr = cards['Sparr'] || 0;
  const over = Object.entries(cards).filter(([k, v]) => k !== 'Sparr' && card(k) && v > RARITY_LIMIT[card(k)!.rarity]);
  const anc = Object.entries(cards).filter(([k]) => card(k)?.rarity === 'ANCIENT').reduce((a, [, v]) => a + v, 0);
  const checks: [boolean, string][] = [
    [total === 50, `Exactly 50 cards (${total} now)`],
    [sparr >= 1 && sparr <= 25, `1 to 25 Sparr cards (${sparr} now)`],
    [!over.length, over.length ? over.map(([k, v]) => `${k}: ${v} copies, ${cap(card(k)!.rarity)} limit is ${RARITY_LIMIT[card(k)!.rarity]}`).join('; ') : 'Rarity limits (Common 3 · Prime 3 · Golden 2 · Ancient 1)'],
    [anc <= 1, `At most 1 Ancient card (${anc} now)`],
  ];
  return { ok: checks.every(([ok]) => ok), checks };
}
