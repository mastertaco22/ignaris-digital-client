import { useEffect, useRef, useState } from 'react';
import { catalog, icon, card, validate, TYPES } from '../api';
import { CardFace, Shards } from '../ui/Card';
import { findDeck, loadSettings, saveSettings, type DeckStore, type Screen, type Settings } from '../App';
import './menu.css';

export function MainMenu({ go, store }: { go: (s: Screen) => void; store: DeckStore }) {
  const art = useRef<HTMLDivElement>(null), fan = useRef<HTMLDivElement>(null);
  const [settings, setSettings] = useState<Settings>(loadSettings());
  const [showSettings, setShowSettings] = useState(false);
  const deck = findDeck(store, store.active) || store.starters[0];
  const v = deck ? validate(deck.cards) : null;
  const total = deck ? Object.values(deck.cards).reduce((a, b) => a + b, 0) : 0;
  const byType = Object.fromEntries(TYPES.map((t) => [t, 0])) as Record<string, number>;
  if (deck) for (const [k, n] of Object.entries(deck.cards)) byType[card(k)?.type || 'SPARR'] += n;
  const cover = deck && Object.keys(deck.cards).map(card).filter((c) => c && c.type !== 'SPARR').sort((a, b) => (b!.level ?? 0) - (a!.level ?? 0))[0];

  useEffect(() => {
    const move = (e: PointerEvent) => {
      const x = e.clientX / innerWidth - 0.5, y = e.clientY / innerHeight - 0.5;
      if (art.current) art.current.style.translate = `${-x * 18}px ${-y * 12}px`;
      fan.current?.querySelectorAll<HTMLElement>('.card').forEach((c) => { c.style.setProperty('--ry', `${x * 14}deg`); c.style.setProperty('--rx', `${-y * 10}deg`); });
    };
    addEventListener('pointermove', move); return () => removeEventListener('pointermove', move);
  }, []);
  const set = (s: Partial<Settings>) => { const n = { ...settings, ...s }; setSettings(n); saveSettings(n); };
  const es = catalog().sets.find((s) => /echo/i.test(s.name));

  return (
    <div className="stage menu-screen">
      <div className="keyart" ref={art} /><div className="core-glow" /><div className="burst" /><div className="shade" />
      <Shards n={55} />
      <header className="topbar">
        <div className="spacer" />
        <div className="profile" title="Your name" onClick={() => setShowSettings(true)}>
          <div className="avatar" />
          <div><b>{settings.playerName}</b><small>{store.decks.length} deck{store.decks.length === 1 ? '' : 's'} built</small></div>
        </div>
        <button className="icon-btn" title="Settings" aria-label="Settings" onClick={() => setShowSettings(true)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="12" cy="12" r="3.2" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></svg>
        </button>
        {window.ignarisDesktop && <button className="icon-btn" title="Quit" aria-label="Quit" onClick={() => window.ignarisDesktop!.quit()}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M6 6l12 12M18 6 6 18" /></svg></button>}
      </header>

      <section className="left">
        <img className="logo" src="/assets/brand/logos/ignaris.webp" alt="Ignaris Trading Card Game" />
        <h2 className="display tagline">Summon <span>•</span> Mutate <span>•</span> Unleash <span>•</span> Conquer</h2>
        <nav className="menu">
          <button className="mi primary" style={{ ['--i' as string]: 0, ['--t' as string]: 'var(--beast)' }} onClick={() => go({ name: 'setup', mode: 'solo' })}>
            <img className="emblem" src={icon('beast')} alt="" /><div><div className="display">Play vs AI</div><small>Easy · Normal · Hard: the playtester's bots, no peeking</small></div><span className="go">➜</span></button>
          <button className="mi" style={{ ['--i' as string]: 1, ['--t' as string]: 'var(--lord)' }} onClick={() => go({ name: 'setup', mode: 'watch' })}>
            <img className="emblem" src={icon('lord')} alt="" /><div><div className="display">Watch Bots Battle</div><small>Pick two decks and two bots, set the speed</small></div><span className="go">➜</span></button>
          <button className="mi" style={{ ['--i' as string]: 2, ['--t' as string]: 'var(--sparr)' }} onClick={() => go({ name: 'online' })}>
            <img className="emblem" src={icon('sparr')} alt="" /><div><div className="display">Play a Friend</div><small>Host a game and send the code, or join with your friend's code</small></div><span className="go">➜</span></button>
          <div className="row2">
            <button className="mi" style={{ ['--i' as string]: 3, ['--t' as string]: 'var(--symbiote)' }} onClick={() => go({ name: 'decks' })}>
              <img className="emblem" src={icon('symbiote')} alt="" /><div><div className="display">Deck Builder</div><small>Build &amp; validate</small></div></button>
            <button className="mi" style={{ ['--i' as string]: 4, ['--t' as string]: 'var(--rune)' }} onClick={() => go({ name: 'collection' })}>
              <img className="emblem" src={icon('rune')} alt="" /><div><div className="display">Collection</div><small>All {catalog().cards.length} cards</small></div></button>
          </div>
        </nav>
      </section>

      <div className="fan" ref={fan}>{['Grillian', 'Watunga', 'Wretch'].map((n) => <CardFace key={n} name={n} small={false} />)}</div>

      <footer className="bottom">
        {deck && <div className="panel deck-panel" onClick={() => go({ name: 'decks' })} title="Open in the Deck Builder">
          <div className="row">{cover && <CardFace def={cover} className="mini" />}
            <div style={{ flex: 1 }}><small className="muted label" style={{ fontSize: 11 }}>Active deck</small><br /><b>{deck.name}</b></div>
            <span className={v?.ok ? 'ok' : 'bad'}>{v?.ok ? '✔ Legal' : '✖ Not legal'}</span></div>
          <div className="bar">{TYPES.map((t) => <i key={t} style={{ width: `${(byType[t] / Math.max(total, 1)) * 100}%`, background: `var(--${t === 'SPARR' ? 'sparr' : t.toLowerCase()})` }} />)}</div>
        </div>}
        {es && <div className="panel set-panel">
          <div className="bg" />
          <img className="set-logo" src={'/assets/' + es.logo} alt={es.name} />
          <div className="txt"><b>{es.label}</b><p>{catalog().cards.filter((c) => c.set === es.slug).length} {es.name} cards join the game. Every one playable now.</p>
            <button className="btn sm" onClick={() => go({ name: 'collection' })}>Browse cards</button></div>
        </div>}
      </footer>
      <div className="version"><img className="htcg" src="/assets/brand/logos/htcg-tag.webp" alt="HTCG" />Ignaris Digital · build {__BUILD__}</div>
      <div className="curtain" />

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
