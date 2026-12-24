import { useEffect, useState } from 'react';
import { api, setCatalog, type Catalog, type Deck } from './api';
import { MainMenu } from './screens/MainMenu';
import { MatchSetup, type MatchConfig } from './screens/MatchSetup';
import { MatchScreen } from './screens/Match';
import { DeckBuilder } from './screens/DeckBuilder';
import { Online } from './screens/Online';

export type Screen =
  | { name: 'menu' } | { name: 'setup'; mode: 'solo' | 'watch' } | { name: 'match'; config: MatchConfig }
  | { name: 'decks' } | { name: 'collection'; type?: string } | { name: 'online' };

export interface Settings { playerName: string; manualCharge: boolean; speed: string }
const SETTINGS_KEY = 'ignaris.settings.v1';
export const loadSettings = (): Settings => ({ playerName: 'Summoner', manualCharge: false, speed: 'normal', ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}') });
export const saveSettings = (s: Settings) => localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));

export interface DeckStore { starters: Deck[]; decks: Deck[]; save(decks: Deck[]): void; active: string; setActive(id: string): void }

export function App() {
  const [cat, setCat] = useState<Catalog | null>(null);
  const [err, setErr] = useState('');
  const [screen, go] = useState<Screen>({ name: 'menu' });
  const [starters, setStarters] = useState<Deck[]>([]);
  const [decks, setDecks] = useState<Deck[]>([]);
  const [active, setActiveState] = useState(localStorage.getItem('ignaris.activeDeck') || 'starter:0');

  useEffect(() => {
    Promise.all([api.catalog(), api.decks()])
      .then(([c, d]) => {
        setCatalog(c); setCat(c);
        setStarters(d.starters.map((x, i) => ({ ...x, id: `starter:${i}` })));
        setDecks(d.decks);
      })
      .catch((e) => setErr(String(e.message || e)));
  }, []);

  const store: DeckStore = {
    starters, decks, active,
    save: (ds) => { setDecks(ds); api.saveDecks(ds).catch((e) => console.error(e)); },
    setActive: (id) => { setActiveState(id); localStorage.setItem('ignaris.activeDeck', id); },
  };

  if (err) return <div className="boot"><div className="display">Ignaris</div><p>Could not reach the game server: {err}</p></div>;
  if (!cat) return <div className="boot logo-only"><img className="boot-logo" src="/assets/brand/logos/ignaris.webp" alt="Ignaris" /></div>;

  switch (screen.name) {
    case 'menu': return <MainMenu go={go} store={store} />;
    case 'setup': return <MatchSetup mode={screen.mode} go={go} store={store} />;
    case 'match': return <MatchScreen key={screen.config.nonce} config={screen.config} go={go} />;
    case 'decks': return <DeckBuilder go={go} store={store} collection={false} />;
    case 'collection': return <DeckBuilder key={screen.type || 'all'} go={go} store={store} collection type={screen.type} />;
    case 'online': return <Online go={go} store={store} />;
  }
}

export function findDeck(store: DeckStore, id: string): Deck | undefined {
  return [...store.starters, ...store.decks].find((d) => d.id === id);
}
