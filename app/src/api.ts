// Talking to the match server (same origin): the card catalogue, decks, and matches.

export type CardType = 'BEAST' | 'WARRIOR' | 'LORD' | 'RUNE' | 'SYMBIOTE' | 'SPARR';
export interface CardDef {
  name: string; rulesName: string; set: string; setName: string; number: string | null;
  type: CardType; rarity: string; level: number | null; summon: string | null; gy_cost: number | null; seals: number | null;
  hp: number | null; hp_weak: number | null; atk: number | null; effect: string | null;
  image: string | null; thumb: string | null; imageSource: string | null;
}
export interface SetDef { slug: string; name: string; label: string; logo: string }
export interface Catalog { sets: SetDef[]; cards: CardDef[] }
export interface Deck { id?: string; name: string; cards: Record<string, number> }

// ---------- views (server/ignaris_server/view.py) ----------
export interface VCard { uid: number; name: string; rulesName: string; type: CardType; rarity: string; level: number | null }
export interface VEnt {
  slot: number; uid: number | null; name: string; rulesName: string; type: string; baseType: string; owner: number; ctrl: number;
  level: number | null; seals: number; atk: number; hp: number; baseAtk: number; baseHp: number; weakHp: number; weakened: boolean;
  exerted: boolean; attacked: boolean; summonedTurn: number; symbiotes: VCard[]; token: boolean; noSlot: boolean;
  paralysed: boolean; blinded: boolean; protected: boolean; negated: boolean; mount: VEnt | null; canAttack: boolean;
}
export interface VLife { index: number; up: boolean; card: VCard | null; chip: boolean }
export interface VPlayer {
  seat: number; deck: number; handCount: number; hand: VCard[] | null; life: VLife[]; field: VEnt[]; graveyard: VCard[];
  runes: { kind: string; card: VCard }[]; sparr: { charged: number; exerted: number; level: number; effectiveLevel: number; mirror: number | null };
  noAttack: boolean;
}
export interface View {
  turn: number; current: number | null; first: number; winner: number | null; reason: string | null; you: number | null;
  players: [VPlayer, VPlayer]; log: string[]; names: string[]; mode: 'solo' | 'watch';
}
export interface Option {
  kind: string; label: string; uid?: number | null; name?: string; hand?: number; gy?: number; slot?: number | null; target?: any;
  attackers?: number[]; ctrl?: number; owner?: number; index?: number; value?: any; ability?: string; type?: string;
}
export interface Decision {
  id: number; seat: number; what: 'mulligan' | 'main' | 'strike' | 'discard' | 'pick' | 'respond' | 'counter';
  options: Option[]; view: View; prompt?: string; text?: string; when?: string; names: string[]; mode: string;
}
export type Msg =
  | { type: 'state'; seq: number; view: View; action: { seat: number; label: string; what: string } | null }
  | { type: 'decision'; seq: number; decision: Decision }
  | { type: 'over'; seq: number; view: View; winner: number | null; reason: string | null }
  | { type: 'control'; seq: number; paused: boolean; speed: string }
  | { type: 'error'; seq: number; message: string };

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, { ...init, headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `${r.status} ${r.statusText}`);
  return body as T;
}

export const api = {
  catalog: () => j<Catalog>('/api/catalog'),
  info: () => j<{ engine: string; cards: { kind: string; folder: string } }>('/api/info'),
  decks: () => j<{ starters: Deck[]; decks: Deck[] }>('/api/decks'),
  saveDecks: (decks: Deck[]) => j<{ ok: boolean }>('/api/decks', { method: 'PUT', body: JSON.stringify({ decks }) }),
  startMatch: (body: Record<string, unknown>) => j<{ id: string; seed: number }>('/api/match', { method: 'POST', body: JSON.stringify(body) }),
  answer: (id: string, decision: number, index: number) => j<{ ok: boolean }>(`/api/match/${id}/answer`, { method: 'POST', body: JSON.stringify({ decision, index }) }),
  control: (id: string, action: string, extra: Record<string, unknown> = {}) =>
    j<{ ok: boolean }>(`/api/match/${id}/control`, { method: 'POST', body: JSON.stringify({ action, ...extra }) }),
  /** Follow a match's messages. Returns a function that stops listening. */
  follow(id: string, on: (m: Msg) => void): () => void {
    const es = new EventSource(`/api/match/${id}/events?after=0`);
    es.onmessage = (e) => on(JSON.parse(e.data));
    return () => es.close();
  },
};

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
