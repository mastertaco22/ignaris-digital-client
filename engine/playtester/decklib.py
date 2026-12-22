"""Saved decks: named 50-card decklists kept in decks.json in the data folder, to pick for Deck vs deck and the deck tester."""
import json, os, threading, time
from collections import Counter

_lock = threading.Lock()


def _path(): return os.path.join(os.environ.get('IGNARIS_DATA') or '.', 'decks.json')


def _read():
    try: return json.load(open(_path(), encoding='utf-8'))
    except (OSError, ValueError): return []


def _write(d):
    tmp = _path() + '.tmp'
    json.dump(d, open(tmp, 'w', encoding='utf-8'), indent=1); os.replace(tmp, _path())


def check(text):
    """(cards, warnings, problem): a decklist that does not parse still saves, with its problem shown."""
    import decks, engine
    try: lst, warns = decks.parse_decklist(text)
    except ValueError as e: return None, [], str(e)
    c = Counter(engine.DEFS[n]['type'] for n in lst)
    return dict(c), warns, None


def tidy(text):
    """One line per card, Sparr first, when the list parses; otherwise as typed."""
    import decks
    try: lst, _ = decks.parse_decklist(text)
    except ValueError: return text.strip()
    return '\n'.join(f'{k} {n}' for n, k in sorted(Counter(lst).items(), key=lambda x: (x[0] != 'Sparr', x[0])))


def listing():
    out = []
    for d in _read():
        types, warns, problem = check(d['text'])
        out.append(dict(d, types=types, warnings=warns, problem=problem))
    return sorted(out, key=lambda d: d['name'].lower())


def save(name, text, overwrite=False):
    name = (name or '').strip()[:40]; text = (text or '').strip()
    if not name: raise ValueError('Give the deck a name.')
    if not text: raise ValueError('The decklist is empty.')
    with _lock:
        D = _read(); same = next((d for d in D if d['name'].lower() == name.lower()), None)
        if same and not overwrite: raise FileExistsError(name)
        now = time.strftime('%Y-%m-%d %H:%M')
        if same: same.update(name=name, text=tidy(text), time=now); d = same
        else: d = dict(id=max([x['id'] for x in D], default=0) + 1, name=name, text=tidy(text), time=now); D.append(d)
        _write(D); return d


def rename(did, name):
    name = (name or '').strip()[:40]
    if not name: raise ValueError('Give the deck a name.')
    with _lock:
        D = _read()
        if any(d['name'].lower() == name.lower() and d['id'] != int(did) for d in D): raise ValueError(f'There is already a deck called {name}.')
        for d in D:
            if d['id'] == int(did): d['name'] = name
        _write(D)


def delete(did):
    with _lock: _write([d for d in _read() if d['id'] != int(did)])
