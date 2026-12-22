"""Builds a deck around one card (or a set of cards) for testing it the way a player would: with its combo partners,
its type's support cards and the strongest cards that fit, tuned by playing against a gauntlet of strong decks.

Nothing here is saved: the decks exist only to test cards. Every function works from the live card list, so new and
edited cards are picked up automatically."""
import math, random, re
from collections import Counter
from engine import DEFS, ENTITY
from decks import legal, LIMIT
import bots as B

TYPE_WORD = {'BEAST': r'\bBeasts?\b', 'WARRIOR': r'\bWarriors?\b', 'LORD': r'\bLords?\b', 'RUNE': r'\bRunes?\b', 'SYMBIOTE': r'\bSymbiotes?\b'}


def cat(n):
    """Deck slot kind: Sparr, Rune, Symbiote, or Entity."""
    t = DEFS[n]['type']
    return t if t in ('SPARR', 'RUNE', 'SYMBIOTE') else 'ENT'


def pool():
    return [n for n in DEFS if n != 'Sparr']


def links(named, tutors, fits):
    """Synergy partners for every card: {card: {partner: weight}}.
    named: pairs where one card's text names the other (weight 3). tutors: {card: [fetch specs]} (weight 2 for a specific
    search, 0.5 for an open one). Type support: a card whose text mentions Beasts, Runes... links to those cards and back (1.2)."""
    L = {n: Counter() for n in pool()}
    for a, b in named:
        if a in L and b in L: L[a][b] += 3; L[b][a] += 3
    for t, lst in tutors.items():
        for x in lst:
            for n in pool():
                if n != t and fits(DEFS[n], x['fetches']):
                    w = 2.0 if x['share'] <= .25 else 0.5
                    L[t][n] = max(L[t][n], w); L[n][t] = max(L[n][t], w)
    for n in pool():
        text = DEFS[n]['effect'] or ''
        for typ, pat in TYPE_WORD.items():
            if not re.search(pat, text): continue
            for m in pool():
                if m != n and DEFS[m]['type'] == typ:
                    L[n][m] = max(L[n][m], 1.2); L[m][n] = max(L[m][n], 1.2)
    return {n: dict(v) for n, v in L.items()}


def _weight(n, partners, locked):
    if n in locked: return 0.0
    return (1.0 + 2.0 * partners.get(n, 0.0)) * math.exp(0.6 * B.POWER.get(n, 0.0))


def _choose(rng, opts, partners, locked):
    ws = [_weight(n, partners, locked) for n in opts]
    if not opts or sum(ws) <= 0: return None
    return rng.choices(opts, ws)[0]


def _add(deck, n, k=None):
    """Add up to k copies (default: the rarity limit) of n to a deck under construction, if it stays within limits."""
    c = Counter(deck); k = LIMIT[DEFS[n]['rarity']] if k is None else k; added = 0
    if DEFS[n]['rarity'] == 'ANCIENT' and any(DEFS[x]['rarity'] == 'ANCIENT' for x in c if x != 'Sparr'): return 0
    while added < k and c[n] < LIMIT[DEFS[n]['rarity']] and len(deck) < 50:
        deck.append(n); c[n] += 1; added += 1
    return added


def style(names):
    """Which Entity type a deck built around these cards should lean on, from their types and the types their text mentions."""
    votes = Counter()
    for n in names:
        d = DEFS[n]
        if d['type'] in ENTITY: votes[d['type']] += 2
        for typ in ENTITY:
            if re.search(TYPE_WORD[typ], d['effect'] or ''): votes[typ] += 1
    return votes.most_common(1)[0][0] if votes else None


def seed_deck(names, rng, partners, with_partners=True):
    """A legal starting deck: the locked card(s) at full copies, their strongest partners, then cards that fit, weighted by
    synergy and learned power, with a Sparr count and Rune/Symbiote mix in the usual range."""
    locked = set(names); deck = []
    for n in names: _add(deck, n)
    if with_partners:
        for p, w in sorted(partners.items(), key=lambda x: -x[1]):
            if w >= 2 and len(deck) < 22 and p not in locked: _add(deck, p)
    lean = style(names); n_sparr = rng.randint(11, 16); n_rune = rng.randint(3, 8); n_sym = rng.randint(2, 6)
    have = Counter(cat(x) for x in deck)
    want = dict(RUNE=max(n_rune, have['RUNE']), SYMBIOTE=max(n_sym, have['SYMBIOTE']))
    want['ENT'] = 50 - n_sparr - want['RUNE'] - want['SYMBIOTE']
    deck += ['Sparr'] * n_sparr
    for kind in ('RUNE', 'SYMBIOTE', 'ENT'):
        for _ in range(200):
            if Counter(cat(x) for x in deck)[kind] >= want[kind] or len(deck) >= 50: break
            opts = [n for n in pool() if cat(n) == kind and Counter(deck)[n] < LIMIT[DEFS[n]['rarity']]]
            if kind == 'ENT' and lean and rng.random() < .6: opts = [n for n in opts if DEFS[n]['type'] == lean] or opts
            pick = _choose(rng, opts, partners, ())
            room = want[kind] - Counter(cat(x) for x in deck)[kind]
            if pick: _add(deck, pick, max(1, min(room, rng.choice((1, 2, 2, 3, 3)))))
    while len(deck) < 50: deck.append('Sparr')
    deck = deck[:50]
    return deck if legal(deck) else _repair(deck, rng, partners, locked)


def _repair(deck, rng, partners, locked):
    """Swap cards out until the deck is legal (only needed when the random fill broke a limit)."""
    deck = list(deck)
    for _ in range(200):
        if legal(deck): return deck
        c = Counter(deck)
        anc = [n for n in c if n != 'Sparr' and DEFS[n]['rarity'] == 'ANCIENT']
        bad = [i for i, n in enumerate(deck) if n != 'Sparr' and n not in locked and (c[n] > LIMIT[DEFS[n]['rarity']] or (len(anc) > 1 and n in anc))]
        if not bad and c['Sparr'] > 25: bad = [i for i, n in enumerate(deck) if n == 'Sparr']
        if not bad: break
        i = rng.choice(bad); kind = cat(deck[i]) if deck[i] != 'Sparr' else 'ENT'
        opts = [n for n in pool() if cat(n) == kind and c[n] < LIMIT[DEFS[n]['rarity']] and DEFS[n]['rarity'] != 'ANCIENT']
        if opts: deck[i] = _choose(rng, opts, partners, locked) or deck[i]
    return deck


def mutate(deck, rng, partners, locked):
    """One legal change that keeps every locked card at full copies: swap a card (usually for one of the same kind),
    or move a slot between Sparr and cards."""
    for _ in range(40):
        t = list(deck); r = rng.random()
        free = [i for i, n in enumerate(t) if n != 'Sparr' and n not in locked]
        sp = [i for i, n in enumerate(t) if n == 'Sparr']
        if r < .12 and len(sp) > 9:                               # one Sparr fewer, one card more
            i = rng.choice(sp); kind = rng.choice(('ENT', 'ENT', 'RUNE', 'SYMBIOTE'))
        elif r < .24 and len(sp) < 20 and free:                                         # one card fewer, one Sparr more
            t[rng.choice(free)] = 'Sparr'
            if legal(t): return t
            continue
        else:
            if not free: return deck
            i = rng.choice(free); kind = cat(t[i]) if rng.random() < .85 else rng.choice(('ENT', 'RUNE', 'SYMBIOTE'))
        c = Counter(t)
        opts = [n for n in pool() if cat(n) == kind and n != t[i] and c[n] < LIMIT[DEFS[n]['rarity']]]
        if rng.random() < .35: opts = [n for n in opts if c[n]] or opts             # often: one more copy of a card already in the deck
        pick = _choose(rng, opts, partners, locked)
        if not pick: continue
        t[i] = pick
        if legal(t): return t
    return deck


def without(deck, names, rng, exclude=()):
    """The same deck with every copy of `names` replaced by a random card of the same kind (and Entity type when possible):
    an average card in its place, so 50% means "as good as an average card". Called with a fresh rng each game, so the
    result averages over many replacements. Never adds an Ancient or anything in `exclude`."""
    deck = list(deck); names = set(names); banned = names | set(exclude)
    for i, n in enumerate(deck):
        if n not in names: continue
        c = Counter(deck); kind = cat(n)
        opts = [x for x in pool() if x not in banned and cat(x) == kind and c[x] < LIMIT[DEFS[x]['rarity']] and DEFS[x]['rarity'] != 'ANCIENT']
        same = [x for x in opts if DEFS[x]['type'] == DEFS[n]['type']]
        for _ in range(20):
            pick = rng.choice(same or opts) if (same or opts) else None
            if not pick: break
            t = list(deck); t[i] = pick
            if legal(t): deck = t; break
        else:
            t = list(deck); t[i] = 'Sparr'
            if legal(t): deck = t
    return deck


def build(names, rng, partners, play, gauntlet, P, tick=lambda k=1: None, stop=lambda: False):
    """Tune a deck around `names`: a small population, each deck playing the gauntlet, the best kept and changed for
    P['gens'] rounds. play(deck, opp, seed) returns 1 for a win, 0.5 for a draw, 0 for a loss. Returns (deck, win rate)."""
    locked = set(names)
    pop = [dict(deck=seed_deck(names, rng, partners, with_partners=k % 3 != 2), w=0.0, n=0) for k in range(P['pop'])]
    fit = lambda m: (m['w'] + 2) / (m['n'] + 4)
    for gen in range(P['gens']):
        if stop(): break
        for m in pop:
            for _ in range(P['fit_games']):
                gs = rng.randrange(1 << 30); opp = gauntlet[gs % len(gauntlet)]
                m['w'] += play(m['deck'], opp, gs); m['n'] += 1; tick()
        pop.sort(key=fit, reverse=True)
        if gen == P['gens'] - 1: break
        keep = pop[:max(2, len(pop) // 3)]
        kids = []
        while len(keep) + len(kids) < P['pop']:
            d = rng.choice(keep)['deck']
            for _ in range(rng.randint(1, 3)): d = mutate(d, rng, partners, locked)
            kids.append(dict(deck=d, w=0.0, n=0))
        pop = keep + kids
    best = max(pop, key=fit)
    return best['deck'], round(fit(best), 3)
