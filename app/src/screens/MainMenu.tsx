import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { catalog, icon, card, cap, validate, TYPES, type CardType } from '../api';
import { CardFace, Shards } from '../ui/Card';
import { TYPE_INFO, strongAgainst } from '../ui/typeinfo';
import { findDeck, loadSettings, saveSettings, type DeckStore, type Screen, type Settings } from '../App';
import './menu.css';

const FAN = ['Grillian', 'Watunga', 'Wretch'];
const tcol = (t: string) => `var(--${t === 'SPARR' ? 'sparr' : t.toLowerCase()})`;
const touch = typeof matchMedia !== 'undefined' && matchMedia('(pointer: coarse)').matches;

// The home screen's background: the prologue illustrations in story order, then the Groak vs Arantiko battle playmat.
// pos frames each picture beside the menu; core marks the Sparr core, which gets the glow and light rays.
const SLIDES: { src: string; pos: string; origin: string; core?: boolean; size?: string; fade?: boolean }[] = [
  { src: 'art/prologue-1.webp', pos: '55% 50%', origin: '55% 50%' },
  { src: 'art/prologue-2.webp', pos: '62% 40%', origin: '62% 45%', core: true },
  { src: 'art/prologue-3.webp', pos: '60% 35%', origin: '60% 40%' },
  { src: 'art/prologue-4.webp', pos: '45% 50%', origin: '70% 55%' },
  // the playmat is wide: Arantiko fills its left half, so it slides right to stand beside the menu, its left edge fading out
  { src: 'mats/battle-playmat.webp', pos: 'var(--shift) 50%', origin: '60% 50%', size: 'auto 100%', fade: true },
];
const SLIDE_MS = 9000;

export function MainMenu({ go, store }: { go: (s: Screen) => void; store: DeckStore }) {
  const art = useRef<HTMLDivElement>(null), fan = useRef<HTMLDivElement>(null);
  const [settings, setSettings] = useState<Settings>(loadSettings());
  const [showSettings, setShowSettings] = useState(false);
  const [info, setInfo] = useState<string | null>(null);             // the fan card whose type is explained
  const deck = findDeck(store, store.active) || store.starters[0];
  const v = deck ? validate(deck.cards) : null;
  const total = deck ? Object.values(deck.cards).reduce((a, b) => a + b, 0) : 0;
  const byType = Object.fromEntries(TYPES.map((t) => [t, 0])) as Record<string, number>;
  if (deck) for (const [k, n] of Object.entries(deck.cards)) byType[card(k)?.type || 'SPARR'] += n;
  const cover = deck && Object.keys(deck.cards).map(card).filter((c) => c && c.type !== 'SPARR').sort((a, b) => (b!.level ?? 0) - (a!.level ?? 0))[0];
  const cards = catalog().cards;
  const es = catalog().sets.find((s) => /echo/i.test(s.name));

  const [slide, setSlide] = useState(0);
  useEffect(() => {                                                  // the background cycles through the lore art
    SLIDES.forEach((s) => { new Image().src = `/assets/brand/${s.src}`; });
    const t = setInterval(() => setSlide((i) => (i + 1) % SLIDES.length), SLIDE_MS);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const move = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return;
      const x = e.clientX / innerWidth - 0.5, y = e.clientY / innerHeight - 0.5;
      if (art.current) art.current.style.translate = `${-x * 22}px ${-y * 14}px`;
      fan.current?.querySelectorAll<HTMLElement>('.card').forEach((c) => { c.style.setProperty('--ry', `${x * 14}deg`); c.style.setProperty('--rx', `${-y * 10}deg`); });
    };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setInfo(null); setShowSettings(false); } };
    addEventListener('pointermove', move); addEventListener('keydown', key);
    return () => { removeEventListener('pointermove', move); removeEventListener('keydown', key); };
  }, []);
  const set = (s: Partial<Settings>) => { const n = { ...settings, ...s }; setSettings(n); saveSettings(n); };
  const tile = (i: number, t: string, img: string): CSSProperties => ({ ['--i' as string]: i, ['--t' as string]: t, ['--img' as string]: `url('/assets/brand/${img}')` });

  return (
    <div className={`stage menu-screen ${SLIDES[slide].core ? 'core' : ''}`}>
      <div className="keyart" ref={art}>
        {SLIDES.map((s, i) => <div key={s.src} className={`slide ${i === slide ? 'on' : ''}`}
          style={{ backgroundImage: `url('/assets/brand/${s.src}')`, backgroundPosition: s.pos, backgroundSize: s.size, ['--o' as string]: s.origin, ['--shift' as string]: '24vw' }}
          data-fade={s.fade ? '' : undefined} />)}
      </div><div className="core-glow" /><div className="burst" /><div className="shade" />
      <Shards n={55} /><div className="embers">{Array.from({ length: 18 }, (_, i) => <i key={i} style={{ ['--k' as string]: i }} />)}</div>

      {/* ---------- HUD ---------- */}
      <header className="hud">
        <img className="hud-logo" src="/assets/brand/logos/ignaris.webp" alt="Ignaris Trading Card Game" />
        <div className="hud-spacer" />
        <div className="hud-chip" title="Cards in the game"><img src={icon('sparr')} alt="" /><b>{cards.length}</b><small>cards</small></div>
        <button className="plate" title="Your name" onClick={() => setShowSettings(true)}>
          <span className="avatar"><span /></span>
          <span className="plate-txt"><b>{settings.playerName}</b><small>{store.decks.length} deck{store.decks.length === 1 ? '' : 's'} built</small></span>
        </button>
        <button className="hexbtn" title="Settings" aria-label="Settings" onClick={() => setShowSettings(true)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="3.2" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></svg>
        </button>
        {window.ignarisDesktop && <button className="hexbtn" title="Quit" aria-label="Quit" onClick={() => window.ignarisDesktop!.quit()}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M6 6l12 12M18 6 6 18" /></svg></button>}
      </header>

      {/* ---------- game modes ---------- */}
      <section className="modes">
        <button className="tile hero" style={tile(0, 'var(--sparr)', 'volox.webp')} onClick={() => go({ name: 'setup', mode: 'solo' })}>
          <span className="tile-in"><span className="tile-art" /><span className="sheen" />
            <span className="tag">Solo</span>
            <span className="tile-txt"><span className="display">Player vs Bot</span><small>Easy · Normal · Hard</small></span>
            <span className="play"><span>Play</span><svg viewBox="0 0 24 24"><path d="M7 4l13 8-13 8z" /></svg></span>
          </span>
        </button>
        <div className="tile-row">
          <button className="tile" style={tile(1, 'var(--lord)', 'kerugel.webp')} onClick={() => go({ name: 'setup', mode: 'watch' })}>
            <span className="tile-in"><span className="tile-art" /><span className="sheen" />
              <span className="tag">Watch</span>
              <span className="tile-txt"><span className="display">Bot vs Bot</span><small>Two bots battle it out</small></span></span>
          </button>
          <button className="tile" style={tile(2, 'var(--rune)', 'art/prologue-1.webp')} onClick={() => go({ name: 'online' })}>
            <span className="tile-in"><span className="tile-art" /><span className="sheen" />
              <span className="tag">Versus</span>
              <span className="tile-txt"><span className="display">Play a Friend</span><small>Share a code</small></span></span>
          </button>
        </div>
      </section>

      {/* ---------- the three card types ---------- */}
      <div className="fan" ref={fan}>
        {FAN.map((n) => <CardFace key={n} name={n} small={false} onClick={() => setInfo(n)} title="What is this card type?" />)}
      </div>
      <div className="fan-hint"><span className="ping" />{touch ? 'Tap' : 'Click'} a card to learn its type</div>

      {/* ---------- dock ---------- */}
      <nav className="dock">
        <button className="dock-btn" style={{ ['--t' as string]: 'var(--symbiote)' }} onClick={() => go({ name: 'decks' })}>
          <img src={icon('symbiote')} alt="" /><span>Decks</span></button>
        <button className="dock-btn" style={{ ['--t' as string]: 'var(--rune)' }} onClick={() => go({ name: 'collection' })}>
          <img src={icon('rune')} alt="" /><span>Collection</span>
          {es && <em className="new" title={`${es.name}: ${cards.filter((c) => c.set === es.slug).length} new cards`}>New</em>}</button>
        {deck && <button className="loadout" onClick={() => go({ name: 'decks' })} title="Open in the Deck Builder">
          {cover && <CardFace def={cover} className="mini" />}
          <span className="lo-txt"><small>Active deck</small><b>{deck.name}</b>
            <span className="bar">{TYPES.map((t) => <i key={t} style={{ width: `${(byType[t] / Math.max(total, 1)) * 100}%`, background: tcol(t) }} />)}</span></span>
          <span className={v?.ok ? 'ok' : 'bad'}>{v?.ok ? '✔' : '✖'}</span>
        </button>}
      </nav>
      <div className="version">Ignaris TCG Digital · build {__BUILD__}</div>
      <div className="curtain" />

      {info && <TypeCard name={info} onClose={() => setInfo(null)} onBrowse={(t) => go({ name: 'collection', type: t })} />}

      {showSettings && <div className="modal-bg" onClick={() => setShowSettings(false)}>
        <div className="panel modal" onClick={(e) => e.stopPropagation()}>
          <div className="display" style={{ fontSize: 34 }}>Settings</div>
          <label className="field-row"><span className="label">Your name</span>
            <input className="input" value={settings.playerName} maxLength={24} onChange={(e) => set({ playerName: e.target.value || 'Summoner' })} /></label>
          <label className="field-row check"><input type="checkbox" checked={!settings.manualCharge} onChange={(e) => set({ manualCharge: !e.target.checked })} />
            <span>Charge Sparr cards automatically <small className="muted">(recommended; off: you charge each one yourself in the Main Phase)</small></span></label>
          {window.ignarisDesktop && <button className="btn sm ghost" onClick={() => window.ignarisDesktop!.toggleFullscreen()}>Toggle full screen (F11)</button>}
          <button className="btn sparr" onClick={() => setShowSettings(false)}>Done</button>
        </div>
      </div>}
    </div>
  );
}

/** The card enlarged, with its type explained in the rulebook's words. */
function TypeCard({ name, onClose, onBrowse }: { name: string; onClose: () => void; onBrowse: (t: CardType) => void }) {
  const c = card(name);
  if (!c) return null;
  const t = c.type as CardType, ti = TYPE_INFO[t], strong = strongAgainst(t);
  const count = catalog().cards.filter((x) => x.type === t).length;
  return (
    <div className="codex-bg" onClick={onClose}>
      <div className="codex" style={{ ['--t' as string]: tcol(t) }} onClick={(e) => e.stopPropagation()} role="dialog" aria-label={`${cap(t)} cards`}>
        <button className="codex-x" onClick={onClose} aria-label="Close">✕</button>
        <div className="codex-card"><CardFace def={c} small={false} /></div>
        <div className="codex-body">
          <div className="kicker">Card type · {ti.kind}</div>
          <div className="codex-title"><img src={icon(t)} alt="" /><span className="display">{ti.plural}</span></div>
          <p className="lead">{ti.lead}</p>
          {ti.weakTo && strong && <div className="cycle">
            <div className="vs weak"><img src={icon(ti.weakTo)} alt="" /><span><small>Weak to</small><b>{TYPE_INFO[ti.weakTo].plural}</b></span></div>
            <div className="vs strong"><img src={icon(strong)} alt="" /><span><small>Strong against</small><b>{TYPE_INFO[strong].plural}</b></span></div>
          </div>}
          <ul>{ti.points.map((p) => <li key={p}>{p}</li>)}</ul>
          <div className="codex-foot"><small>{ti.pages}</small><span className="spacer" />
            <button className="btn sm ghost" onClick={onClose}>Close</button>
            <button className="btn sm sparr" onClick={() => onBrowse(t)}>See all {count} {ti.plural}</button></div>
        </div>
      </div>
    </div>
  );
}
