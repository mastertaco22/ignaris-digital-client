"""Random legal deck builder (50 cards, rarity limits, <=25 Sparr)."""
from engine import DEFS, ENTITY

LIMIT = {'COMMON': 3, 'PRIME': 3, 'GOLDEN': 2, 'ANCIENT': 1}
POOL = {t: [d for d in DEFS.values() if d['type'] == t] for t in ENTITY + ('RUNE', 'SYMBIOTE')}


def random_deck(rng, sparr=13, runes=0, symbiotes=5, mix=(1, 1, 1), curve=True):
    n_ent = 50 - sparr - runes - symbiotes
    assert n_ent >= 0 and sparr <= 25
    counts = {}; deck = ['Sparr'] * sparr; ancient = [False]

    def weight(d): return 1.0 / (d['level'] ** 0.7) if curve and d.get('level') else 1.0

    def take(pool):
        while True:
            d = rng.choices(pool, [weight(x) for x in pool])[0]; nm = d['name']
            if counts.get(nm, 0) >= LIMIT[d['rarity']]: continue
            if d['rarity'] == 'ANCIENT':
                if ancient[0]: continue
                ancient[0] = True
            counts[nm] = counts.get(nm, 0) + 1; deck.append(nm); return

    for _ in range(n_ent): take(POOL[rng.choices(ENTITY, mix)[0]])
    for _ in range(runes): take(POOL['RUNE'])
    for _ in range(symbiotes): take(POOL['SYMBIOTE'])
    assert len(deck) == 50
    rng.shuffle(deck)
    return deck


def label(mix):
    a, b, c = mix
    if a == b == c: return 'Balanced'
    return ['Beast', 'Warrior', 'Lord'][max(range(3), key=lambda i: mix[i])] + '-heavy'


def parse_decklist(text):
    """Parse pasted decklist lines like '3 Vectunia', '3x Vectunia', 'Vectunia x3' or 'Vectunia'.
    Returns (list_of_card_names, warnings). Raises ValueError for unknown cards or wrong size."""
    import re
    from engine import DEFS
    low = {n.lower(): n for n in DEFS}; out = []; unknown = []
    for raw in text.splitlines():
        line = raw.split('#')[0].split('//')[0].strip()
        if not line: continue
        m = re.match(r'^(\d+)\s*x?\s+(.+)$', line, re.I) or re.match(r'^(.+?)\s+x\s*(\d+)$', line, re.I)
        if m and m.group(1).isdigit(): n, name = int(m.group(1)), m.group(2)
        elif m: name, n = m.group(1), int(m.group(2))
        else: n, name = 1, line
        key = name.strip().lower()
        if key not in low: unknown.append(name.strip()); continue
        out += [low[key]] * n
    if unknown: raise ValueError('Unknown card name(s): ' + ', '.join(unknown))
    if len(out) != 50: raise ValueError(f'Deck has {len(out)} cards; it must have exactly 50.')
    if 'Sparr' not in out: raise ValueError('Deck needs at least 1 Sparr (one starts in the Charge Zone).')
    warns = []
    from collections import Counter
    for n, k in Counter(out).items():
        if n == 'Sparr': continue
        lim = LIMIT.get(str(DEFS[n]['rarity']).upper())
        if lim and k > lim: warns.append(f'{n}: {k} copies exceeds the {DEFS[n]["rarity"]} limit of {lim}')
    if out.count('Sparr') > 25: warns.append(f'Sparr: {out.count("Sparr")} copies; no more than half the deck (25) may be Sparr')
    anc = sorted({n for n in out if DEFS[n]['rarity'] == 'ANCIENT'})
    if len(anc) > 1 or any(out.count(n) > 1 for n in anc): warns.append('Only 1 Ancient card is allowed per deck (found: ' + ', '.join(anc) + ')')
    return out, warns


def force_card(deck, name, rng, protect=()):
    """Return a copy of `deck` with as many copies of `name` as the rarity limit allows, swapped in for other cards of the same kind."""
    cat = lambda n: DEFS[n]['type'] if DEFS[n]['type'] in ('RUNE', 'SYMBIOTE') else 'ENT'
    deck = list(deck); want = LIMIT[DEFS[name]['rarity']] - deck.count(name)
    if want <= 0: return deck
    idx = [i for i, n in enumerate(deck) if n not in ('Sparr', name) and n not in protect and cat(n) == cat(name)]
    rng.shuffle(idx)
    if DEFS[name]['rarity'] == 'ANCIENT': idx.sort(key=lambda i: DEFS[deck[i]]['rarity'] != 'ANCIENT')
    for i in idx[:want]: deck[i] = name
    return deck


ALL = sorted(n for n in DEFS if n != 'Sparr')


def _refresh():
    POOL.clear(); POOL.update({t: [d for d in DEFS.values() if d['type'] == t] for t in ENTITY + ('RUNE', 'SYMBIOTE')})
    ALL[:] = sorted(n for n in DEFS if n != 'Sparr')


import engine as _engine
_engine.ON_RELOAD.append(_refresh)


def legal(deck):
    """The guide's deck rules: exactly 50, 1-25 Sparr, rarity limits, one Ancient."""
    from collections import Counter
    c = Counter(deck)
    if len(deck) != 50 or not 1 <= c['Sparr'] <= 25: return False
    if sum(v for n, v in c.items() if DEFS[n]['rarity'] == 'ANCIENT') > 1: return False
    return all(v <= LIMIT[DEFS[n]['rarity']] for n, v in c.items() if n != 'Sparr')


def start_deck(rng):
    """A random legal deck with varied Sparr/Rune/Symbiote counts, every card equally likely."""
    return random_deck(rng, sparr=rng.randint(10, 20), runes=rng.randint(0, 10), symbiotes=rng.randint(0, 8), curve=False)


def mutate(deck, rng, k=1):
    """Swap k cards for others (or Sparr up/down), always staying legal."""
    out = list(deck)
    for _ in range(k):
        for _try in range(30):
            t = list(out); r = rng.random(); sp = [i for i, n in enumerate(t) if n == 'Sparr']
            if r < .15 and len(sp) > 1: t[rng.choice(sp)] = rng.choice(ALL)
            elif r < .3 and len(sp) < 25: t[rng.choice([i for i, n in enumerate(t) if n != 'Sparr'])] = 'Sparr'
            else:
                i = rng.choice([i for i, n in enumerate(t) if n != 'Sparr']); t[i] = rng.choice(ALL)
            if legal(t): out = t; break
    return out


def strip_card(deck, names, rng):
    """Replace every copy of `names` with other legal cards of the same kind, so the deck plays without them."""
    cat = lambda n: DEFS[n]['type'] if DEFS[n]['type'] in ('RUNE', 'SYMBIOTE') else 'ENT'
    deck = list(deck)
    for i, n in enumerate(deck):
        if n not in names: continue
        opts = [x for x in ALL if x not in names and cat(x) == cat(n)]; rng.shuffle(opts)
        for x in opts:
            t = list(deck); t[i] = x
            if legal(t): deck = t; break
    return deck
