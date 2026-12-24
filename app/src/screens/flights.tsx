// Cards in flight: when the table changes, every card that moved is drawn travelling from where it was to where it went
// (deck to hand, hand to Field or Charge Zone, Field to Graveyard...), so each step of the game can be followed.
// Works only from the two tables (before and after) and what is on screen: no game rules here.
import { useLayoutEffect, useRef } from 'react';
import type { View } from '../api';
import { CardBack, CardFace } from '../ui/Card';

export const FLY_MS = 700;                 // one card's flight
const STAGGER = 110;                       // between cards that move together
const SLAIN_HOLD = 520;                    // a slain Entity shakes on the Field this long before it travels

type Box = { x: number; y: number; w: number; h: number };
/** Where a card ends up: a card on screen (uid) and/or a zone (data-z) to fall back on. */
type To = { uid?: number; z: string };
export type Flight = { id: number; name: string | null; from: Box; to: To; delay: number; grey?: boolean; box?: Box };
type Loc = { z: string; name: string };

const box = (el: Element | null): Box | null => {
  if (!el) return null; const r = el.getBoundingClientRect();
  return r.width ? { x: r.left, y: r.top, w: r.width, h: r.height } : null;
};
const q = (sel: string) => document.querySelector(`.match-screen ${sel}`);
export const uidBox = (uid: number) => box(q(`[data-uid="${uid}"]`));
export const zoneBox = (z: string) => box(q(`[data-z="${z}"]`));
/** A card-sized box in the middle of a zone (cards fly to a pile or a hand, not to the whole zone). */
function cardIn(z: string, like: Box | null): Box | null {
  const b = zoneBox(z); if (!b) return null;
  const h = Math.min(like?.h ?? b.h, b.h * 1.05), w = like ? (like.w / like.h) * h : h * 0.714;
  return { x: b.x + (b.w - w) / 2, y: b.y + (b.h - h) / 2, w, h };
}

function locs(v: View) {
  const m = new Map<number, Loc>();
  v.players.forEach((p, s) => {
    p.hand?.forEach((c) => m.set(c.uid, { z: `hand-${s}`, name: c.rulesName }));
    p.field.forEach((e) => {
      if (e.uid != null) m.set(e.uid, { z: `field-${s}`, name: e.rulesName });
      e.symbiotes.forEach((y) => m.set(y.uid, { z: `field-${s}`, name: y.rulesName }));
      if (e.mount?.uid != null) m.set(e.mount.uid, { z: `field-${s}`, name: e.mount.rulesName });
    });
    p.graveyard.forEach((c) => m.set(c.uid, { z: `gy-${s}`, name: c.rulesName }));
    p.runes.forEach((r) => m.set(r.card.uid, { z: `field-${s}`, name: r.card.rulesName }));
    p.life.forEach((l) => l.up && l.card && m.set(l.card.uid, { z: `life-${s}-${l.index}`, name: l.card.rulesName }));
  });
  return m;
}
const seatOf = (z: string) => +z.split('-')[1];

/**
 * The flights from table a to table b, with their starting boxes read from the screen (which still shows a).
 * slain: uids of Entities that were slain (they shake before travelling). Returns the flights and how long they take.
 */
export function plan(a: View, b: View, slain: Set<number>, k: { n: number }) {
  const A = locs(a), B = locs(b); const outs: Flight[] = [], ins: Flight[] = [];
  const fly = (list: Flight[], name: string | null, from: Box | null, to: To, extra: Partial<Flight> = {}) => {
    if (from) list.push({ id: ++k.n, name, from, to, delay: 0, ...extra });
  };
  const S = [0, 1].map((s) => {
    const pa = a.players[s], pb = b.players[s];
    return { pa, pb, open: pa.hand != null && pb.hand != null, deckOut: 0, deckIn: 0, handOut: 0, handIn: 0,
      lifeLost: Math.max(0, pa.life.length - pb.life.length), lifeUsed: 0, chargeUp: Math.max(0, pb.sparr.charged - pa.sparr.charged) };
  });
  const fromDeck = (s: number, like: Box | null) => cardIn(`deck-${s}`, like);
  const fromLife = (s: number) => { const t = S[s]; const i = t.pb.life.length + t.lifeUsed++; return zoneBox(`life-${s}-${i}`); };

  // cards seen in both tables that changed place
  for (const [uid, la] of A) {
    const lb = B.get(uid); if (!lb || lb.z === la.z) continue;
    const from = uidBox(uid) ?? cardIn(la.z, null);
    const isSlain = slain.has(uid) && lb.z.startsWith('gy');
    (lb.z.startsWith('hand') || lb.z.startsWith('field') ? ins : outs).push(...(from ? [{ id: ++k.n, name: la.name, from, to: { uid, z: lb.z },
      delay: isSlain ? SLAIN_HOLD : 0, grey: isSlain } as Flight] : []));
    if (la.z.startsWith('hand')) S[seatOf(la.z)].handOut++;
  }
  // cards that are no longer seen: into a deck, the Charge Zone, or a hidden hand
  for (const [uid, la] of A) {
    if (B.has(uid)) continue;
    const s = seatOf(la.z), t = S[s], from = uidBox(uid) ?? cardIn(la.z, null);
    if (la.z.startsWith('hand')) {
      t.handOut++;
      if (la.name === 'Sparr' && t.chargeUp > 0) { t.chargeUp--; fly(outs, 'Sparr', from, { z: `charge-${s}` }); }
      else { t.deckIn++; fly(outs, la.name, from, { z: `deck-${s}` }); }
    } else {
      const owner = [0, 1].find((o) => !S[o].open && S[o].pb.handCount > S[o].pa.handCount) ?? s;
      if (!S[owner].open && S[owner].pb.handCount > S[owner].pa.handCount) { S[owner].handIn++; fly(outs, la.name, from, { z: `hand-${owner}` }); }
      else if (t.pb.deck > t.pa.deck) { t.deckIn++; fly(outs, la.name, from, { z: `deck-${s}` }); }
    }
  }
  // cards seen now that were not seen before: from a deck, a Life Card, or a hidden hand
  for (const [uid, lb] of B) {
    if (A.has(uid)) continue;
    const s = seatOf(lb.z), t = S[s], like = uidBox(uid);
    if (lb.z.startsWith('hand')) {
      t.handIn++;
      if (t.pa.deck - t.pb.deck + t.deckIn > t.deckOut) { t.deckOut++; fly(ins, lb.name, fromDeck(s, like), { uid, z: lb.z }); }
      else if (t.lifeUsed < t.lifeLost) fly(ins, lb.name, fromLife(s), { uid, z: lb.z });
    } else if (!t.open && t.pa.handCount - t.handOut > 0 && t.pa.handCount + t.handIn - t.handOut > t.pb.handCount) {
      t.handOut++; fly(ins, lb.name, cardIn(`hand-${s}`, like), { uid, z: lb.z });
    } else if (t.pa.deck - t.pb.deck + t.deckIn > t.deckOut) { t.deckOut++; fly(ins, lb.name, fromDeck(s, like), { uid, z: lb.z }); }
  }
  // what nobody may see: Sparr charged from a hidden hand, cards drawn into a hidden hand, new face-down Life Cards
  S.forEach((t, s) => {
    for (let i = 0; i < t.chargeUp; i++) {
      if (t.open) fly(outs, 'Sparr', fromDeck(s, null), { z: `charge-${s}` });            // drawn and charged in one step
      else { t.handOut++; fly(outs, 'Sparr', cardIn(`hand-${s}`, null), { z: `charge-${s}` }); }
    }
    const newLife = t.pb.life.length - t.pa.life.length;
    for (let i = 0; i < newLife; i++) { t.deckOut++; fly(ins, null, fromDeck(s, null), { z: `life-${s}-${t.pa.life.length + i}` }); }
    if (!t.open) {
      const drawn = t.pb.handCount - t.pa.handCount + t.handOut - t.handIn;
      for (let i = 0; i < drawn; i++) {
        if (t.lifeUsed < t.lifeLost) fly(ins, null, fromLife(s), { z: `hand-${s}` });
        else if (t.pa.deck - t.pb.deck + t.deckIn > t.deckOut) { t.deckOut++; fly(ins, null, fromDeck(s, null), { z: `hand-${s}` }); }
      }
    }
  });
  // cards leave first, then cards arrive; within each group one after another
  outs.forEach((f, i) => { f.delay += i * STAGGER; });
  const outEnd = outs.length ? Math.max(...outs.map((f) => f.delay)) + FLY_MS * 0.7 : 0;
  ins.forEach((f, i) => { f.delay += outEnd + i * STAGGER; });
  const all = [...outs, ...ins];
  return { flights: all, ms: all.length ? Math.max(...all.map((f) => f.delay)) + FLY_MS : 0 };
}

/** Where each flight lands, read from the screen once the new table is drawn; the cards it lands on stay hidden until then. */
export function land(fs: Flight[]) {
  for (const f of fs) {
    const el = f.to.uid != null ? q(`[data-uid="${f.to.uid}"]`) as HTMLElement | null : null;
    f.box = box(el) ?? (f.to.z.startsWith('hand') || f.to.z.startsWith('charge') || f.to.z.startsWith('deck') || f.to.z.startsWith('gy')
      ? cardIn(f.to.z, f.from) : zoneBox(f.to.z)) ?? f.from;
    if (el) { el.style.opacity = '0'; setTimeout(() => { el.style.opacity = ''; }, f.delay + FLY_MS - 20); }
  }
  return fs;
}

function Fly({ f }: { f: Flight }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current, to = f.box; if (!el || !to) return;
    const a = f.from, mid = { x: (a.x + to.x) / 2, y: Math.min(a.y, to.y) - Math.min(80, Math.abs(a.y - to.y) * 0.18) };
    const k = (b: Box, extra = {}) => ({ left: `${b.x}px`, top: `${b.y}px`, width: `${b.w}px`, height: `${b.h}px`, ...extra });
    const anim = el.animate([
      k(a, { opacity: 1, transform: 'rotate(0deg) scale(1)', offset: 0 }),
      k({ x: mid.x, y: mid.y, w: (a.w + to.w) / 2 * 1.12, h: (a.h + to.h) / 2 * 1.12 }, { transform: 'rotate(-3deg) scale(1)', offset: 0.5 }),
      k(to, { opacity: 1, transform: 'rotate(0deg) scale(1)', offset: 1 }),
    ], { duration: FLY_MS, delay: f.delay, easing: 'cubic-bezier(.45,.05,.3,1)', fill: 'both' });
    anim.onfinish = () => { el.style.display = 'none'; };
    return () => anim.cancel();
  }, [f]);
  return <div ref={ref} className={`flight ${f.grey ? 'grey' : ''}`}>{f.name ? <CardFace name={f.name} /> : <CardBack />}</div>;
}

export function Flights({ list }: { list: Flight[] }) {
  return <div className="flights">{list.map((f) => <Fly key={f.id} f={f} />)}</div>;
}
