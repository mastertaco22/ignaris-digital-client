// The battlefield: one match, drawn from what the server sends for your seat. Every move you make is one of the options the
// engine offered (clicked on the board or in the options list); the server checks it again.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type PointerEvent as RPointerEvent } from 'react';
import { api, gameServer, card as lookup, icon, cap, ENTITY, type Action, type Decision, type Msg, type Option, type VEnt, type View, type CardDef, type VLife } from '../api';
import { CardBack, CardFace } from '../ui/Card';
import type { Screen } from '../App';
import type { MatchConfig } from './MatchSetup';
import { Flights, land, plan, type Flight } from './flights';
import './match.css';

// The Android app: tap a card that has nothing to do right now, or hold any card, to see it big.
const ANDROID = typeof navigator !== 'undefined' && /IgnarisAndroid/.test(navigator.userAgent);

const PHASES: [string, string][] = [
  ['Resurge', 'M12 3a9 9 0 1 0 9 9h-3a6 6 0 1 1-6-6V3zm0 0 4 3-4 3z'], ['Draw', 'M4 6h11v14H4zM8 3h12v14h-2V5H8z'],
  ['Main', 'M12 2l2.5 5.5L20 6l-2.5 5.5L22 14l-5.6 1L15 21l-3-4.5L9 21l-1.4-6L2 14l4.5-2.5L4 6l5.5 1.5z'],
  ['Strike', 'M13 2 4 14h6l-2 8 10-13h-6z'], ['Discard', 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zm0 3a5 5 0 1 1 0 10 5 5 0 0 1 0-10z'],
];
const PHASE_OF: Record<string, number> = { main: 2, strike: 3, discard: 4, mulligan: 0 };
const REASON: Record<string, string> = {
  concede: 'A player conceded', timeout: 'A player ran out of time three times in a row and forfeited',
  life_cards: 'The last Life Card was shattered', ancient_loop: 'An Ancient struck its rival Ancient: the Ancient loop',
  turn_limit: 'The turn limit was reached', deck_out: 'A deck ran out',
};
const sameSet = (a: number[], b: number[]) => a.length === b.length && [...a].sort().join() === [...b].sort().join();

type Inspect = { def: CardDef; ent?: VEnt } | null;

// Pacing: each change of the table stays on screen at least this long (ms), so a move and what it causes can be followed.
const GAP: Record<string, number> = { slow: 2500, normal: 1600, fast: 700, instant: 0 };
// a new turn: a banner sweeps across the table and play holds this long (ms) so the change of turn is clear
const TURN_MS: Record<string, number> = { slow: 2600, normal: 2000, fast: 1100, instant: 0 };
const FLIP_MS = { slow: 2400, normal: 1900, fast: 1100, instant: 0 } as Record<string, number>;   // a revealed Life Card turns over and stays readable
const FX_MS = 1450;                                   // deaths, shattered Life Cards and damage numbers play this long
type Dying = { k: number; seat: number; slot: number; ent: VEnt; slain: boolean };
type Shatter = { k: number; seat: number; index: number };
type Float = { k: number; delta: number };

/** What changed between two tables: Entities that left (slain: they went to a Graveyard), HP changes, Life Cards lost. */
function diff(a: View, b: View, k: number) {
  const dying: Dying[] = [], shat: Shatter[] = [], floats: Record<number, Float> = {};
  const after = new Map<number, VEnt>(); b.players.forEach((p) => p.field.forEach((e) => e.uid != null && after.set(e.uid, e)));
  const inGy = new Set<number>(); b.players.forEach((p) => p.graveyard.forEach((g) => inGy.add(g.uid)));
  a.players.forEach((p, seat) => p.field.forEach((e, slot) => {
    if (e.uid == null) return;
    const n = after.get(e.uid);
    if (!n) dying.push({ k, seat, slot, ent: e, slain: inGy.has(e.uid) });
    else if (n.hp !== e.hp) floats[e.uid] = { k, delta: n.hp - e.hp };
  }));
  a.players.forEach((p, seat) => p.life.forEach((l) => { if (!b.players[seat].life.some((x) => x.pos === l.pos)) shat.push({ k, seat, index: l.pos }); }));   // by table seat
  return { dying, shat, floats };
}

export function MatchScreen({ config, go }: { config: MatchConfig; go: (s: Screen) => void }) {
  const watch = config.mode === 'watch';
  const net = config.online;                     // a friend's game: the match lives on the host's game server, and we hold one seat
  const remote = net?.remote;
  const [id, setId] = useState<string | null>(null);
  const [view, setView] = useState<View | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [over, setOver] = useState<{ winner: number | null; reason: string | null; ratings?: { rating: number; change: number }[] | null } | null>(null);
  const [decAt, setDecAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [dropped, setDropped] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ seat: number; label: string; k: number } | null>(null);
  const [turnBanner, setTurnBanner] = useState<{ turn: number; seat: number; ms: number } | null>(null);
  const [paused, setPaused] = useState(false);
  const [speed, setSpeed] = useState(config.speed);
  const [phase, setPhase] = useState(1);
  const [attackers, setAttackers] = useState<number[]>([]);
  const [handSel, setHandSel] = useState<number | null>(null);
  const [menu, setMenu] = useState<{ title: string; opts: Option[] } | null>(null);
  const [inspect, setInspect] = useState<Inspect>(null);
  const [zoom, setZoom] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const [hideChoice, setHideChoice] = useState(false);
  const [banner, setBanner] = useState(false);
  const prevUids = useRef<Set<number>>(new Set());
  const [dying, setDying] = useState<Dying[]>([]);
  const [shattered, setShattered] = useState<Shatter[]>([]);
  const [flips, setFlips] = useState<string[]>([]);
  const noRush = useRef(false);                                      // this table must get its full time (a revealed Life Card)                   // Life Cards turning face up: 'seat-pos'
  const [floats, setFloats] = useState<Record<number, Float>>({});
  const [acting, setActing] = useState<Action | null>(null);
  const [pickList, setPickList] = useState(false);   // an on-table choice shown as a list instead
  const [drag, setDrag] = useState<{ k: number; x: number; y: number; over: string | null } | null>(null);
  const dragStart = useRef<{ k: number; x: number; y: number; moved: boolean } | null>(null);
  const queue = useRef<Msg[]>([]); const busy = useRef(false); const shown = useRef<View | null>(null);
  const speedRef = useRef(config.speed || 'normal'); const fxK = useRef(0);
  const [flights, setFlights] = useState<Flight[]>([]); const landing = useRef<Flight[]>([]); const flyK = useRef({ n: 0 });
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const lastTurn = useRef(0);
  const logRef = useRef<HTMLDivElement>(null);

  // ---------- connect ----------
  useEffect(() => {
    let stop = () => {}; let alive = true;
    const listen = (id: string) => {
      setId(id);
      // Messages are played one after another: each new table stays up long enough to see the move and what it caused.
      const show = (v: View) => {
        const prev = shown.current; shown.current = v; setView(v);
        if (!prev || speedRef.current === 'instant') return 0;
        const k = ++fxK.current, d = diff(prev, v, k);
        if (v.turn > 0 && v.turn !== prev.turn && v.current != null) {
          const t = TURN_MS[speedRef.current] ?? 2000, turn = v.turn;
          setTurnBanner({ turn, seat: v.current, ms: t }); setTimeout(() => setTurnBanner((b) => (b?.turn === turn ? null : b)), t);
          return t;
        }
        // a Life Card turned face up is revealed to both players: flip it over and give everyone time to read it
        const flipped = v.players.flatMap((P, s) => P.life.filter((l) => l.up && prev.players[s]?.life.some((o) => (o.pos ?? o.index) === (l.pos ?? l.index) && !o.up))
          .map((l) => `${s}-${l.pos ?? l.index}`));
        if (flipped.length) { setFlips((x) => [...x, ...flipped]); setTimeout(() => setFlips((x) => x.filter((f) => !flipped.includes(f))), 900); }
        const flipMs = flipped.length ? FLIP_MS[speedRef.current] ?? 1900 : 0; noRush.current = flipped.length > 0;
        const fl = plan(prev, v, new Set(d.dying.filter((x) => x.slain && x.ent.uid != null).map((x) => x.ent.uid!)), flyK.current);
        landing.current = fl.flights;
        if (d.dying.length) setDying((x) => [...x, ...d.dying]);
        if (d.shat.length) setShattered((x) => [...x, ...d.shat]);
        if (Object.keys(d.floats).length) setFloats((x) => ({ ...x, ...d.floats }));
        const any = d.dying.length + d.shat.length + Object.keys(d.floats).length;
        if (any) setTimeout(() => { setDying((x) => x.filter((y) => y.k !== k)); setShattered((x) => x.filter((y) => y.k !== k));
          setFloats((x) => Object.fromEntries(Object.entries(x).filter(([, f]) => f.k !== k))); }, FX_MS);
        return Math.max(any ? FX_MS * (d.dying.length || d.shat.length ? 0.95 : 0.7) : 0, fl.ms, flipMs);
      };
      const play = (m: Msg) => {
        if (m.type === 'state') {
          const fx = show(m.view);
          if (m.action) { setToast({ ...m.action, k: m.seq }); setPhase(PHASE_OF[m.action.what] ?? 2); setActing(m.action); }
          if (speedRef.current === 'instant') return 0;
          return Math.max(m.action ? GAP[speedRef.current] ?? 1600 : 0, fx ? fx + 260 : 0);
        }
        setActing(null);
        if (m.type === 'decision') { show(m.decision.view); setDecision(m.decision); setDecAt(Date.now()); setHideChoice(false); setPhase(PHASE_OF[m.decision.what] ?? 2); }
        else if (m.type === 'over') { show(m.view); setOver({ winner: m.winner, reason: m.reason, ratings: m.ratings }); setDecision(null); setTimeout(() => setBanner(true), FX_MS + 400); }
        return 0;
      };
      const pump = async () => {
        if (busy.current) return; busy.current = true;
        while (queue.current.length && alive) {
          noRush.current = false;
          const wait = play(queue.current.shift()!) * (queue.current.length > 10 && !noRush.current ? 0.45 : 1);   // catch up if far behind (never on a reveal)
          if (wait) await new Promise((r) => setTimeout(r, wait));
        }
        busy.current = false;
      };
      stop = api.follow(id, (m: Msg) => {
        if (m.type === 'control') { setPaused(m.paused); setSpeed(m.speed); speedRef.current = m.speed; return; }
        if (m.type === 'error') { setError(m.message); return; }
        if (m.type === 'over') stop();
        queue.current.push(m); pump();
      }, remote, setDropped);
    };
    if (net) listen(net.id);
    else {
      const body: Record<string, unknown> = { mode: config.mode, speed: config.speed, first: config.first, manualCharge: config.manualCharge, name: config.name,
        decks: config.decks.map((d) => (d ? { cards: d.cards } : null)) };
      if (watch) body.bots = config.bots; else body.difficulty = config.difficulty;
      api.startMatch(body).then(({ id }) => {
        if (!alive) { api.control(id, 'close'); return; }
        listen(id);
      }).catch((e) => setError(String(e.message || e)));
    }
    return () => { alive = false; stop(); };
  }, []);
  useEffect(() => () => { if (id && !net) api.control(id, 'close').catch(() => {}); }, [id]);     // online matches end only by play or concession
  useEffect(() => { if (!net || !decision) return; const t = setInterval(() => setNow(Date.now()), 250); return () => clearInterval(t); }, [decision?.id]);

  // new turn: draw phase; newly arrived Entities pop in
  useEffect(() => {
    if (!view) return;
    if (view.turn !== lastTurn.current) { lastTurn.current = view.turn; setPhase(1); }
    const now = new Set<number>(); view.players.forEach((p) => p.field.forEach((e) => e.uid != null && now.add(e.uid)));
    const added = new Set([...now].filter((u) => !prevUids.current.has(u)));
    prevUids.current = now; if (added.size && !landing.current.length) setFresh(added);
    if (logRef.current) logRef.current.scrollTop = 1e6;
  }, [view]);
  useEffect(() => { setAttackers([]); setHandSel(null); setMenu(null); setPickList(false); }, [decision?.id]);
  useLayoutEffect(() => {
    if (!landing.current.length) return;
    const fs = land(landing.current); landing.current = [];
    const ids = new Set(fs.map((f) => f.id)), end = Math.max(...fs.map((f) => f.delay)) + 700;
    setFlights((x) => [...x, ...fs]); setTimeout(() => setFlights((x) => x.filter((f) => !ids.has(f.id))), end);
  }, [view]);

  const answer = (o: Option) => {
    if (!decision || !id) return;
    const i = decision.options.indexOf(o); if (i < 0) return;
    setDecision(null); setMenu(null); setAttackers([]); setHandSel(null);
    api.answer(id, decision.id, i, remote).catch((e) => { if (!net) setError(String(e.message || e)); });   // online: a late answer is just refused
  };
  const lifePick = useRef<number | null>(null);
  useEffect(() => {
    if (!decision) return;
    const pos = lifePick.current;
    if (decision.prompt !== 'life_down') { if (decision.what === 'main' || decision.what === 'strike') lifePick.current = null; return; }
    lifePick.current = null;
    const o = pos == null ? undefined : decision.options.find((x) => x.kind === 'life' && x.pos === pos);
    if (o) answer(o);
  }, [decision]);
  const control = (action: string, extra: Record<string, unknown> = {}) => id && api.control(id, action, extra, remote).catch(() => {});
  const leave = () => {                                  // leaving closes a local match (the effect above)
    if (net) { if (over) gameServer(net.remote.base).post('finished').catch(() => {}); go({ name: 'online' }); } else go({ name: 'menu' });
  };
  const rematch = () => (net ? leave() : go({ name: 'match', config: { ...config, nonce: Date.now() } }));
  const concede = () => { if (!confirm('Concede this match?')) return; if (net) control('concede'); else leave(); };

  // Android: tap a card with nothing to do right now, or hold any card, to see it big (the hooks sit above the early returns)
  const viewRef = useRef<View | null>(null); viewRef.current = view;
  const inspectRef = useRef<(el: Element) => boolean>(() => false);
  useEffect(() => {
    const root = rootRef.current; if (!ANDROID || !root) return;
    let timer = 0, sx = 0, sy = 0, swallow = false;
    const clear = () => { clearTimeout(timer); timer = 0; };
    const down = (e: PointerEvent) => {
      swallow = false; clear();
      const el = e.target as Element; if (el.closest('.zoom') || !el.closest('.card, .ent')) return;
      sx = e.clientX; sy = e.clientY;
      timer = window.setTimeout(() => { timer = 0; if (inspectRef.current(el)) { swallow = true; setZoom(true); navigator.vibrate?.(12); } }, 430);
    };
    const move = (e: PointerEvent) => { if (timer && Math.hypot(e.clientX - sx, e.clientY - sy) > 10) clear(); };
    const click = (e: MouseEvent) => {
      if (swallow) { swallow = false; e.stopPropagation(); e.preventDefault(); return; }       // the hold already opened it
      const el = e.target as Element;
      // a tap that plays, attacks, targets, mutates or answers a prompt does that, as before
      if (el.closest('.zoom, button, .opt-card, .playable, .selected, .ready, .chosen, .mutable, .has-ability, .can-target, .pickable')) return;
      if (el.closest('.card, .ent') && inspectRef.current(el)) setZoom(true);
    };
    const menu = (e: Event) => e.preventDefault();
    root.addEventListener('pointerdown', down, true); root.addEventListener('pointermove', move, true);
    root.addEventListener('pointerup', clear, true); root.addEventListener('pointercancel', clear, true);
    root.addEventListener('click', click, true); root.addEventListener('contextmenu', menu);
    return () => {
      clear(); root.removeEventListener('pointerdown', down, true); root.removeEventListener('pointermove', move, true);
      root.removeEventListener('pointerup', clear, true); root.removeEventListener('pointercancel', clear, true);
      root.removeEventListener('click', click, true); root.removeEventListener('contextmenu', menu);
    };
  }, [view == null]);
  if (error) return <div className="boot"><div className="display">Something went wrong</div><p>{error}</p><button className="btn sparr" onClick={leave}>{net ? 'Back' : 'Main menu'}</button></div>;
  if (!view) return <div className="boot"><div className="display glow">{net ? 'Connecting…' : 'Shuffling…'}</div><p className="label">{watch ? 'Setting up the bot battle' : net ? `Your match against ${net.opponent.handle}` : 'Dealing your hand'}</p></div>;

  const me = watch ? 0 : (view.you ?? 0);
  const names = view.names;
  const board = decision && (decision.what === 'main' || decision.what === 'strike') ? decision : null;
  // an effect asks to choose Entities or Life Cards that are on the table: they glow on the board and are chosen there
  const onTable = (o: Option) => (o.kind === 'entity' && o.slot != null && o.ctrl != null) || o.kind === 'life';
  const boardPick = decision && decision.what === 'pick' && !pickList && decision.options.some(onTable)
    && decision.options.every((o) => onTable(o) || o.kind === 'pass' || o.kind === 'yesno') ? decision : null;
  const pickEnt = (seat: number, e: VEnt) => boardPick?.options.find((o) => o.kind === 'entity' && o.ctrl === seat && o.slot === e.slot);
  const pickLife = (seat: number, l?: VLife) => (l ? boardPick?.options.find((o) => o.kind === 'life' && o.owner === seat && o.index === l.index) : undefined);
  const opts = board?.options || [];
  const P = view.players[me], O = view.players[1 - me];

  // ---------- what the engine lets you do, mapped onto the board ----------
  const attackOpts = opts.filter((o) => o.kind === 'attack');
  const canAttackWith = new Set(attackOpts.flatMap((o) => o.attackers || []));
  const matchingAttacks = attackers.length ? attackOpts.filter((o) => sameSet(o.attackers!, attackers)) : [];
  const targetOpt = (t: (string | number)[]) => matchingAttacks.find((o) => JSON.stringify(o.target) === JSON.stringify(t));
  const handOpts = (k: number) => opts.filter((o) => o.hand === k && ['summon', 'rune', 'charge', 'mutate'].includes(o.kind));
  const mutateOpts = handSel != null ? opts.filter((o) => o.kind === 'mutate' && o.hand === handSel) : [];
  const abilityOpts = (slot: number) => opts.filter((o) => o.kind === 'ability' && o.slot === slot);
  const reviveOpts = opts.filter((o) => o.kind === 'revive');
  const endOpt = opts.find((o) => o.kind === 'end');

  const clickHand = (k: number) => {
    const os = handOpts(k);
    if (!os.length) return;
    const muts = os.filter((o) => o.kind === 'mutate'), other = os.filter((o) => o.kind !== 'mutate');
    if (muts.length && !other.length) { setHandSel(handSel === k ? null : k); return; }
    if (other.length === 1 && !muts.length) return answer(other[0]);
    setMenu({ title: P.hand?.[k]?.name || 'Card', opts: os });
  };
  // Drag a card from your hand: onto your Field to summon it (or cast a Rune), onto one of your Entities to mutate it,
  // onto your Charge Zone to charge it. Only options the engine offered are possible; a click still works as before.
  const dropOpts = (k: number, where: string): Option[] => {
    const os = handOpts(k);
    if (where === 'charge') return os.filter((o) => o.kind === 'charge');
    if (where.startsWith('ent:')) { const m = os.filter((o) => o.kind === 'mutate' && o.slot === +where.slice(4)); if (m.length) return m; }
    return os.filter((o) => o.kind === 'summon' || o.kind === 'rune');
  };
  const dropAt = (x: number, y: number) => {
    const el = document.elementFromPoint(x, y)?.closest('[data-drop]') as HTMLElement | null;
    return el?.dataset.drop ?? null;
  };
  const startDrag = (k: number, ev: RPointerEvent) => {
    if (ev.button !== 0 || !handOpts(k).length) return;
    dragStart.current = { k, x: ev.clientX, y: ev.clientY, moved: false };
    const move = (e: PointerEvent) => {
      const d = dragStart.current; if (!d) return;
      if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 8) return;
      d.moved = true; setDrag({ k: d.k, x: e.clientX, y: e.clientY, over: dropAt(e.clientX, e.clientY) });
    };
    const up = (e: PointerEvent) => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
      if (e.type === 'pointercancel') { setDrag(null); dragStart.current = null; return; }
      const d = dragStart.current; setDrag(null);
      if (!d?.moved) { dragStart.current = null; return; }                    // a plain click: onClick handles it
      setTimeout(() => { dragStart.current = null; }, 0);                     // swallow the click that follows the drop
      const where = dropAt(e.clientX, e.clientY); if (!where) return;
      const os = dropOpts(d.k, where);
      if (os.length === 1) answer(os[0]); else if (os.length > 1) setMenu({ title: P.hand?.[d.k]?.name || 'Card', opts: os });
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
  };
  const dropCls = (where: string) => (drag ? (dropOpts(drag.k, where).length ? (drag.over === where ? 'drop-ok drop-over' : 'drop-ok') : '') : '');

  const clickOwnEnt = (e: VEnt) => {
    if (handSel != null) { const m = mutateOpts.find((o) => o.slot === e.slot); if (m) return answer(m); }
    if (attackers.length) { const t = targetOpt(['own', e.slot]); if (t && !attackers.includes(e.slot)) return answer(t); }
    if (board?.what === 'strike' && canAttackWith.has(e.slot)) {
      setAttackers((a) => (a.includes(e.slot) ? a.filter((x) => x !== e.slot) : [...a, e.slot])); return;
    }
    const ab = abilityOpts(e.slot);
    if (ab.length === 1) return answer(ab[0]);
    if (ab.length > 1) setMenu({ title: `${e.name}'s effect`, opts: ab });
  };
  const clickOppEnt = (e: VEnt) => { const t = targetOpt(['ent', e.slot]); if (t) answer(t); };
  // a face-down Life Card you tapped on the table: when the engine then asks which face-down card, it is that one
  const clickOppLife = (l: VLife) => { const t = targetOpt(l.up ? ['life', l.index] : ['life', 'down']); if (t) { lifePick.current = l.up ? null : l.pos; answer(t); } };

  const show = (name?: string | null, ent?: VEnt) => { const d = lookup(name); if (d) setInspect({ def: d, ent }); };
  // which card a touch landed on: an Entity with its live stats, one of its Symbiotes, or any other card face
  const inspectEl = (el: Element) => {
    const sym = el.closest('.ent .syms .card') as HTMLElement | null;
    if (sym?.dataset.name) { show(sym.dataset.name); return true; }
    const ent = el.closest('.ent') as HTMLElement | null;
    if (ent?.dataset.uid) {
      const uid = Number(ent.dataset.uid), e = viewRef.current?.players.flatMap((x) => x.field).find((x) => x.uid === uid);
      if (e && lookup(e.rulesName)) { show(e.rulesName, e); return true; }
    }
    const c = el.closest('[data-name]') as HTMLElement | null;
    if (c?.dataset.name && lookup(c.dataset.name)) { show(c.dataset.name); return true; }
    return false;
  };
  inspectRef.current = inspectEl;
  // ---------- pieces ----------
  const entity = (e: VEnt, seat: number) => {
    const mine = seat === me && !watch;
    const cls = ['ent', e.symbiotes.length > 0 && 'mutated', e.exerted && 'exerted', e.weakened && 'weakened', e.uid != null && fresh.has(e.uid) && 'summoned',
      mine && board?.what === 'strike' && canAttackWith.has(e.slot) && 'ready', mine && attackers.includes(e.slot) && 'chosen',
      mine && handSel != null && mutateOpts.some((o) => o.slot === e.slot) && 'mutable',
      mine && !attackers.length && handSel == null && abilityOpts(e.slot).length > 0 && 'has-ability',
      seat !== me && !!targetOpt(['ent', e.slot]) && 'can-target', !!pickEnt(seat, e) && 'pickable', mine && attackers.length > 0 && !!targetOpt(['own', e.slot]) && 'can-target',
      acting && acting.seat === seat && (acting.attackers?.includes(e.slot) || (acting.slot === e.slot && acting.kind !== 'summon')) && 'acting',
      acting && acting.target && ((acting.target[0] === 'ent' && seat === 1 - acting.seat) || (acting.target[0] === 'own' && seat === acting.seat)) && acting.target[1] === e.slot && 'targeted',
    ].filter(Boolean).join(' ');
    const fl = e.uid != null ? floats[e.uid] : undefined;
    const dz = mine && drag ? dropCls('ent:' + e.slot) : '';
    const ud = (v: number, b: number) => (v > b ? 'up' : v < b ? 'down' : '');
    return (
      <div className={`${cls} ${dz.includes('drop-over') && drag && dropOpts(drag.k, 'ent:' + e.slot).some((o) => o.kind === 'mutate') ? 'drop-over' : ''}`}
        data-drop={mine ? 'ent:' + e.slot : undefined} data-uid={e.uid ?? undefined} onMouseEnter={() => show(e.rulesName, e)} onClick={() => { const po = pickEnt(seat, e); if (po) return answer(po); mine ? clickOwnEnt(e) : clickOppEnt(e); }}>
        {e.symbiotes.length > 0 && <span className="symcount" title={e.symbiotes.map((y) => y.name).join(', ')}>+{e.symbiotes.length}</span>}
        {e.symbiotes.length > 0 && <div className="syms">{e.symbiotes.map((y, k) =>
          <CardFace key={y.uid} data-uid={y.uid} name={y.rulesName} style={{ ['--i' as string]: e.symbiotes.length - k, zIndex: -1 - (e.symbiotes.length - k) }} onMouseEnter={(ev) => { ev.stopPropagation(); show(y.rulesName); }} />)}</div>}
        <CardFace name={e.token && !lookup(e.rulesName) ? undefined : e.rulesName} />
        <div className="stats"><span className={`stat hp ${e.weakened ? 'down' : ud(e.hp, e.baseHp)}`}><small>HP</small>{e.hp}</span>
          <span className={`stat atk ${ud(e.atk, e.baseAtk)}`}><small>ATK</small>{e.atk}</span></div>
        <div className="tags">{e.weakened && <span className="tag weak">Weakened</span>}{e.exerted && <span className="tag ex">Exerted</span>}</div>
        <div className="marks">{e.gained && <span className="tag info" title={`Gained ${e.gained.name}'s effect`}>{e.gained.name} effect</span>}{e.mount && <span className="tag info">+{e.mount.name}</span>}{e.paralysed && <span className="tag info">Paralysed</span>}
          {e.blinded && <span className="tag info">Blind</span>}{e.protected && <span className="tag info">Forcefield</span>}{e.negated && <span className="tag ex">Negated</span>}
          {e.seals > 0 && <span className="tag info">{e.seals} seal{e.seals > 1 ? 's' : ''}</span>}</div>
        {acting && acting.kind === 'ability' && acting.seat === seat && acting.slot === e.slot && <span key={'b' + toast?.k} className="burst" />}
        {fl && <span key={fl.k} className={`float ${fl.delta > 0 ? 'up' : 'down'}`}>{fl.delta > 0 ? '+' : ''}{fl.delta}</span>}
      </div>
    );
  };

  // One table per player on a single eight-column grid, centred on the board: the Field across the top with its four
  // slots over the four Life Cards; under it the Charge Zone (two columns), the Life Cards, the Deck and the Graveyard.
  // The opponent's table is the same, mirrored top to bottom.
  const side = (seat: number) => {
    const S = view.players[seat], top = seat !== me;
    return (
      <div className={`tbl ${top ? 'top' : 'bottom'}`}>
        <div className={`zone field ${top ? 'theirs' : 'mine'} ${!top && !watch ? dropCls('field') : ''}`} data-drop={!top && !watch ? 'field' : undefined}><span className="in-l">Field</span>
          <div className="runes">{S.runes.filter((r) => r.lifePos == null).map((r) => <CardFace key={r.card.uid} data-uid={r.card.uid} name={r.card.rulesName} onMouseEnter={() => show(r.card.rulesName)} />)}</div>
          {[0, 1, 2, 3].map((k) => { const e = S.field[k]; return <div className="slot" key={k} style={{ gridColumn: k + 4 }}><span className="n">{k + 1}</span>{e && entity(e, seat)}
            {dying.filter((d) => d.seat === seat && d.slot === k).map((d) => <div key={d.k + ':' + d.ent.uid} className={`fx-dying ${d.slain ? 'slain' : 'left'}`}><CardFace name={d.ent.rulesName} />{d.slain && <span className="rip">Slain</span>}</div>)}</div>; })}
          {S.field.slice(4).map((e, i) => <div className="slot" key={'x' + e.slot} style={{ gridColumn: 9 + (i % 2) }}>{entity(e, seat)}</div>)}
        </div>
        <div className={`zone charge ${!top && !watch ? dropCls('charge') : ''}`} data-drop={!top && !watch ? 'charge' : undefined}><span className="in-l">Charge Zone</span>
          <div className="sparrs" data-z={`charge-${seat}`} style={{ ['--n1' as string]: Math.max(1, Math.min(S.sparr.charged, 14) - 1) }} onMouseEnter={() => show('Sparr')}>
            {Array.from({ length: Math.min(S.sparr.charged, 14) }, (_, k) => <CardFace key={k} name="Sparr" className={k >= S.sparr.charged - S.sparr.exerted ? 'ex' : ''} style={{ ['--k' as string]: k }} />)}
          </div>
          <div className="level"><div key={S.sparr.effectiveLevel} className="hex ring sparr bump"><span>{S.sparr.effectiveLevel}</span></div>
            <div className="lbl">Sparr Level<small>{S.sparr.charged} charged<br />{S.sparr.exerted} exerted{S.sparr.mirror ? <><br />Mirror {S.sparr.mirror}</> : null}</small></div></div>
        </div>
        <div className="lifeband" />
        {[0, 1, 2, 3].map((k) => {
          const l = S.life.find((x) => (x.pos ?? x.index) === k);   // every Life Card keeps its seat
          const sh = shattered.find((x) => x.seat === seat && x.index === k);
          const aimed = acting?.target?.[0] === 'life' && seat === 1 - acting.seat && (acting.target[1] === l?.index || (acting.target[1] === 'down' && l && !l.up));
          if (!l) return <div className="zone lslot" key={k} data-z={`life-${seat}-${k}`} style={{ gridColumn: k + 4 }}><span className="in-l">Life Card</span><div className="lifecard gone" />
            {sh && <div key={sh.k} className="shatter"><i /><i /></div>}</div>;
          const lp = pickLife(seat, l);
          const tgt = top && attackers.length > 0 && !!targetOpt(l.up ? ['life', l.index] : ['life', 'down']);
          const ld = l.up ? lookup(l.card?.rulesName) : undefined;
          return (
            <div key={k} className="zone lslot" data-z={`life-${seat}-${k}`} style={{ gridColumn: k + 4 }}><span className="in-l">Life Card</span><div className={`lifecard ${l.up ? 'up' : ''} ${tgt ? 'can-target' : ''} ${lp ? 'pickable' : ''} ${aimed ? 'targeted' : ''}`} onClick={() => (lp ? answer(lp) : top && clickOppLife(l))}
              onMouseEnter={() => l.up && show(l.card?.rulesName)} title={l.chip ? 'Krona Chip: needs 2 attacks in one turn' : undefined}>
              {S.runes.filter((r) => r.lifePos === k).map((r) => <CardFace key={r.card.uid} className="chip-card" data-uid={r.card.uid} name={r.card.rulesName}
                onMouseEnter={(ev) => { ev.stopPropagation(); show(r.card.rulesName); }} />)}
              {l.up && flips.includes(`${seat}-${k}`)
                ? <div className="flip3d"><CardFace className="ff" name={l.card?.rulesName} /><CardBack className="ff back" /></div>
                : l.up ? <CardFace name={l.card?.rulesName} /> : <CardBack />}
              {ld && ld.hp != null && <div className="stats"><span className="stat hp"><small>HP</small>{ld.hp}</span><span className="stat atk"><small>ATK</small>{ld.atk}</span></div>}
              {l.chip && <span className="tag info" style={{ position: 'absolute', bottom: -8, left: '50%', translate: '-50% 0', zIndex: 3 }}>Chip</span>}
            </div></div>
          );
        })}
        <div className="zone deckspot"><span className="in-l">Deck</span>
          <div className="stack" data-z={`deck-${seat}`} title={`Deck · ${S.deck} cards`}><CardBack /><CardBack /><CardBack /><div className="count"><div className="hex ring"><span>{S.deck}</span></div></div></div>
        </div>
        <div className="zone gyzone"><span className="in-l">Graveyard</span>
          <div data-z={`gy-${seat}`} className={`stack gy ${seat === me && reviveOpts.length ? 'clickable' : ''}`} title={`Graveyard · ${S.graveyard.length} cards`}
            onMouseEnter={() => S.graveyard.length && show(S.graveyard[S.graveyard.length - 1].rulesName)}
            onClick={() => (seat === me && reviveOpts.length ? setMenu({ title: 'Revive from your Graveyard', opts: reviveOpts }) : setMenu({ title: `${names[seat]}'s Graveyard`, opts: [] }))}>
            {S.graveyard.slice(-3).map((g) => <CardFace key={g.uid} data-uid={g.uid} name={g.rulesName} />)}
            <div className="count"><div className="hex ring"><span>{S.graveyard.length}</span></div></div></div>
        </div>
      </div>
    );
  };

  const hand = (seat: number) => {
    const S = view.players[seat], open = S.hand != null, bottom = seat === me;
    const n = open ? S.hand!.length : S.handCount;
    return (
      <div data-z={`hand-${seat}`} className={`hand ${bottom ? 'me' : 'opp'} ${watch ? 'watching' : ''} ${open && !bottom ? 'open' : ''}`}>
        {Array.from({ length: n }, (_, k) => {
          const off = k - (n - 1) / 2;
          const style = { ['--rot' as string]: `${(bottom ? 1 : -1) * off * 4.5}deg`, ['--dy' as string]: `${off * off * (bottom ? 3 : -3)}px` };
          if (!open) return <CardBack key={k} style={style} />;
          const c = S.hand![k]; const playable = bottom && !watch && handOpts(k).length > 0;
          return <CardFace key={c.uid} data-uid={c.uid} name={c.rulesName} small={!bottom} style={style}
            className={`${playable ? 'playable' : ''} ${handSel === k ? 'selected' : ''} ${drag?.k === k && bottom ? 'lifted' : ''}`}
            onMouseEnter={() => show(c.rulesName)} onPointerDown={(ev) => bottom && !watch && startDrag(k, ev)}
            onClick={() => bottom && !watch && !dragStart.current && clickHand(k)} />;
        })}
      </div>
    );
  };

  const total = attackers.reduce((s, i) => s + (P.field[i]?.atk || 0), 0);
  const listed = opts.filter((o) => o.kind !== 'attack' && o.kind !== 'end');
  const shownPhase = decision ? PHASE_OF[decision.what] ?? phase : phase;
  const whose = view.turn === 0 ? 'Opening hands' : view.current == null ? '' : watch ? names[view.current] : view.current === me ? 'Your turn' : `${names[view.current]}'s turn`;
  const won = over && over.winner === me;
  const left = net && decision ? Math.max(0, (decision.seconds || 0) - (now - decAt) / 1000) : null;     // online: time left to decide

  const info = inspect && (
        <div className="panel info">
          <h3 className={`t-${inspect.def.type}`}><img className="emblem" style={{ width: 26, height: 26 }} src={icon(inspect.def.type)} alt="" />{inspect.def.name}</h3>
          <div className="kv"><span className={`rarity r-${inspect.def.rarity}`}>{cap(inspect.def.rarity)}</span><span>{cap(inspect.def.type)}</span>
            {inspect.def.level != null && <span>Level <b>{inspect.def.level}</b></span>}{inspect.def.gy_cost != null && <span>GY cost <b>{inspect.def.gy_cost}</b></span>}
            {inspect.def.summon && <span>{cap(inspect.def.summon)}</span>}</div>
          {inspect.ent && <div className="kv"><span>HP <b>{inspect.ent.hp}</b>{inspect.ent.weakened && <small style={{ color: '#ff8090' }}> weakened</small>}</span>
            <span>ATK <b>{inspect.ent.atk}</b>{inspect.ent.atk !== inspect.ent.baseAtk && <small> (printed {inspect.ent.baseAtk})</small>}</span>
            {inspect.ent.symbiotes.length > 0 && <span>Symbiotes <b>{inspect.ent.symbiotes.map((s) => s.name).join(', ')}</b></span>}</div>}
          {!inspect.ent && inspect.def.hp != null && <div className="kv"><span>HP <b>{inspect.def.hp}</b> / weak <b>{inspect.def.hp_weak}</b></span><span>ATK <b>{inspect.def.atk}</b></span></div>}
          <p>{inspect.def.effect || <span className="muted">No effect.</span>}</p>
          {inspect.ent?.gained && <p className="gained"><b>Gained effect: {inspect.ent.gained.name}</b><br />{lookup(inspect.ent.gained.rulesName)?.effect || <span className="muted">No effect.</span>}</p>}
        </div>
  );
  return (
    <div ref={rootRef} className={`match-screen ${watch ? 'watch' : ''} ${boardPick ? 'picking' : ''}`}>
      {/* ================= LEFT RAIL: players + card inspector ================= */}
      <aside className="rail left">
        <Plate name={names[1 - me]} p={O} active={view.current === 1 - me} art="kerugel" color="var(--lord)" sub={watch ? (config.bots?.[1 - me] || '') : ''} deck={net ? net.opponent.deck : undefined} />
        <div className="inspector">
          {inspect ? <>
            <CardFace def={inspect.def} small={false} className="big" />
            {info}</> : <div className="panel info"><div className="hint">{ANDROID ? 'Tap any card to read it. Hold a card to see it big' : 'Point at any card to read it'}</div></div>}
        </div>
        <Plate name={names[me]} p={P} active={view.current === me} art="arichi" color="var(--sparr)" sub={watch ? (config.bots?.[me] || '') : ''} deck={watch ? undefined : config.decks[0]?.name || ''} />
      </aside>

      {/* ================= BOARD ================= */}
      <main className="board">
        <div className="mat opp" /><div className="mat me" />
        <div />
        {side(1 - me)}
        <div className="divider">
          <div className="turnbadge"><div className="hex ring sparr" style={{ ['--size' as string]: '44px' }}><span>{view.turn}</span></div>
            <div><small>Turn</small><div className="display">{over ? 'Game over' : whose}</div></div></div>
          <div className="phases">{PHASES.map(([n, d], i) =>
            <div key={n} className={`phase ${i < shownPhase ? 'done' : i === shownPhase ? 'now' : ''}`}><svg viewBox="0 0 24 24"><path d={d} /></svg>{n}</div>)}</div>
        </div>
        {side(me)}
        <div />
        {hand(1 - me)}
        {hand(me)}
        {drag && P.hand?.[drag.k] && <div className="drag-card" style={{ left: drag.x, top: drag.y }}><CardFace name={P.hand[drag.k].rulesName} /></div>}
        {turnBanner && !over && <div key={'tb' + turnBanner.turn} className={`turn-banner ${!watch && turnBanner.seat === me ? 'mine' : 'theirs'}`} style={{ ['--tb' as string]: `${turnBanner.ms}ms` }}>
          <div className="tb-in"><span className="tb-n">Turn {turnBanner.turn}</span><b>{watch ? `${names[turnBanner.seat]}'s turn` : turnBanner.seat === me ? 'Your turn' : `${names[turnBanner.seat]}'s turn`}</b></div></div>}
        {toast && !over && <div key={toast.k} className="toast" style={{ ['--c' as string]: toast.seat === me && !watch ? 'var(--sparr)' : '#ff9aa5' }}><b>{names[toast.seat]}</b>{toast.label}</div>}
        {decision && !board && !boardPick && <ChoiceDialog d={decision} hidden={hideChoice} setHidden={setHideChoice} answer={answer} names={names} me={me} onInspect={show} left={left} />}
        {menu && <div className="panel choice">
          <div className="tools"><h3>{menu.title}</h3><button className="btn sm ghost" onClick={() => setMenu(null)}>Close</button></div>
          {menu.opts.length ? <div className={menu.opts.every((o) => lookup(o.name || o.card)) ? 'opts' : 'row'}>{menu.opts.map((o, i) => <OptButton key={i} o={o} onClick={() => answer(o)} onInspect={show} />)}</div>
            : <div className="opts">{view.players[menu.title.startsWith(names[me]) ? me : menu.title.startsWith(names[1 - me]) ? 1 - me : me].graveyard.map((g) =>
              <div key={g.uid} className="opt-card"><CardFace name={g.rulesName} onMouseEnter={() => show(g.rulesName)} /><span>{g.name}</span></div>)}</div>}
        </div>}
      </main>
      {ANDROID && zoom && inspect && <div className="zoom" onClick={() => setZoom(false)}>
        <CardFace def={inspect.def} small={false} />
        {info}
        <div className="zoom-hint">Tap anywhere to close</div>
      </div>}
      <div className="overlay">
        <Flights list={flights} />
        {acting?.card && (watch || acting.seat !== me) && ['summon', 'rune', 'mutate', 'revive', 'counter', 'charge'].includes(acting.kind || '') &&
          <div key={'rv' + toast?.k} className={`reveal ${acting.seat === me ? 'low' : 'high'}`}><CardFace name={acting.card} /><span>{acting.label}</span></div>}
      </div>

      {/* ================= RIGHT RAIL: options, log ================= */}
      <aside className="rail right">
        {watch ? (
          <div className="panel controls">
            <div className="label" style={{ fontSize: 12 }}>Bot battle</div>
            <div className="row">
              <button className="btn sm ghost" disabled={!!over} onClick={() => control(paused ? 'resume' : 'pause')}>{paused ? '▶ Resume' : '❚❚ Pause'}</button>
              <button className="btn sm ghost" onClick={rematch}>⟲ Restart</button>
              <button className="btn sm ghost" onClick={leave}>Exit</button>
            </div>
            <div className="seg">{[['slow', '½×'], ['normal', '1×'], ['fast', '2×'], ['instant', 'Max']].map(([v, l]) =>
              <button key={v} className={speed === v ? 'on' : ''} onClick={() => control('speed', { speed: v })}>{l}</button>)}</div>
          </div>
        ) : (
          <div className="panel actions">
            <div className="panel-head"><span className="label" style={{ fontSize: 12 }}>{board ? `${board.what === 'main' ? 'Main' : 'Strike'} Phase · your options` : boardPick ? 'Your choice' : over ? 'Match over' : 'Waiting'}</span>
              {left != null && <span className={`timer ${left < 15 ? 'low' : ''}`} title="Time left for this choice. When it runs out, the safe choice is made for you.">{Math.ceil(left)}s</span>}</div>
            {dropped && !over && <div className="acts-hint" style={{ color: '#ffb3bd' }}>Connection lost. Reconnecting…</div>}
            <div className="list">
              {boardPick && <div className="pick-prompt"><h4>{boardPick.text || 'Choose'}</h4>
                <div className="acts-hint">{ANDROID ? 'Tap' : 'Click'} one of the glowing cards on the board.</div>
                {boardPick.options.filter((o) => !onTable(o)).map((o, i) => <button key={i} className="act" onClick={() => answer(o)}><span>{o.label}</span></button>)}
                <button className="btn sm ghost" onClick={() => setPickList(true)}>Show the choices as cards</button></div>}
              {!board && !boardPick && !over && <div className="waiting"><i />{decision ? 'Make your choice on the board' : `${names[1 - me]} is thinking…`}</div>}
              {board?.what === 'strike' && <div className="acts-hint">{attackers.length
                ? `${attackers.length} attacker${attackers.length > 1 ? 's' : ''}: ${total} ATK. Now click a target, or click an attacker again to drop it.`
                : attackOpts.length ? 'Click your glowing Entities to choose attackers, then click a target.' : 'None of your Entities can attack now.'}</div>}
              {matchingAttacks.map((o, i) => <button key={'a' + i} className="act attack" onClick={() => answer(o)}><span>{o.label}</span></button>)}
              {board?.what === 'main' && !listed.length && handSel == null && <div className="acts-hint">Nothing in your hand can be played yet (your Sparr Level is too low, or your Field is full). End the Main Phase when you are ready.</div>}
              {handSel != null && <div className="acts-hint">Click one of your Entities (glowing green) to mutate it with {P.hand?.[handSel]?.name}.</div>}
              {listed.map((o, i) => {
                const d = lookup(o.name) || lookup(o.label.replace(/^(Cast|Summon|Revive|Counter Summon) /, '').replace(/'s effect$/, ''));
                return <button key={i} className={`act ${handSel != null && o.hand === handSel ? 'hl' : ''}`} onClick={() => answer(o)} onMouseEnter={() => d && setInspect({ def: d })}>
                  {d && <img src={icon(d.type)} alt="" />}<span>{o.label}</span><span className="k">{o.kind}</span></button>;
              })}
            </div>
          </div>
        )}
        <div className="panel log"><div className="panel-head"><span className="label" style={{ fontSize: 12 }}>Match log</span></div>
          <div className="lines" ref={logRef}>{view.log.map((l, i) => <LogLine key={i} line={l} names={names} me={watch ? -1 : me} />)}</div></div>
        {!watch && <button className="btn sparr endbtn" disabled={!endOpt} onClick={() => endOpt && answer(endOpt)}>
          {board?.what === 'strike' ? 'End turn ➜' : board?.what === 'main' ? 'End Main Phase ➜' : 'Waiting…'}</button>}
        {!watch && !over && <div className="left-tools"><button className="btn sm ghost menu-btn" onClick={concede}>Concede</button></div>}
      </aside>

      <div className={`banner ${banner ? 'on' : ''}`}>
        {over && <div className="inner">
          <div className={`display ${watch || won ? '' : 'lose'}`}>{watch ? (over.winner == null ? 'Draw' : `${names[over.winner]} wins`) : over.winner == null ? 'Draw' : won ? 'Victory' : 'Defeat'}</div>
          <div className="sub">{REASON[over.reason || ''] || over.reason}</div>
          <div className="stats">Turn {view.turn} · {view.players[me].life.length} of your Life Cards left · {view.players[1 - me].life.length} of theirs</div>
          <div style={{ display: 'flex', gap: 12 }}><button className="btn sparr" onClick={rematch}>{watch ? 'Run again' : net ? 'Play again' : 'Rematch'}</button>
            <button className="btn ghost" onClick={() => setBanner(false)}>See the board</button>{!net && <button className="btn ghost" onClick={leave}>Main menu</button>}</div>
        </div>}
      </div>
      {over && !banner && <button className="btn sparr" style={{ position: 'fixed', left: '50%', top: 12, translate: '-50% 0', zIndex: 90 }} onClick={() => setBanner(true)}>Match over · results</button>}
    </div>
  );
}

function Plate({ name, p, active, art, color, sub, deck }: { name: string; p: View['players'][0]; active: boolean; art: string; color: string; sub?: string; deck?: string }) {
  return (
    <div className={`panel plate ${active ? 'active' : ''}`} style={{ ['--pc' as string]: color }}>
      <div className="ava" style={{ backgroundImage: `url(/assets/brand/${art}.webp)` }} />
      <div style={{ flex: 1 }}><b>{name}</b><small>{p.handCount} in hand · {p.deck} in deck{sub ? ` · ${cap(sub)}` : ''}{deck ? ` · ${deck}` : ''}</small>
        <div className="lifegems">{[0, 1, 2, 3].map((k) => <i key={k} className={k < p.life.length ? '' : 'lost'} />)}</div></div>
    </div>
  );
}

function OptButton({ o, onClick, onInspect }: { o: Option; onClick: () => void; onInspect: (n?: string | null) => void }) {
  const d = lookup(o.name || o.card);
  if (d && ['card', 'entity', 'summon', 'rune', 'revive', 'counter', 'mutate', 'charge', 'ability'].includes(o.kind))
    return <button className="opt-card" onClick={onClick} onMouseEnter={() => onInspect(d.name)}><CardFace def={d} /></button>;
  return <button className={`btn sm ${o.kind === 'pass' ? 'ghost' : ''}`} onClick={onClick}>{o.label}</button>;
}

function ChoiceDialog({ d, hidden, setHidden, answer, names, me, onInspect, left }: {
  d: Decision; hidden: boolean; setHidden: (h: boolean) => void; answer: (o: Option) => void; names: string[]; me: number; onInspect: (n?: string | null) => void;
  left: number | null;
}) {
  if (hidden) return <div className="panel choice min"><button className="btn sm sparr" onClick={() => setHidden(false)}>Show the choice</button></div>;
  let title = '', sub: ReactNode = '', body: ReactNode;
  const P = d.view.players[me];
  if (d.what === 'mulligan') {
    title = 'Your opening hand'; sub = 'Keep these six cards, or shuffle them back and draw six new ones (up to 2 mulligans).';
    body = <>
      <div className="opts">{(P.hand || []).map((c) => <div key={c.uid} className="opt-card"><CardFace name={c.rulesName} onMouseEnter={() => onInspect(c.rulesName)} /></div>)}</div>
      <div className="row"><button className="btn sparr" onClick={() => answer(d.options[0])}>Keep hand</button><button className="btn ghost" onClick={() => answer(d.options[1])}>Mulligan</button></div></>;
  } else if (d.what === 'discard') {
    title = 'Discard a card'; sub = 'Your hand is over 9 cards at the end of the turn. Choose one to send to the Graveyard.';
    body = <div className="opts">{d.options.map((o, i) => <OptButton key={i} o={o} onClick={() => answer(o)} onInspect={onInspect} />)}</div>;
  } else if (d.what === 'respond' || d.what === 'counter') {
    title = d.what === 'respond' ? 'You are attacked' : 'Counter Summon?';
    sub = d.what === 'respond' ? 'Respond with a Counter Summon, or let the attack happen.' : `${names[1 - me]} ${d.when === 'strike' ? 'is in the Strike Phase' : 'just acted'}. You may play a Counter Summon now.`;
    body = <div className="row">{d.options.map((o, i) => <OptButton key={i} o={o} onClick={() => answer(o)} onInspect={onInspect} />)}</div>;
  } else {
    title = d.text || 'Choose'; sub = '';
    const cards = d.options.every((o) => o.kind === 'card' || o.kind === 'entity' || o.kind === 'life');
    body = cards
      ? <div className="opts">{d.options.map((o, i) => o.kind === 'life'
        ? <button key={i} className="opt-card" onClick={() => answer(o)}>{/face down/.test(o.label) ? <CardBack /> : <CardFace name={o.label.replace(/^Life Card /, '')} />}
          <span>{o.owner === me ? 'Your' : `${names[o.owner ?? 1 - me]}'s`} Life Card {(o.pos ?? o.index ?? 0) + 1}</span></button>
        : <OptButton key={i} o={o} onClick={() => answer(o)} onInspect={onInspect} />)}</div>
      : <div className="row">{d.options.map((o, i) => <OptButton key={i} o={o} onClick={() => answer(o)} onInspect={onInspect} />)}</div>;
  }
  return (
    <div className="panel choice">
      <div className="tools"><h3>{title}</h3>{left != null && <span className={`timer ${left < 15 ? 'low' : ''}`}>{Math.ceil(left)}s</span>}
        <button className="btn sm ghost" onClick={() => setHidden(true)}>Look at the board</button></div>
      {sub && <div className="sub">{sub}</div>}
      {body}
    </div>
  );
}

function LogLine({ line, names, me }: { line: string; names: string[]; me: number }) {
  const who = (p: string) => (+p === me ? 'You' : names[+p]);
  if (line.startsWith('---')) { const m = line.match(/Turn (\d+): Player (\d)/); return m ? <div className="turn">Turn {m[1]} · {who(m[2])}</div> : null; }
  const l = line.trim().replace(/\['?([^\]]*?)'?\]/g, (_, s) => s.split("', '").join(' + ')).replace('attacks ent with', 'attacks an Entity with')
    .replace('attacks life with', 'attacks a Life Card with').replace('attacks own with', 'attacks its own Entity with');
  const m = l.match(/^P(\d) (.*)$/);
  if (!m) return <div>{l}</div>;
  const p = m[1], rest = m[2];
  const cls = +p === me ? 'you' : 'them';
  const s = rest.replace(/ slain$/, ' is slain').replace(/^life card shattered: (.*)$/, 'Life Card $1 is shattered').replace(/^uses ability (\w+)/, (_, a) => `uses ${cap(a)}'s effect`);
  const mine = +p === me;
  const verb = mine ? s.replace(/^(summons|mutates|attacks|plays|uses|responds|charges|revives|draws|casts)\b/, (v) => v.replace(/s$/, '')) : s;
  const possessive = /^(.*) is slain$|^Life Card/.test(s);
  return <div><span className={cls}>{possessive ? (mine ? 'Your' : `${names[+p]}'s`) : who(p)}</span> {verb}</div>;
}

export { ENTITY };
