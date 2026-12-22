"""Every result the app produces, kept for good: each Meta Lab job (card tests, balance reports, deck tests, deck builds)
and every watched game is saved as its own file in results/, with the full data its page shows. Playtest runs stay in
runs.json and are listed alongside. Nothing here is overwritten by a later test, unlike the Meta Lab tab's latest results.
"""
import json, os, threading, time

_lock = threading.Lock()
KINDS = {'cards': 'Card test', 'balance': 'Card balance report', 'meta': 'Deck builder', 'deck': 'Deck test', 'watch': 'Watched game'}


def _dir():
    d = os.path.join(os.environ.get('IGNARIS_DATA') or '.', 'results')
    os.makedirs(d, exist_ok=True)
    return d


def _index_path(): return os.path.join(_dir(), 'index.json')


def index():
    try: return json.load(open(_index_path(), encoding='utf-8'))
    except (OSError, ValueError): return []


def _write_index(ix):
    tmp = _index_path() + '.tmp'
    json.dump(ix, open(tmp, 'w', encoding='utf-8')); os.replace(tmp, _index_path())


def _pct(x): return f'{100 * x:.1f}%' if isinstance(x, (int, float)) else '–'


def describe(kind, lab, extra=None):
    """(title, summary) for the list."""
    if kind == 'cards':
        solo, combos = lab.get('solo') or {}, lab.get('combos') or {}
        if combos:
            k, t = next(iter(combos.items()))
            return f'Combo: {k}', f"{t.get('verdict', '').title()} · {_pct(t.get('rate'))} with the cards · {t.get('bot', '')} bot"
        names = sorted(solo, key=lambda n: -solo[n].get('rate', 0))
        title = 'Card test: ' + (', '.join(names[:4]) + (f' and {len(names) - 4} more' if len(names) > 4 else ''))
        if len(names) == 1:
            t = solo[names[0]]; return title, f"{t.get('verdict', '').title()} · {_pct(t.get('rate'))} with the card · {t.get('bot', '')} bot"
        cnt = {}
        for t in solo.values(): v = t.get('verdict', '?').title(); cnt[v] = cnt.get(v, 0) + 1
        return title, ' · '.join(f'{v} {n}' for v, n in sorted(cnt.items(), key=lambda x: -x[1]))
    if kind == 'balance':
        R = lab.get('balance') or {}
        if R.get('error'): return 'Card balance report', 'Error: ' + str(R['error'])[:120]
        tiers = R.get('tiers') or {}
        return f"Card balance report ({R.get('effort', '')}, {R.get('bot', '')} bot)", ' · '.join(f'{k.title()} {v}' for k, v in tiers.items() if v) + (' · stopped early' if R.get('stopped') else '')
    if kind == 'meta':
        R = lab.get('meta') or {}
        if R.get('error'): return 'Deck builder', 'Error: ' + str(R['error'])[:120]
        ch = sorted(R.get('champions') or [], key=lambda c: -c.get('rate', 0))
        return f"Deck builder ({R.get('effort', '')}, {R.get('bot', '')} bot)", (f"Best: {ch[0].get('name')} · {_pct(ch[0].get('rate'))} vs random decks" if ch else '') + (' · stopped early' if R.get('stopped') else '')
    if kind == 'deck':
        T = (lab.get('decktests') or [{}])[0]
        if T.get('error'): return f"Deck test: {T.get('name', '')}", 'Error: ' + str(T['error'])[:120]
        head = ((T.get('verdict') or {}).get('head') or ['', ''])[0]
        return f"Deck test: {T.get('name', '')}", f"{head.title()} · {_pct((T.get('vs_random') or {}).get('rate'))} vs random decks"
    if kind == 'watch':
        c = (extra or {}).get('cfg') or {}
        return 'Watched game', f"{c.get('bot0', '')} vs {c.get('bot1', '')} · seed {c.get('seed', '')} · {len(lab.get('log') or [])} log lines"
    return KINDS.get(kind, kind), ''


def fingerprints(kind, lab):
    if kind == 'cards':
        return [f"solo:{n}:{t.get('time')}" for n, t in (lab.get('solo') or {}).items()] + [f"combo:{n}:{t.get('time')}" for n, t in (lab.get('combos') or {}).items()]
    if kind in ('balance', 'meta'): return [f"{kind}:{(lab.get(kind) or {}).get('time')}"]
    if kind == 'deck': T = (lab.get('decktests') or [{}])[0]; return [f"deck:{T.get('name')}:{T.get('time')}"]
    return []


def add(kind, lab, when=None, extra=None):
    """Save one result. lab has the same shape as the Meta Lab data its page is drawn from."""
    with _lock:
        ix = index(); rid = max([e['id'] for e in ix], default=0) + 1
        title, summary = describe(kind, lab, extra)
        entry = dict(id=rid, kind=kind, title=title, summary=summary, time=when or time.strftime('%Y-%m-%d %H:%M'), fps=fingerprints(kind, lab))
        json.dump(dict(entry, lab=lab, **(extra or {})), open(os.path.join(_dir(), f'{rid}.json'), 'w', encoding='utf-8'))
        ix.append(entry); _write_index(ix)
        return entry


def get(rid):
    try: return json.load(open(os.path.join(_dir(), f'{int(rid)}.json'), encoding='utf-8'))
    except (OSError, ValueError): return None


def delete(rid):
    with _lock:
        ix = [e for e in index() if e['id'] != int(rid)]; _write_index(ix)
        try: os.remove(os.path.join(_dir(), f'{int(rid)}.json'))
        except OSError: pass


def clear():
    with _lock:
        for e in index():
            try: os.remove(os.path.join(_dir(), f"{e['id']}.json"))
            except OSError: pass
        _write_index([])


def adopt(lab):
    """Log Meta Lab results saved before this log existed (or brought over from the old Playtester), once each."""
    known = {f for e in index() for f in e.get('fps', [])}
    groups = {}
    for key, kind in (('solo', 'solo'), ('combos', 'combo')):
        for n, t in (lab.get(key) or {}).items():
            if f"{kind}:{n}:{t.get('time')}" not in known: groups.setdefault(t.get('time') or '', {}).setdefault(key, {})[n] = t
    todo = [(when, 'cards', g) for when, g in groups.items()]
    for kind in ('balance', 'meta'):
        R = lab.get(kind)
        if R and f"{kind}:{R.get('time')}" not in known: todo.append((R.get('time'), kind, {kind: R, **({'solo': lab.get('solo') or {}} if kind == 'meta' else {})}))
    for T in lab.get('decktests') or []:
        if f"deck:{T.get('name')}:{T.get('time')}" not in known: todo.append((T.get('time'), 'deck', {'decktests': [T]}))
    for when, kind, data in sorted(todo, key=lambda x: x[0] or ''): add(kind, data, when=when)
    return len(todo)
