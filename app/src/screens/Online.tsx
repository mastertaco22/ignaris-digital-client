// Play Online: connect to the online server, choose a name, then find a match (rated matchmaking) or play a friend in a
// private room with an invite code. The server pairs players and runs every match; this screen only asks and shows.
import { useEffect, useRef, useState } from 'react';
import { ApiError, card, online, validate, type Deck, type OnlineStatus } from '../api';
import { CardFace, Shards } from '../ui/Card';
import { findDeck, loadSettings, type DeckStore, type Screen } from '../App';
import './online.css';

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const REASON: Record<string, string> = { life_cards: 'Life Cards', concede: 'concession', timeout: 'opponent left', ancient_loop: 'Ancient loop', turn_limit: 'turn limit', deck_out: 'deck out' };

export function Online({ go, store }: { go: (s: Screen) => void; store: DeckStore }) {
  const [server, setServer] = useState(online.server());
  const [stage, setStage] = useState<'connect' | 'name' | 'lobby'>(online.server() ? (online.token() ? 'lobby' : 'name') : 'connect');
  const [st, setSt] = useState<OnlineStatus | null>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState(loadSettings().playerName === 'Summoner' ? '' : loadSettings().playerName);
  const [code, setCode] = useState('');
  const [board, setBoard] = useState<{ handle: string; rating: number; wins: number; losses: number }[]>([]);
  const legal = [...store.decks, ...store.starters].filter((d) => validate(d.cards).ok);
  const [deckId, setDeckId] = useState((legal.find((d) => d.id === store.active) || legal[0])?.id || '');
  const [found, setFound] = useState<OnlineStatus['match']>(null);
  const [copied, setCopied] = useState(false);
    const deck = findDeck(store, deckId) as Deck | undefined;
  const latest = useRef({ deck, st }); latest.current = { deck, st };      // the poll loop reads the current values

  // poll the server while in the lobby: queue time, the room, and the moment a match is made
  useEffect(() => {
    if (stage !== 'lobby') return;
    let alive = true, timer = 0;
    const tick = async () => {
      try {
        const s = await online.status(); if (!alive) return;
        setSt(s); setErr('');
        if (s.match && !found) { setFound(s.match); window.setTimeout(() => alive && enter(s.match!), 2600); return; }
      } catch (e) {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 401) { online.signOut(); setStage('name'); return; }
        setErr((e as Error).message);
      }
      timer = window.setTimeout(tick, 1500);
    };
    tick();
    online.leaderboard().then((b) => alive && setBoard(b.players)).catch(() => {});
    return () => { alive = false; clearTimeout(timer); };
  }, [stage]);

  const enter = (m: NonNullable<OnlineStatus['match']>) => {
    const { deck: d, st: s } = latest.current;
    go({ name: 'match', config: { nonce: Date.now(), mode: 'online', decks: [d || null, null], speed: 'normal', first: null, manualCharge: false,
      name: s?.profile.handle || '', online: { ...m, remote: online.remote(), rating: s?.profile.rating } } });
  };

  const act = async (what: string, body: Record<string, unknown> = {}) => {
    setBusy(true); setErr('');
    try { const s = await online.post(what, body); if (s?.profile) setSt(s); return s; }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  const withDeck = () => ({ deck: { name: deck?.name, cards: deck?.cards }, manualCharge: loadSettings().manualCharge });

  const connect = async () => {
    const base = server.trim().replace(/\/$/, '');
    if (!/^https?:\/\/[^\s/]+/.test(base)) return setErr('Enter the server address, starting with https://');
    setBusy(true); setErr('');
    try {
      const i = await online.info(base);
      if (i.app !== 'ignaris') throw new Error('That address is not an Ignaris server.');
      online.setServer(base); setStage(online.token() ? 'lobby' : 'name');
    } catch (e) { setErr((e as Error).message === 'Could not reach the server.' ? `Could not reach ${base}. Check the address and your connection.` : (e as Error).message); }
    finally { setBusy(false); }
  };
  const register = async () => {
    setBusy(true); setErr('');
    try { await online.register(name); setStage('lobby'); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const P = st?.profile;
  const searching = !!st?.queue, room = st?.room;

  return (
    <div className="online-screen">
      <div className="online-bg" /><Shards n={30} />
      <header className="screen-top">
        <button className="btn sm ghost back-btn" onClick={() => { if (searching || room) online.post('leave').catch(() => {}); go({ name: 'menu' }); }}>← Main menu</button>
        <div className="display title">Play Online</div>
        <div className="spacer" />
        {stage === 'lobby' && st && <div className="label muted pop">{st.online} online · {st.searching} searching · {st.playing} {st.playing === 1 ? 'match' : 'matches'} live</div>}
        {stage === 'lobby' && <button className="btn sm ghost" onClick={() => setStage('connect')}>Server</button>}
      </header>

      {stage === 'connect' && <div className="panel center-card">
        <div className="display" style={{ fontSize: 34 }}>Online server</div>
        <p className="muted">Online matches are played on an Ignaris server, which deals the cards and runs the rules for both players.
          Enter its address{online.defaultServer ? ', or keep the official one' : ''}.</p>
        <input className="input" value={server} placeholder="https://play.example.com" onChange={(e) => setServer(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && connect()} autoFocus />
        {err && <div className="err">{err}</div>}
        <div className="row"><button className="btn ghost sm" title="Two windows on this PC play each other: for trying online play without a server"
          onClick={() => setServer(location.origin)}>This computer (testing)</button>
          <button className="btn sparr" disabled={busy} onClick={connect}>{busy ? 'Connecting…' : 'Connect'}</button></div>
      </div>}

      {stage === 'name' && <div className="panel center-card">
        <div className="display" style={{ fontSize: 34 }}>Choose your name</div>
        <p className="muted">Other players see it with a number tag, like <b>{name || 'Arichi'}#4821</b>. You can change it later.</p>
        <input className="input" value={name} maxLength={20} placeholder="Your name" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && register()} autoFocus />
        {err && <div className="err">{err}</div>}
        <div className="row"><button className="btn ghost sm" onClick={() => setStage('connect')}>Change server</button>
          <button className="btn sparr" disabled={busy || name.trim().length < 2} onClick={register}>Enter the arena</button></div>
      </div>}

      {stage === 'lobby' && <main className="lobby">
        {/* ---------- profile ---------- */}
        <section className="panel prof">
          {P ? <>
            <div className="who"><div className="avatar" /><div><b className="handle">{P.name}<span>#{P.tag}</span></b>
              <small className="muted">Since {P.created}</small></div></div>
            <div className="rating"><div className="hex ring sparr" style={{ ['--size' as string]: '64px' }}><span>{P.rating}</span></div>
              <div><div className="label">Rating</div><small className="muted">{P.wins} W · {P.losses} L{P.draws ? ` · ${P.draws} D` : ''}</small></div></div>
            <div className="label sub-h">Recent matches</div>
            <div className="hist">{P.history.length ? P.history.map((h, i) => (
              <div key={i} className={`h ${h.result}`}><b>{h.result === 'win' ? 'Won' : h.result === 'loss' ? 'Lost' : 'Draw'}</b>
                <span>vs {h.opponent}<small>{h.deck} vs {h.opponentDeck} · {h.turns} turns · {REASON[h.reason] || h.reason}</small></span>
                <em>{h.private ? 'Friendly' : `${h.change >= 0 ? '+' : ''}${h.change}`}</em></div>))
              : <div className="muted" style={{ fontSize: 13 }}>No matches yet.</div>}</div>
          </> : <div className="muted">Connecting…</div>}
        </section>

        {/* ---------- play ---------- */}
        <section className="play">
          {st?.match && !found && <div className="panel rejoin"><b>You have a match in progress</b> against {st.match.opponent.handle}.
            <button className="btn sparr sm" onClick={() => enter(st.match!)}>Return to the match</button></div>}

          <div className="panel deckpick">
            <div className="label sub-h">Your deck</div>
            <div className="decks">{legal.map((d) => {
              const cover = Object.keys(d.cards).map(card).filter((c) => c && c.type !== 'SPARR').sort((a, b) => (b!.level ?? 0) - (a!.level ?? 0))[0];
              return <button key={d.id} className={`dk ${d.id === deckId ? 'on' : ''}`} disabled={searching || !!room} onClick={() => setDeckId(d.id!)}>
                {cover ? <CardFace def={cover} /> : <div className="card card-back" />}<b>{d.name}</b></button>;
            })}</div>
            {!legal.length && <div className="muted">Build a legal deck first (or use a starter).</div>}
          </div>

          <div className="modes">
            <div className={`panel mode ranked ${searching ? 'live' : ''}`}>
              <div className="display">Ranked match</div>
              <p className="muted">Meet a player near your rating. Wins and losses move your rating.</p>
              {searching ? <>
                <div className="search-anim"><i /><i /><i /></div>
                <div className="label">Searching… {clock(st!.queue!.waited)}</div>
                <button className="btn ghost sm" disabled={busy} onClick={() => act('leave')}>Cancel</button>
              </> : <button className="btn sparr" disabled={busy || !deck || !!room} onClick={() => act('queue', withDeck())}>Find a match</button>}
            </div>
            <div className={`panel mode friend ${room ? 'live' : ''}`}>
              <div className="display">Play a friend</div>
              <p className="muted">Private room: send your friend the code. Friendly matches don't change ratings.</p>
              {room ? <>
                <div className="code" title="Click to copy" onClick={() => { navigator.clipboard?.writeText(room.code); setCopied(true); setTimeout(() => setCopied(false), 1400); }}>{room.code}</div>
                <div className="label muted">{copied ? 'Copied' : 'Waiting for your friend… (click the code to copy it)'}</div>
                <button className="btn ghost sm" disabled={busy} onClick={() => act('leave')}>Close room</button>
              </> : <>
                <button className="btn" disabled={busy || !deck || searching} onClick={() => act('rooms', withDeck())}>Create a room</button>
                <div className="join"><input className="input" value={code} maxLength={8} placeholder="Friend's code" onChange={(e) => setCode(e.target.value.toUpperCase())}
                  onKeyDown={(e) => e.key === 'Enter' && code.length >= 6 && act('rooms/join', { ...withDeck(), code })} />
                  <button className="btn sm" disabled={busy || !deck || searching || code.length < 6} onClick={() => act('rooms/join', { ...withDeck(), code })}>Join</button></div>
              </>}
            </div>
          </div>
          {err && <div className="err">{err}</div>}
        </section>

        {/* ---------- leaderboard ---------- */}
        <section className="panel board">
          <div className="label sub-h">Leaderboard</div>
          {board.length ? board.map((b, i) => <div key={b.handle} className={`lb ${P && b.handle === P.handle ? 'me' : ''}`}>
            <span className="n">{i + 1}</span><b>{b.handle}</b><span className="r">{b.rating}</span></div>)
            : <div className="muted" style={{ fontSize: 13 }}>No ranked matches played yet.</div>}
        </section>
      </main>}

      {found && <div className="vs-splash">
        <div className="side me"><div className="display">{st?.profile.handle}</div><small>{st?.profile.rating} · {deck?.name}</small></div>
        <div className="vs display">VS</div>
        <div className="side them"><div className="display">{found.opponent.handle}</div><small>{found.opponent.rating} · {found.opponent.deck}</small></div>
      </div>}
    </div>
  );
}
