// Deck Builder and Collection. Your decks are saved by the match server in your profile folder; the starters are read-only
// (copy one to change it). The rules shown are the engine's (decks.legal); the server checks them again before a match.
import { useMemo, useRef, useState } from 'react';
import { card as lookup, catalog, cap, icon, img, validate, TYPES, RARITY_LIMIT, type CardDef, type Deck } from '../api';
import { CardFace } from '../ui/Card';
import type { DeckStore, Screen } from '../App';
import './deck.css';

const RAR = ['COMMON', 'PRIME', 'GOLDEN', 'ANCIENT'];
const limit = (c: CardDef) => (c.type === 'SPARR' ? 25 : RARITY_LIMIT[c.rarity]);
const newId = () => 'd' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

function parseList(text: string): Record<string, number> {
  const out: Record<string, number> = {}, unknown: string[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split('#')[0].split('//')[0].trim(); if (!line) continue;
    let m = line.match(/^(\d+)\s*x?\s+(.+)$/i), n = 1, name = line;
    if (m) { n = +m[1]; name = m[2]; } else if ((m = line.match(/^(.+?)\s+x\s*(\d+)$/i))) { name = m[1]; n = +m[2]; }
    const c = lookup(name.trim()); if (!c) { unknown.push(name.trim()); continue; }
    out[c.rulesName] = (out[c.rulesName] || 0) + n;
  }
  if (unknown.length) throw new Error('Unknown card name(s): ' + unknown.join(', '));
  return out;
}
const exportList = (cards: Record<string, number>) => Object.entries(cards)
  .sort(([a], [b]) => Number(a !== 'Sparr') - Number(b !== 'Sparr') || a.localeCompare(b)).map(([k, v]) => `${v} ${lookup(k)?.name || k}`).join('\n');

export function DeckBuilder({ go, store, collection, type }: { go: (s: Screen) => void; store: DeckStore; collection: boolean; type?: string }) {
  const CARDS = catalog().cards;
  const all = [...store.decks, ...store.starters];
  const [curId, setCurId] = useState(all.find((d) => d.id === store.active)?.id || all[0]?.id);
  const cur = all.find((d) => d.id === curId) || all[0];
  const starter = !!cur?.id?.startsWith('starter:');
  const [q, setQ] = useState('');
  const [fType, setFType] = useState(new Set<string>(type ? [type] : [])), [fRar, setFRar] = useState(new Set<string>()), [fLvl, setFLvl] = useState(new Set<number>()), [fSet, setFSet] = useState(new Set<string>());
  const [sort, setSort] = useState('set');
  const [inDeck, setInDeck] = useState(false);                       // show only the cards in this deck
  const [peek, setPeek] = useState<{ c: CardDef; x: number; y: number } | null>(null);
  const [toast, setToast] = useState(''); const tt = useRef(0);
  const [dlg, setDlg] = useState<{ mode: 'import' | 'export'; text: string; err: string } | null>(null);
  const [flash, setFlash] = useState('');

  const say = (t: string) => { setToast(t); clearTimeout(tt.current); tt.current = window.setTimeout(() => setToast(''), 1700); };
  const toggle = <T,>(s: Set<T>, v: T, set: (s: Set<T>) => void) => { const n = new Set(s); n.has(v) ? n.delete(v) : n.add(v); set(n); };
  const update = (cards: Record<string, number>, name = cur.name) => store.save(store.decks.map((d) => (d.id === cur.id ? { ...d, name, cards } : d)));

  const shown = useMemo(() => {
    const s = q.toLowerCase();
    const mine = cur?.cards || {};
    let list = CARDS.filter((c) => (!inDeck || collection || (mine[c.rulesName] || 0) > 0) && (!fType.size || fType.has(c.type)) && (!fRar.size || fRar.has(c.rarity)) && (!fLvl.size || fLvl.has(c.level ?? 0)) && (!fSet.size || fSet.has(c.set))
      && (!s || c.name.toLowerCase().includes(s) || c.rulesName.toLowerCase().includes(s) || (c.effect || '').toLowerCase().includes(s)));
    const ri = (c: CardDef) => RAR.indexOf(c.rarity);
    const by: Record<string, (a: CardDef, b: CardDef) => number> = {
      level: (a, b) => (a.level ?? -1) - (b.level ?? -1), name: (a, b) => a.name.localeCompare(b.name),
      atk: (a, b) => (b.atk ?? -1) - (a.atk ?? -1), hp: (a, b) => (b.hp ?? -1) - (a.hp ?? -1), rarity: (a, b) => ri(b) - ri(a),
    };
    if (by[sort]) list = [...list].sort((a, b) => by[sort](a, b) || a.name.localeCompare(b.name));
    return list;
  }, [q, fType, fRar, fLvl, fSet, sort, inDeck, cur, collection]);

  const copyStarter = () => {
    const d: Deck = { id: newId(), name: `${cur.name} (copy)`, cards: { ...cur.cards } };
    store.save([...store.decks, d]); setCurId(d.id); say('Copied · now it is yours to change');
  };
  const add = (c: CardDef) => {
    if (collection || !cur) return;
    if (starter) return say('Starter decks are fixed: copy it to change it');
    const d = cur.cards, n = d[c.rulesName] || 0;
    if (n >= limit(c)) return say(c.type === 'SPARR' ? 'No more than 25 Sparr' : `${cap(c.rarity)} limit: ${limit(c)} copies`);
    if (c.rarity === 'ANCIENT' && Object.keys(d).some((k) => k !== c.rulesName && lookup(k)?.rarity === 'ANCIENT')) return say('Only 1 Ancient card per deck');
    update({ ...d, [c.rulesName]: n + 1 }); setFlash(c.rulesName);
  };
  const remove = (name: string) => {
    if (collection || starter || !cur?.cards[name]) return;
    const d = { ...cur.cards }; if (--d[name] === 0) delete d[name]; update(d);
  };
  const showPeek = (c: CardDef, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setPeek({ c, x: Math.max(8, r.right + 316 < innerWidth ? r.right + 14 : r.left - 314), y: Math.min(Math.max(8, r.top - 60), innerHeight - 560) });
  };

  const d = cur?.cards || {}, v = validate(d);
  const n = Object.values(d).reduce((a, b) => a + b, 0);
  const by = Object.fromEntries(TYPES.map((t) => [t, 0])) as Record<string, number>;
  Object.entries(d).forEach(([k, x]) => (by[lookup(k)?.type || 'SPARR'] += x));
  const lv = Array(10).fill(0); let sum = 0, cnt = 0;
  Object.entries(d).forEach(([k, x]) => { const c = lookup(k); if (c && c.level != null && c.type !== 'SYMBIOTE') { lv[c.level] += x; sum += c.level * x; cnt += x; } });
  const mx = Math.max(...lv, 1);
  let lastSet: string | null = null;

  return (
    <div className={`db-screen ${collection ? 'collection-mode' : ''}`}>
      <header className="top">
        <button className="back" title="Main menu" onClick={() => go({ name: 'menu' })}>←</button>
        <h1 className="display">{collection ? 'Collection' : 'Deck Builder'}</h1>
        <div className="tabs">{all.map((x) => (
          <button key={x.id} className={`tab ${x.id === cur?.id ? 'on' : ''}`} onClick={() => setCurId(x.id)}>
            <span className={`dot ${validate(x.cards).ok ? '' : 'bad'}`} />{x.name}{x.id?.startsWith('starter:') && <span className="tag-starter">Starter</span>}
          </button>))}</div>
        <div className="sp" />
        {!collection && <>
          <button className="btn sm ghost" onClick={() => { const nd: Deck = { id: newId(), name: 'New deck', cards: {} }; store.save([...store.decks, nd]); setCurId(nd.id); }}>+ New deck</button>
          <button className="btn sm ghost" onClick={() => setDlg({ mode: 'import', text: '', err: '' })}>Import</button>
          <button className="btn sm ghost" onClick={() => setDlg({ mode: 'export', text: exportList(d), err: 'Paste this into the playtester, Card Studio or another player\'s client.' })}>Export</button>
        </>}
      </header>

      <main className="db-main">
        <aside className="filters">
          <label className="search"><svg viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5 21 21" /></svg>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search names and effects" autoComplete="off" /></label>
          <div className="fgroup"><h4>Card type</h4><div className="chips">{TYPES.map((t) =>
            <button key={t} className={`chip t-${t} ${fType.has(t) ? 'on' : ''}`} onClick={() => toggle(fType, t, setFType)}><img src={icon(t)} alt="" />{cap(t)}</button>)}</div></div>
          <div className="fgroup"><h4>Rarity</h4><div className="chips">{RAR.map((r) =>
            <button key={r} className={`chip ${fRar.has(r) ? 'on' : ''}`} style={{ paddingLeft: 12 }} onClick={() => toggle(fRar, r, setFRar)}><span className={`rarity r-${r}`}>{cap(r)}</span></button>)}</div></div>
          <div className="fgroup"><h4>Level</h4><div className="levels">{Array.from({ length: 10 }, (_, l) =>
            <button key={l} className={fLvl.has(l) ? 'on' : ''} title={`Level ${l}`} onClick={() => toggle(fLvl, l, setFLvl)}><span className="hex ring"><span>{l}</span></span></button>)}</div></div>
          <div className="fgroup"><h4>Set</h4><div className="sets">{catalog().sets.map((s) =>
            <button key={s.slug} className={`setbtn ${fSet.has(s.slug) ? 'on' : ''}`} title={s.name} onClick={() => toggle(fSet, s.slug, setFSet)}><img src={'/assets/' + (s.logoPlain || s.logo)} alt={s.name} /></button>)}</div></div>
        </aside>

        <section className="browse">
          <div className="bhead"><div className="count"><b>{shown.length}</b> of {CARDS.length} cards</div>
            {!collection && <div className="seg view-seg" role="group" aria-label="Show">
              <button className={!inDeck ? 'on' : ''} onClick={() => setInDeck(false)}>All cards</button>
              <button className={inDeck ? 'on' : ''} onClick={() => setInDeck(true)}>In this deck <small>{Object.keys(d).length}</small></button></div>}
            <div style={{ flex: 1 }} />
            <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
              <option value="set">Set order</option><option value="level">Level</option><option value="name">Name</option><option value="atk">ATK</option><option value="hp">HP</option><option value="rarity">Rarity</option></select></div>
          <div className="grid">
            {inDeck && !collection && !shown.length && <div className="empty-deck">{Object.keys(d).length ? 'No cards in this deck match the filters.' : 'This deck has no cards yet. Switch to All cards to add some.'}</div>}
            {shown.map((c, i) => {
              const label = sort === 'set' && c.set !== lastSet ? (lastSet = c.set, catalog().sets.find((x) => x.slug === c.set)) : null;
              const k = d[c.rulesName] || 0, lim = limit(c);
              return [
                label && <div key={'s' + c.set} className="setlabel"><img src={'/assets/' + label.logo} alt="" /><span className="label muted" style={{ fontSize: 12 }}>{label.label} · {(inDeck && !collection ? shown : CARDS).filter((x) => x.set === c.set).length} cards</span></div>,
                <div key={c.rulesName} className={`cell t-${c.type} ${k ? 'in' : ''} ${!collection && k >= lim ? 'maxed' : ''}`} style={{ ['--i' as string]: Math.min(i, 40) }}
                  onClick={() => add(c)} onContextMenu={(e) => { e.preventDefault(); remove(c.rulesName); }}
                  onMouseEnter={(e) => showPeek(c, e.currentTarget)} onMouseLeave={() => setPeek(null)}>
                  <CardFace def={c} />
                  <div className="qty"><span className="hex ring sparr"><span>{k}</span></span></div>
                  {!collection && <div className="pips">{c.type === 'SPARR' ? <span className="label muted" style={{ fontSize: 10.5 }}>{k} / 25 Sparr</span>
                    : Array.from({ length: lim }, (_, j) => <i key={j} className={j < k ? 'on' : ''} />)}</div>}
                  {collection && <div className="pips"><span className="label muted" style={{ fontSize: 10.5 }}>{c.name}</span></div>}
                </div>,
              ];
            })}
          </div>
        </section>

        <aside className="deck">
          <div className="dhead">
            <div className="dname"><input value={cur?.name || ''} spellCheck={false} aria-label="Deck name" readOnly={starter}
              onChange={(e) => update(cur.cards, e.target.value.slice(0, 40) || 'Untitled')} />
              <div className={`counter ${n === 50 ? 'full' : ''} ${n > 50 ? 'over' : ''}`}><svg viewBox="0 0 64 64"><circle className="bgc" cx="32" cy="32" r="27" />
                <circle className="fg" cx="32" cy="32" r="27" strokeDasharray="169.6" strokeDashoffset={169.6 * (1 - Math.min(n, 50) / 50)} /></svg>
                <div className="num"><div><span>{n}</span><small>/ 50</small></div></div></div></div>
            {starter && <div className="ro-note">A starter deck. <button className="btn sm" onClick={copyStarter}>Copy to edit</button></div>}
            <div className="comp">{TYPES.map((t) => <i key={t} className={`t-${t}`} style={{ width: `${(by[t] / Math.max(n, 50)) * 100}%`, background: 'var(--ts)' }} />)}</div>
            <div className="legend">{TYPES.filter((t) => by[t]).map((t) => <span key={t} className={`t-${t}`} style={{ ['--t' as string]: 'var(--ts)' }}>{cap(t)} {by[t]}</span>)}</div>
            <div className="sub"><span>Level curve · Entities &amp; Runes</span><span>{cnt ? `avg level ${(sum / cnt).toFixed(1)}` : ''}</span></div>
            <div className="curve">{lv.map((x, l) => <div key={l} style={{ height: `${(x / mx) * 100}%` }}>{x ? <b>{x}</b> : null}<span>{l}</span></div>)}</div>
          </div>
          <div className="list">
            {!n && <div className="muted" style={{ padding: '30px 10px', textAlign: 'center' }}>Click cards in the collection to add them.</div>}
            {TYPES.map((t) => {
              const items = Object.entries(d).filter(([k]) => (lookup(k)?.type || 'SPARR') === t)
                .sort(([a], [b]) => (lookup(a)?.level ?? 0) - (lookup(b)?.level ?? 0) || a.localeCompare(b));
              if (!items.length) return null;
              return [<div key={'g' + t} className={`group t-${t}`}><img src={icon(t)} alt="" />{cap(t)}{t === 'SPARR' ? '' : 's'}<span>{by[t]}</span></div>,
                ...items.map(([k, x]) => { const c = lookup(k); return (
                  <div key={k} className={`line t-${t} ${k === flash ? 'flash' : ''}`} onClick={() => remove(k)} onMouseEnter={(e) => c && showPeek(c, e.currentTarget)} onMouseLeave={() => setPeek(null)}>
                    <div className="art" style={{ backgroundImage: c && img(c) ? `url(${img(c)})` : undefined }} /><span className="hex ring"><span>{c?.level ?? ''}</span></span>
                    <b>{c?.name || k}</b>{!starter && <span className="pm"><button onClick={(e) => { e.stopPropagation(); remove(k); }}>−</button><button onClick={(e) => { e.stopPropagation(); c && add(c); }}>+</button></span>}
                    <span className="x">×{x}</span></div>); })];
            })}
          </div>
          <div className="checks">{v.checks.map(([ok, t], i) => <div key={i} className={ok ? 'ok' : 'bad'}>{t}</div>)}</div>
          <div className="dfoot">
            {!starter ? <button className="btn sm ghost" onClick={() => { if (confirm(`Delete "${cur.name}"?`)) { store.save(store.decks.filter((x) => x.id !== cur.id)); setCurId(store.starters[0]?.id); } }}>Delete deck</button>
              : <button className="btn sm ghost" onClick={copyStarter}>Copy deck</button>}
            <button className="btn sm ghost" disabled={starter} onClick={() => update({})}>Clear</button>
            <button className="btn sparr wide" disabled={!v.ok} style={{ opacity: v.ok ? 1 : 0.45 }}
              onClick={() => { store.setActive(cur.id!); go({ name: 'setup', mode: 'solo' }); }}>Play with this deck ➜</button>
          </div>
        </aside>
      </main>

      {peek && <div className="peek on" style={{ left: peek.x, top: peek.y }}>
        <CardFace def={peek.c} small={false} />
        <div className="panel meta"><div className="kv"><span className={`rarity r-${peek.c.rarity}`}>{cap(peek.c.rarity)}</span><span>{cap(peek.c.type)}</span>
          {peek.c.level != null && <span>Level <b>{peek.c.level}</b></span>}{peek.c.gy_cost != null && <span>GY <b>{peek.c.gy_cost}</b></span>}
          {!!peek.c.seals && <span>Seals <b>{peek.c.seals}</b></span>}{peek.c.number && <span>#{peek.c.number}</span>}</div>
          {peek.c.effect && <div style={{ marginTop: 6, color: '#d6e4ee' }}>{peek.c.effect}</div>}
          {!collection && !starter && <div className="muted" style={{ marginTop: 6, fontSize: 11 }}>Click to add · right-click to remove</div>}</div>
      </div>}

      {dlg && <div className="modal-bg" onClick={() => setDlg(null)}><div className="panel dlg" onClick={(e) => e.stopPropagation()}>
        <div className="display" style={{ fontSize: 26 }}>{dlg.mode === 'import' ? 'Import decklist' : `Export: ${cur.name}`}</div>
        {dlg.mode === 'import' && <div className="muted" style={{ fontSize: 12.5 }}>One card per line, the playtester's format: <code>3 Vectunia</code>, <code>3x Vectunia</code> or <code>Vectunia x3</code>. Include Sparr, e.g. <code>15 Sparr</code>.</div>}
        <textarea value={dlg.text} spellCheck={false} readOnly={dlg.mode === 'export'} onChange={(e) => setDlg({ ...dlg, text: e.target.value })} onFocus={(e) => dlg.mode === 'export' && e.target.select()} />
        <div className="err">{dlg.err}</div>
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}><button className="btn sm ghost" onClick={() => setDlg(null)}>Close</button>
          {dlg.mode === 'import' && <button className="btn sm sparr" onClick={() => {
            try { const cards = parseList(dlg.text); const nd: Deck = { id: newId(), name: 'Imported deck', cards }; store.save([...store.decks, nd]); setCurId(nd.id); setDlg(null); say(validate(cards).ok ? 'Imported · legal' : 'Imported · check the rules panel'); }
            catch (e) { setDlg({ ...dlg, err: (e as Error).message }); }
          }}>Import</button>}</div>
      </div></div>}
      <div className={`toast ${toast ? 'on' : ''}`}>{toast}</div>
    </div>
  );
}
