import { useState } from 'react';
import { card, validate, icon, type Deck, type OnlineMatch, type Remote } from '../api';
import { CardFace } from '../ui/Card';
import { findDeck, loadSettings, type DeckStore, type Screen } from '../App';
import './setup.css';

export interface MatchConfig {
  nonce: number; mode: 'solo' | 'watch' | 'online'; decks: [Deck | null, Deck | null];
  online?: OnlineMatch & { remote: Remote };      // a friend's game: already made by the host's game server
  difficulty?: string; bots?: [string, string]; speed: string; first: number | null; manualCharge: boolean; name: string;
}

const LEVELS = [
  ['easy', 'Easy', 'Greedy: plays its best card each turn'],
  ['normal', 'Normal', 'Careful: weighs every attack before it swings'],
  ['hard', 'Hard', 'Spike: thinks ahead through whole turns'],
] as const;
const SPEEDS = [['slow', 'Slow'], ['normal', 'Normal'], ['fast', 'Fast'], ['instant', 'Instant']] as const;

function DeckPicker({ store, value, onChange, allowRandom, label }: { store: DeckStore; value: string; onChange: (id: string) => void; allowRandom?: boolean; label: string }) {
  const all = [...store.decks.map((d) => ({ d, mine: true })), ...store.starters.map((d) => ({ d, mine: false }))];
  return (
    <div className="picker">
      <div className="label picker-title">{label}</div>
      <div className="deck-grid">
        {allowRandom && <button className={`deck-tile ${value === 'random' ? 'on' : ''}`} onClick={() => onChange('random')}>
          <div className="card card-back deck-cover" /><b>Random starter</b><small className="muted">A surprise each match</small></button>}
        {all.map(({ d, mine }) => {
          const ok = validate(d.cards).ok;
          const cover = Object.keys(d.cards).map(card).filter((c) => c && c.type !== 'SPARR').sort((a, b) => (b!.level ?? 0) - (a!.level ?? 0))[0];
          return (
            <button key={d.id} className={`deck-tile ${value === d.id ? 'on' : ''} ${ok ? '' : 'illegal'}`} disabled={!ok} onClick={() => onChange(d.id!)}
              title={ok ? '' : 'This deck is not legal yet: finish it in the Deck Builder'}>
              {cover ? <CardFace def={cover} className="deck-cover" /> : <div className="card card-back deck-cover" />}
              <b>{d.name}</b><small className="muted">{mine ? 'Your deck' : 'Starter deck'}{ok ? '' : ' · not legal'}</small>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function MatchSetup({ mode, go, store }: { mode: 'solo' | 'watch'; go: (s: Screen) => void; store: DeckStore }) {
  const st = loadSettings();
  const firstLegal = [...store.decks, ...store.starters].find((d) => validate(d.cards).ok)?.id || 'starter:0';
  const [mine, setMine] = useState(validate(findDeck(store, store.active)?.cards || {}).ok ? store.active : firstLegal);
  const [theirs, setTheirs] = useState('random');
  const [diff, setDiff] = useState(localStorage.getItem('ignaris.difficulty') || 'normal');
  const [bots, setBots] = useState<[string, string]>(['normal', 'hard']);
  const [speed, setSpeed] = useState(st.speed || 'normal');
  const [first, setFirst] = useState<number | null>(null);
  const pick = (id: string) => (id === 'random' ? null : findDeck(store, id) || null);

  const start = () => {
    if (mode === 'solo') { store.setActive(mine); localStorage.setItem('ignaris.difficulty', diff); }
    go({ name: 'match', config: { nonce: Date.now(), mode, decks: [pick(mine), pick(theirs)], difficulty: diff, bots, speed, first, manualCharge: st.manualCharge, name: st.playerName } });
  };

  return (
    <div className="setup-screen">
      <div className={`setup-bg ${mode}`} />
      <header className="screen-top">
        <button className="btn sm ghost back-btn" onClick={() => go({ name: 'menu' })}>← Main menu</button>
        <div className="display title">{mode === 'solo' ? 'Play vs AI' : 'Watch Bots Battle'}</div>
        <div className="spacer" />
        <button className="btn sm ghost" onClick={() => go({ name: 'decks' })}>Deck Builder</button>
      </header>
      <main className="setup-body">
        <section className="panel setup-col">
          {mode === 'solo'
            ? <DeckPicker store={store} value={mine} onChange={setMine} label="Your deck" />
            : <DeckPicker store={store} value={mine} onChange={setMine} label="Left bot's deck" allowRandom />}
          {mode === 'watch' && <BotLevel value={bots[0]} onChange={(b) => setBots([b, bots[1]])} title="Left bot" />}
        </section>
        <section className="panel setup-col">
          <DeckPicker store={store} value={theirs} onChange={setTheirs} label={mode === 'solo' ? "Opponent's deck" : "Right bot's deck"} allowRandom />
          {mode === 'solo' ? <BotLevel value={diff} onChange={setDiff} title="Difficulty" /> : <BotLevel value={bots[1]} onChange={(b) => setBots([bots[0], b])} title="Right bot" />}
        </section>
      </main>
      <footer className="setup-foot">
        <div className="opt"><span className="label">Who goes first</span>
          <div className="seg">{[[null, 'Random'], [0, mode === 'solo' ? 'You' : 'Left'], [1, mode === 'solo' ? 'AI' : 'Right']].map(([v, l]) =>
            <button key={String(l)} className={first === v ? 'on' : ''} onClick={() => setFirst(v as number | null)}>{l}</button>)}</div></div>
        <div className="opt"><span className="label">{mode === 'solo' ? 'AI speed' : 'Speed'}</span>
          <div className="seg">{SPEEDS.map(([v, l]) => <button key={v} className={speed === v ? 'on' : ''} onClick={() => setSpeed(v)}>{l}</button>)}</div></div>
        <div className="spacer" />
        <button className="btn sparr start-btn" disabled={mode === 'solo' && mine === 'random'} onClick={start}>{mode === 'solo' ? 'Battle ➜' : 'Start battle ➜'}</button>
      </footer>
    </div>
  );
}

function BotLevel({ value, onChange, title }: { value: string; onChange: (v: string) => void; title: string }) {
  return (
    <div className="levels">
      <div className="label picker-title">{title}</div>
      {LEVELS.map(([v, l, d]) => (
        <button key={v} className={`level-btn ${value === v ? 'on' : ''}`} onClick={() => onChange(v)}>
          <img className="emblem" src={icon(v === 'easy' ? 'symbiote' : v === 'normal' ? 'warrior' : 'beast')} alt="" />
          <div><b className="label">{l}</b><small className="muted">{d}</small></div>
        </button>
      ))}
    </div>
  );
}
