// Play a Friend, like Tabletop Simulator: one player hosts (their PC runs the match) and gets a share code; the other
// types the code in and joins. The code is the name of a free, temporary Cloudflare address for the host's PC, so neither
// player needs an account, a server or router settings. The host's game server deals the cards and runs the rules for
// both seats and sends each player only what their seat may see; this screen only asks and shows.
import { useEffect, useRef, useState } from 'react';
import { ApiError, card, codeToAddress, gameServer, validate, type Deck, type GameServer, type GameStatus, type OnlineMatch } from '../api';
import { CardFace, Shards } from '../ui/Card';
import { findDeck, loadSettings, type DeckStore, type Screen } from '../App';
import './online.css';

const NAME_KEY = 'ignaris.friend.name', LAST_KEY = 'ignaris.friend.lastCode';
const desktop = typeof window !== 'undefined' ? window.ignarisDesktop : undefined;
const JOIN_WAIT_MS = 120000;           // a guest keeps knocking this long while the host gets their game open

type Role = { kind: 'host'; code: string; gs: GameServer } | { kind: 'guest'; code: string; gs: GameServer; waiting: boolean };

export function Online({ go, store }: { go: (s: Screen) => void; store: DeckStore }) {
  const saved = localStorage.getItem(NAME_KEY) || (loadSettings().playerName === 'Summoner' ? '' : loadSettings().playerName);
  const [name, setName] = useState(saved);
  const [role, setRole] = useState<Role | null>(null);
  const [st, setSt] = useState<GameStatus | null>(null);
  const [busy, setBusy] = useState<'' | 'host' | 'join'>('');
  const [err, setErr] = useState('');
  const [code, setCode] = useState(localStorage.getItem(LAST_KEY) || '');
  const [copied, setCopied] = useState(false);
  const [found, setFound] = useState<OnlineMatch | null>(null);
  const legal = [...store.decks, ...store.starters].filter((d) => validate(d.cards).ok);
  const [deckId, setDeckId] = useState((legal.find((d) => d.id === store.active) || legal[0])?.id || '');
  const deck = findDeck(store, deckId) as Deck | undefined;
  const latest = useRef({ deck, role }); latest.current = { deck, role };
  const nameOk = name.trim().length >= 2;
  const withDeck = () => ({ deck: { name: latest.current.deck?.name, cards: latest.current.deck?.cards }, manualCharge: loadSettings().manualCharge });

  const enter = (m: OnlineMatch, gs: GameServer) =>
    go({ name: 'match', config: { nonce: Date.now(), mode: 'online', decks: [latest.current.deck || null, null], speed: 'normal', first: null,
      manualCharge: false, name: name.trim(), online: { ...m, remote: gs.remote() } } });

  /** Open (or reopen) the hosted game: start this PC's game server and its Cloudflare address, then open the room. */
  const host = async (quiet = false) => {
    if (!desktop?.host) return setErr('Hosting a game needs the Ignaris TCG Digital PC app. Here you can join a friend\'s game with their code.');
    if (!nameOk) return setErr('Enter your name first (at least 2 letters).');
    setBusy('host'); setErr('');
    try {
      localStorage.setItem(NAME_KEY, name.trim());
      const h = await desktop.host.start();
      if (h.error || !h.code) throw new Error(h.error || 'Could not open the game.');
      const gs = gameServer(h.local);
      const s = await gs.signIn(name.trim());
      const opened = s.match && !s.match.over ? s : (s.room ? s : await gs.post('rooms', withDeck()));
      setSt(opened); setRole({ kind: 'host', code: h.code, gs });
    } catch (e) { if (!quiet) setErr((e as Error).message); }
    finally { setBusy(''); }
  };

  const stopHosting = async () => {
    const r = latest.current.role;
    if (r?.kind === 'host') await r.gs.post('leave').catch(() => {});
    await desktop?.host?.stop(); setRole(null); setSt(null);
  };

  /** Join a friend's game by its code (or a full address). Keeps trying while the host gets their game open. */
  const join = async () => {
    const base = codeToAddress(code);
    if (!base) return setErr("That doesn't look like a game code. It's a few words joined by dashes, like fancy-moon-river-cat.");
    if (!nameOk) return setErr('Enter your name first (at least 2 letters).');
    setBusy('join'); setErr('');
    try {
      localStorage.setItem(NAME_KEY, name.trim()); localStorage.setItem(LAST_KEY, code.trim());
      const gs = gameServer(base);
      const i = await gs.info().catch(() => { throw new Error("Couldn't reach that game. Check the code with your friend: it changes every time they host."); });
      if (i.app !== 'ignaris') throw new Error("That code isn't an Ignaris game.");
      setSt(await gs.signIn(name.trim()));
      setRole({ kind: 'guest', code: code.trim(), gs, waiting: true });
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(''); }
  };

  // a host coming back from a match: their game is still open, so reopen the room for the next one
  useEffect(() => { desktop?.host?.status().then((h) => { if (h?.code && !h.error) host(true); }).catch(() => {}); }, []);

  // while hosting or joined: watch for the match to start (and, as a guest, keep knocking until the host's room is open)
  useEffect(() => {
    if (!role) return;
    let alive = true, timer = 0; const t0 = Date.now();
    const tick = async () => {
      try {
        let s = await role.gs.status(); if (!alive) return;
        const free = !s.match || s.match.over;
        if (role.kind === 'host' && free && !s.room) s = await role.gs.post('rooms', withDeck());   // the room expired, or the last game ended
        if (role.kind === 'guest' && free) {
          try { s = await role.gs.post('rooms/join', withDeck()); }
          catch (e) {
            if (!(e instanceof ApiError && e.status === 404)) throw e;
            if (Date.now() - t0 > JOIN_WAIT_MS) { setErr("Your friend hasn't opened a game. Ask them to click Host, then join again."); setRole(null); return; }
          }
        }
        if (role.kind === 'host') {
          const h = await desktop?.host?.status();
          if (h?.error) { setErr(h.error); setRole(null); return; }
        }
        if (!alive) return;
        setSt(s); setErr((x) => (x.startsWith('Lost touch') ? '' : x));
        if (s.match && !s.match.over && !found) { setFound(s.match); window.setTimeout(() => alive && enter(s.match!, role.gs), 2400); return; }
      } catch (e) {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 401) { setErr('The game was restarted. Host or join again.'); setRole(null); return; }
        setErr(`Lost touch with the game. Retrying… (${(e as Error).message})`);
      }
      timer = window.setTimeout(tick, 1500);
    };
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [role]);

  const copy = () => { if (role) { navigator.clipboard?.writeText(role.code); setCopied(true); setTimeout(() => setCopied(false), 1400); } };
  const back = async () => {
    if (role?.kind === 'guest') await role.gs.post('leave').catch(() => {});
    go({ name: 'menu' });      // a host's game stays open in the background until they stop hosting or close the app
  };
  const locked = !!role || !!busy;

  return (
    <div className="online-screen">
      <div className="online-bg" /><Shards n={30} />
      <header className="screen-top">
        <button className="btn sm ghost back-btn" onClick={back}>← Main menu</button>
        <div className="display title">Play a Friend</div>
        <div className="spacer" />
        <label className="you"><span className="label">Your name</span>
          <input className="input" value={name} maxLength={20} placeholder="Your name" disabled={locked} onChange={(e) => setName(e.target.value)} /></label>
      </header>

      <main className="friend">
        <section className="panel deckpick">
          <div className="label sub-h">Your deck</div>
          <div className="decks">{legal.map((d) => {
            const cover = Object.keys(d.cards).map(card).filter((c) => c && c.type !== 'SPARR').sort((a, b) => (b!.level ?? 0) - (a!.level ?? 0))[0];
            return <button key={d.id} className={`dk ${d.id === deckId ? 'on' : ''}`} disabled={locked} onClick={() => setDeckId(d.id!)}>
              {cover ? <CardFace def={cover} /> : <div className="card card-back" />}<b>{d.name}</b></button>;
          })}</div>
          {!legal.length && <div className="muted">Build a legal deck first (or use a starter).</div>}
        </section>

        {st?.match && !st.match.over && !found && <div className="panel rejoin"><b>You have a game in progress</b> against {st.match.opponent.handle}.
          <button className="btn sparr sm" onClick={() => role && enter(st.match!, role.gs)}>Return to the game</button></div>}

        <div className="modes">
          {/* ---------- host ---------- */}
          <div className={`panel mode host ${role?.kind === 'host' ? 'live' : ''}`}>
            <div className="display">Host a game</div>
            {role?.kind === 'host' ? <>
              <p className="muted">Send your friend this code. It works until you stop hosting or close the app.</p>
              <div className="code" title="Click to copy" onClick={copy}>{role.code}</div>
              <div className="row-l"><button className="btn sparr sm" onClick={copy}>{copied ? 'Copied' : 'Copy the code'}</button>
                <div className="search-anim"><i /><i /><i /></div><span className="label muted">Waiting for your friend…</span></div>
              <button className="btn ghost sm" onClick={stopHosting}>Stop hosting</button>
            </> : <>
              <p className="muted">Your PC runs the game. You get a code to send your friend: no account, no setup.</p>
              {busy === 'host' ? <><div className="search-anim"><i /><i /><i /></div><span className="label muted">Opening your game… (up to 30 seconds)</span></>
                : <button className="btn sparr" disabled={locked || !deck || !desktop?.host} onClick={() => host()}>Host a game</button>}
              {!desktop?.host && <small className="muted">Hosting needs the PC app; you can join here.</small>}
            </>}
          </div>

          {/* ---------- join ---------- */}
          <div className={`panel mode join-mode ${role?.kind === 'guest' ? 'live' : ''}`}>
            <div className="display">Join a friend</div>
            {role?.kind === 'guest' ? <>
              <p className="muted">Connected to <b>{role.code}</b>.</p>
              <div className="row-l"><div className="search-anim"><i /><i /><i /></div>
                <span className="label muted">{st?.match ? 'Starting…' : 'Waiting for your friend to open the game…'}</span></div>
              <button className="btn ghost sm" onClick={async () => { await role.gs.post('leave').catch(() => {}); setRole(null); }}>Cancel</button>
            </> : <>
              <p className="muted">Paste the code your friend sent you.</p>
              <div className="join"><input className="input" value={code} placeholder="fancy-moon-river-cat" disabled={locked}
                onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && join()} />
                <button className="btn sparr" disabled={locked || !deck || !code.trim()} onClick={join}>{busy === 'join' ? 'Joining…' : 'Join'}</button></div>
            </>}
          </div>
        </div>
        {err && <div className="err">{err}</div>}
        <p className="muted note">Friendly games: the host's PC runs the match, so play with people you trust. Each decision has a time limit,
          and a player who leaves forfeits.</p>
      </main>

      {found && <div className="vs-splash">
        <div className="side me"><div className="display">{name.trim()}</div><small>{deck?.name}</small></div>
        <div className="vs display">VS</div>
        <div className="side them"><div className="display">{found.opponent.handle.replace(/#\d+$/, '')}</div><small>{found.opponent.deck}</small></div>
      </div>}
    </div>
  );
}
