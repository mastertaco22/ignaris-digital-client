"""Card balance report: which cards are overpowered, broken, or likely to be abused.

Seven kinds of evidence, each adapted to Ignaris (Sparr Level is the resource, Life Cards are the win condition):
 1. Card advantage   net cards gained per play (cards to your hand and field minus your opponent's), repeatable sources weighted up
 2. Search / tutors  what each card can fetch, how much of the pool that is, what it costs, and what the bots actually fetched
 3. Cost efficiency  stats per level against a baseline fitted on the vanilla Entities, free or discounted effects
 4. Combos / loops   A/B tests of card pairs and triples against the same deck without them, plus a loop guard on every game
 5. Snowball         how well the leader after N rounds predicts the winner, and which cards widen a lead
 6. Game data        opening-hand, drawn and played win rates, improvement when drawn, play rate, share of the strongest decks per archetype
 7. Interaction      games lost before the loser did anything meaningful, and games that stall with no progress

The bots learn from the report: each card's power rating is fed back into how they value cards (what to fetch, keep and play),
so later stages, and later runs, are played by bots that know which cards are strong. CLI: python balance.py --effort quick
"""
import json, math, os, random, re, time
from collections import Counter, defaultdict
from engine import Game, DEFS, ENTITY
from bots import BOTS
import bots as B
import fx, builder, wlog
import multiprocessing as _mp
if _mp.parent_process() is not None: wlog.mark('loaded the card engine')       # in a card-test worker
from decks import random_deck, start_deck, force_card, legal, LIMIT
from sim import wilson

EFFORT = {   # field: random-deck games for the data signals · gauntlet: strong opponent decks to tune against ·
             # pop/gens/fit_games: deck search around each card · ab_games: with vs without the card · combo_games: per partner test
    'test': dict(field=120, g_gens=1, g_pop=2, g_games=2, g_keep=1, pop=3, gens=2, fit_games=2, ab_games=24, combo_games=16),
    'quick': dict(field=1100, g_gens=3, g_pop=6, g_games=6, g_keep=2, pop=6, gens=4, fit_games=8, ab_games=225, combo_games=110),
    'standard': dict(field=3000, g_gens=4, g_pop=8, g_games=8, g_keep=2, pop=8, gens=6, fit_games=11, ab_games=300, combo_games=225),
    'deep': dict(field=7500, g_gens=6, g_pop=10, g_games=9, g_keep=3, pop=10, gens=8, fit_games=15, ab_games=600, combo_games=450),
}
ARCHETYPES = {'Balanced': (1, 1, 1), 'Beast-heavy': (3, 1, 1), 'Warrior-heavy': (1, 3, 1), 'Lord-heavy': (1, 1, 3)}
LIFE_W = 18                          # one Life Card is worth about this much board value (same scale the bots use)
MAX_ACTIONS = 3000                   # loop guard: a game taking more actions than this is stopped and recorded
STALL_TURNS = 8                      # this many turns in a row with no Life Card lost, nothing slain and nothing new on the field = a stall
REPEAT_PLAYS = 4                     # one card's ability, Rune or revive used more times in one turn than a deck may hold copies (at most 4) = possible loop


def gauntlet_games(P): return len(ARCHETYPES) * P['g_gens'] * P['g_pop'] * P['g_games']
def job_games(P, pair=True): return P['pop'] * P['gens'] * P['fit_games'] + 2 * P['ab_games'] + (3 * P['combo_games'] if pair else 0)


def weight(bot):
    """How many fast-bot games one game of this bot is worth, for progress bars and time left (Spike and Planner are far slower)."""
    return getattr(BOTS.get(bot) if isinstance(bot, str) else bot, 'WEIGHT', 1)


def card_effort(effort, bot):
    """The settings of a card test: with a slow bot, fewer final games."""
    P = dict(EFFORT[effort])
    if bot in ('spike', 'planner'): P['ab_games'] = max(40, P['ab_games'] // 4); P['combo_games'] = max(30, P['combo_games'] // 4)
    return P


def job_units(P, pair, bot):
    """Progress units of one card job: deck-search games (fast bot) plus the test games, weighted by the test bot's speed."""
    return P['pop'] * P['gens'] * P['fit_games'] + weight(bot) * (2 * P['ab_games'] + (3 * P['combo_games'] if pair else 0))


def card_units(effort, bot, groups, pair):
    P = card_effort(effort, bot); return gauntlet_games(P) + groups * job_units(P, pair, bot)


def total_games(P, n_cards=None):
    n = len(POOL) if n_cards is None else n_cards
    return P['field'] + gauntlet_games(P) + n * job_games(P, pair=True)   # partner tests a card skips (no partner) count as played


# ------------------------------------------------------------------ measuring one game
class LoopGuard(Exception): pass


def holding(g, p):
    """Cards player p owns and has working for them: hand, Entities on either field (by owner, so borrowing an Entity
    for a turn is not card advantage), their Symbiotes and mounts, and Runes still in play."""
    n = len(g.P[p].hand) + len(g.P[p].runes)
    for q in (0, 1):
        for e in g.P[q].field:
            n += (e.card is not None and not e.tok and e.owner == p) + sum(c.owner == p for c in e.syms + e.tcards)
            if e.mount: n += (e.mount.owner == p) + sum(c.owner == p for c in e.mount.syms)
    return n


def board(g, p): return sum(fx.evalue(g, e) for e in g.P[p].field if not e.noslot)


def lead(g, p):
    """How far ahead player p is: Life Cards (weighted) plus board value, minus the opponent's."""
    return (len(g.P[p].life) - len(g.P[1 - p].life)) * LIFE_W + board(g, p) - board(g, 1 - p)


AB_CARD = {'mount': 'Mamalian'}


def action_card(g, p, a):
    P = g.P[p]; k = a[0]
    try:
        if k in ('summon', 'rune', 'mutate'): return P.hand[a[1]].d['name']
        if k == 'revive': return P.gy[a[1]].d['name']
        if k == 'ab':
            if a[1] == 'watunga': return 'Watunga'
            return AB_CARD.get(a[1]) or P.field[a[2]].d['name']
        if k == 'attack': return None
    except (IndexError, AttributeError): return None
    return None


class Tracker:
    """Attached to a Game (g.tr); the engine calls it at the start and end of every turn and around every action."""
    def __init__(s):
        s.opening = [set(), set()]; s.seen = [set(), set()]; s.meaningful = [0, 0]; s.n_actions = 0; s.recent = []; s.cur = None
        s.plays = []            # (player, card, kind, card advantage, board swing, lead before, turn)
        s.timeline = []         # (turn, player whose turn ended, lead from player 0's side, progress signature)
        s.turn_plays = Counter(); s.turn_cost = {}; s.repeats = []; s.fetched = Counter()

    def on_opening(s, g):
        for p in (0, 1):
            names = {c.d['name'] for c in g.P[p].hand} - {'Sparr'}; s.opening[p] = set(names); s.seen[p] = set(names)   # forget mulliganed hands

    def turn_start(s, g, p): s.turn_plays.clear(); s.turn_cost = {}

    def before(s, g, p, a):
        name = action_card(g, p, a); s.cur = (p, name)
        return (name, holding(g, p), holding(g, 1 - p), board(g, p) - board(g, 1 - p), lead(g, p))

    def after(s, g, p, a, tk):
        s.n_actions += 1; s.cur = None
        if s.n_actions > MAX_ACTIONS: raise LoopGuard()
        name, h0, o0, b0, l0 = tk; s.meaningful[p] += 1
        s.recent.append(f'P{p} {a[0]} {name or ""}'.strip()); del s.recent[:-30]
        if not name: return
        ca = (holding(g, p) - h0) - (holding(g, 1 - p) - o0); sw = (board(g, p) - board(g, 1 - p)) - b0
        s.plays.append((p, name, a[0], ca, sw, l0, g.turn_count))
        if a[0] not in ('ab', 'rune', 'revive'): return               # summoning 3 copies is normal; reusing one effect 4+ times is not
        s.turn_plays[name] += 1
        if s.turn_plays[name] == 1: s.turn_cost[name] = g.P[p].exerted
        if s.turn_plays[name] == min(REPEAT_PLAYS, LIMIT.get(DEFS[name]['rarity'], 3) + 1):   # more uses than copies allowed in a deck
            # free = no Sparr spent since the first use (no paid revives in between)
            s.repeats.append(dict(card=name, turn=g.turn_count, player=p, recent=list(s.recent[-12:]), free=g.P[p].exerted == s.turn_cost[name]))

    def turn_end(s, g, p):
        sig = (len(g.P[0].life), len(g.P[1].life), len(g.P[0].gy) + len(g.P[1].gy), sum(len(x.field) for x in g.P), len(s.plays))
        s.timeline.append((g.turn_count, p, lead(g, 0), sig))


_orig_collect = fx.collect


def _collect(g, p, pred, n=1, src='deck'):
    got = _orig_collect(g, p, pred, n, src)
    tr = getattr(g, 'tr', None)
    if tr and got:
        for x in got:
            tr.seen[p].add(x.d['name'])                                       # obtained by a search counts as drawn for the win rate
            if tr.cur and tr.cur[1]: tr.fetched[(tr.cur[1], src, x.d['name'])] += 1
    return got


fx.collect = _collect                 # record what search effects actually fetch (no change to what they do)


def play(decks, bot, seed, max_turns=200, track=True):
    g = Game(decks, [BOTS[bot](), BOTS[bot]()], seed=seed, max_turns=max_turns)
    if track: g.tr = Tracker()
    try: w = g.play()
    except LoopGuard: g.reason = 'loop_guard'; w = None
    return w, g


def stalled(g):
    """Longest run of turns in which nothing changed (no Life Card lost, nothing new in a Graveyard or on the field, nothing played)."""
    best = run = 0; last = None
    for _, _, _, sig in (g.tr.timeline if g.tr else []):
        run = run + 1 if sig == last else 0; best = max(best, run); last = sig
    return best


# ------------------------------------------------------------------ 2 + 3: reading the cards (no games)
POOL = [d for n, d in DEFS.items() if n != 'Sparr']


def _refresh(): POOL[:] = [d for n, d in DEFS.items() if n != 'Sparr']


import engine as _engine
_engine.ON_RELOAD.append(_refresh)
TARGET = [                                                           # what a search effect can fetch -> test for a card definition
    (r'level (\d+) Entity', lambda d, m: d['type'] in ENTITY and d['level'] == int(m.group(1))),
    (r'Rune card', lambda d, m: d['type'] == 'RUNE'), (r'Symbiote', lambda d, m: d['type'] == 'SYMBIOTE'),
    (r'Warrior', lambda d, m: d['type'] == 'WARRIOR'), (r'Beast', lambda d, m: d['type'] == 'BEAST'), (r'Lord', lambda d, m: d['type'] == 'LORD'),
    (r'Entity', lambda d, m: d['type'] in ENTITY), (r'Sparr', lambda d, m: False), (r'.*', lambda d, m: True)]
# What the rulings say about cards that skip the normal Sparr curve, or that can recur (adapted from the rulings worksheets)
FREE = {'Zanthopolis': 'plays a Rune from the Graveyard for free, ignoring its level', 'Grimly': 'revives with no Graveyard Cost',
        'Awaken': 'summons an Entity ignoring its level', 'Mirror': "uses the opponent's Sparr Level to summon", 'Swap': 'puts an Entity into play ignoring its level',
        'Watunga': 'comes back from the Graveyard with no Sparr paid', 'Amalgamation': 'makes an Entity out of Symbiotes with no summon cost',
        'Jak': 'copies an Entity without paying its level', 'Upgrade': 'attaches up to 3 Symbiotes, ignoring the per-turn limits',
        'Stoul': 'resurges a Sparr card (a free Sparr Level)', 'Narlah': 'resurges an Entity for 1 Sparr, letting it attack again',
        'Gogi': 'fetches a Sparr card (ramp)', 'Yaag': 'turns 2 spent Sparr into a card'}
RECUR = {'Zanthopolis': 'replays Runes from the Graveyard', 'Conjure': 'returns any card from the Graveyard', 'Ignar': 'shuffles slain Entities back into the deck',
         'Groak': 'revives itself with double ATK', 'Wixalon': "revives itself on the opponent's turn", 'Igli': 'collects Symbiotes from the Graveyard',
         'Goum': 'collects Symbiotes from the Graveyard', 'Skelecrypt': 'collects 3 cards from the Graveyard', 'Watunga': 'switches in from the Graveyard',
         'Regu': 'stays on the field after its host dies', 'Mog': 'stays on the field after its host dies'}


def tutors():
    """Every card that searches the deck or Graveyard: what it can fetch, how much of the pool that is, what it costs and how often."""
    out = {}
    for d in POOL:
        t = d['effect'] or ''; n = d['name']
        for m in re.finditer(r'(?:collect|Collect) (up to )?(\d+ |an? |one )?(.+?) from your (deck|Graveyard)', t):
            what = m.group(3); src = m.group(4).lower(); count = int(m.group(2)) if m.group(2) and m.group(2).strip().isdigit() else 1
            for pat, test in TARGET:
                mm = re.search(pat, what)
                if mm: share = sum(1 for x in POOL if test(x, mm)) / len(POOL); break
            if 'Sparr' in what: share = 0.0
            out.setdefault(n, []).append(dict(fetches=what.strip(), source=src, count=count, share=round(share, 3)))
        if n == 'Gnock': out[n] = [dict(fetches='any 2 of the top 6 cards', source='deck', count=2, share=1.0)]
        if n == 'Tythal': out[n] = [dict(fetches='1 of the top 2 cards', source='deck', count=1, share=1.0)]
        if n == 'Conjure': out[n] = [dict(fetches='any card except Conjure', source='graveyard', count=1, share=1.0)]
        if n == 'Raid': out.pop(n, None)
    for n, lst in out.items():
        d = DEFS[n]; t = d['effect'] or ''
        rep = d['type'] in ENTITY and not t.startswith('When summoned')                     # a permanent with an activated or triggered search
        cond = bool(re.search(r'\bif\b', t.split('collect')[0].split('Collect')[0], re.I))
        for x in lst:
            x.update(level=d['level'], repeatable=rep, conditional=cond, kind=d['type'],
                     cost=f"level {d['level']}" + (' Rune (the card itself)' if d['type'] == 'RUNE' else '') + (', once per turn' if rep else ', once') + (', conditional' if cond else ''))
            flags = []
            if x['share'] >= .4 and x['source'] == 'deck': flags.append('unrestricted')
            if (d['level'] or 9) <= 3: flags.append('cheap')
            if rep: flags.append('repeatable')
            if x['source'] == 'graveyard': flags.append('recursion')
            x['flags'] = flags
    return out


def stat_baseline():
    """Fit stats ~ level + Seals on the vanilla Entities (no effect text) and score every Entity against it.
    Stats = ATK + average of HP and weakened HP. Seals make an Entity harder to weaken, so they are worth something too."""
    ent = [d for d in POOL if d['type'] in ENTITY]
    stat = lambda d: d['atk'] + (d['hp'] + d['hp_weak']) / 2
    van = [d for d in ent if not d['has_effect']] or ent
    X = [(1.0, d['level'], d['seals'] or 0) for d in van]; y = [stat(d) for d in van]
    # least squares by the normal equations (3x3)
    A = [[sum(r[i] * r[j] for r in X) for j in range(3)] for i in range(3)]; b = [sum(r[i] * v for r, v in zip(X, y)) for i in range(3)]
    try: beta = _solve(A, b)
    except ZeroDivisionError: beta = [0.0, 60.0, 0.0]
    pred = lambda d: beta[0] + beta[1] * d['level'] + beta[2] * (d['seals'] or 0)
    res = [v - pred(d) for d, v in zip(van, y)]; sd = (sum(r * r for r in res) / max(len(res) - 3, 1)) ** .5 or 1.0
    gy = [(d['level'], d['gy_cost']) for d in ent if d['gy_cost'] is not None]
    mg = sum(c / max(l, 1) for l, c in gy) / max(len(gy), 1)
    sdg = (sum((c / max(l, 1) - mg) ** 2 for l, c in gy) / max(len(gy) - 1, 1)) ** .5 or 1.0
    out = {}
    for d in ent:
        out[d['name']] = dict(stats=round(stat(d)), expected=round(pred(d)), z=round((stat(d) - pred(d)) / sd, 2),
                              gy_z=round(-(d['gy_cost'] / max(d['level'], 1) - mg) / sdg, 2) if d['gy_cost'] is not None else 0)
    return out, dict(intercept=round(beta[0], 1), per_level=round(beta[1], 1), per_seal=round(beta[2], 1), sd=round(sd, 1), vanilla=len(van))


def _solve(A, b):
    n = len(b); M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-9: raise ZeroDivisionError
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]; M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def named_synergies():
    """Pairs where one card's text names another card (Igli and Goum, Oceaa and Aguos...). Pairs of Ancients are left out: a deck holds 1."""
    names = {d['name'] for d in POOL}; out = set()
    for d in POOL:
        for n in names:
            if n != d['name'] and re.search(r'\b' + re.escape(n) + r'\b', d['effect'] or ''):
                if DEFS[n]['rarity'] == 'ANCIENT' and d['rarity'] == 'ANCIENT': continue
                out.add(tuple(sorted((d['name'], n))))
    return sorted(out)


# ------------------------------------------------------------------ 5 + 6 + 7: the field of random decks
def field_study(P, bot, seed, tick, stop, note):
    rng = random.Random(seed)
    C = defaultdict(lambda: Counter())          # card -> counters
    G = Counter(); turns = []; reasons = Counter(); loops = []; repeats = []; errors = []; fetched = Counter()
    snow = defaultdict(lambda: [0, 0])          # turn index -> [games with a leader, leader won]
    snow_life = defaultdict(lambda: [0, 0])     # same, leader by Life Cards only
    plays_all = Counter(); ahead_all = [0, 0]; behind_all = [0, 0]
    noninter_w = Counter(); stall_c = Counter(); inter = Counter()
    for i in range(P['field']):
        if stop(): break
        if i % 100 == 0: note(f'Playing the field of random decks: {i} of {P["field"]} games')
        gs = rng.randrange(1 << 30); dr = random.Random(gs); decks = [start_deck(dr), start_deck(dr)]
        try: w, g = play(decks, bot, gs)
        except Exception as e:
            errors.append(f'seed {gs}: {e!r}'); tick(); continue
        tick(); tr = g.tr; G['games'] += 1; turns.append(g.turn_count); reasons[g.reason] += 1
        loops += [dict(l, seed=gs) for l in g.loops]; repeats += [dict(r, seed=gs, phase='repeat') for r in tr.repeats]; fetched.update(tr.fetched)
        if g.reason == 'loop_guard': loops.append(dict(turn=g.turn_count, player=None, phase='game', recent=tr.recent[-12:], seed=gs, runaway=True))
        if w is not None: G['decided'] += 1; G['first_wins'] += w == g.first
        # snowball: at the end of each round, who is ahead, and did they win?
        for t, pp, ld, sig in tr.timeline:
            if w is None or t > 24 or pp != 1 - g.first: continue        # once both players have had the turn
            if abs(ld) >= 1: s = snow[t]; s[0] += 1; s[1] += (ld > 0) == (w == 0)
            ll = sig[0] - sig[1]
            if ll: s = snow_life[t]; s[0] += 1; s[1] += (ll > 0) == (w == 0)
        # interaction health
        if w is not None:
            lo = 1 - w; m = tr.meaningful[lo]
            inter['decided'] += 1; inter['no_action'] += m == 0; inter['le2'] += m <= 2
            if m == 0: noninter_w.update(set(decks[w]) - {'Sparr'})
        st = stalled(g); inter['stalled'] += st >= STALL_TURNS or g.reason in ('turn_limit', 'loop_guard')
        if st >= STALL_TURNS or g.reason in ('turn_limit', 'loop_guard'):
            stall_c.update(set(decks[0]) | set(decks[1]))
        # per card
        res = [1.0 if w == p else .5 if w is None else 0.0 for p in (0, 1)]
        pl = [Counter(), Counter()]
        for (p, name, kind, ca, sw, l0, t) in tr.plays:
            pl[p][name] += 1; c = C[name]; c['plays'] += 1; c['ca'] += ca; c['ca2'] += ca * ca; c['swing'] += sw; c['swing2'] += sw * sw
            c['ab_plays'] += kind == 'ab'
            if l0 > 2: c['ahead_n'] += 1; c['ahead_w'] += res[p]; ahead_all[0] += 1; ahead_all[1] += res[p]
            elif l0 < -2: c['behind_n'] += 1; c['behind_w'] += res[p]; behind_all[0] += 1; behind_all[1] += res[p]
            plays_all[name] += 1
        pl = [Counter(g.plays[0]), Counter(g.plays[1])]                 # every play, including replies on the opponent's turn
        for p in (0, 1):
            deck = Counter(decks[p]); r = res[p]
            for name in deck:
                if name == 'Sparr': continue
                c = C[name]; c['deck_n'] += 1; c['deck_w'] += r; c['copies'] += deck[name]
                if name in tr.opening[p]: c['oh_n'] += 1; c['oh_w'] += r
                if name in tr.seen[p]: c['seen_n'] += 1; c['seen_w'] += r
                else: c['ns_n'] += 1; c['ns_w'] += r
                if pl[p][name]: c['pl_n'] += 1; c['pl_w'] += r; c['games_played'] += 1
                elif name in tr.seen[p]: c['dead_n'] += 1                 # drawn but never played
                else: c['np_n'] += 1; c['np_w'] += r
    T = sorted(turns) or [0]
    snowball = [dict(turn=t, games=v[0], leader_wins=v[1] / v[0]) for t, v in sorted(snow.items()) if v[0] >= 30]
    snowball_life = [dict(turn=t, games=v[0], leader_wins=v[1] / v[0]) for t, v in sorted(snow_life.items()) if v[0] >= 30]
    overall = dict(games=G['games'], errors=len(errors), error_sample=errors[0] if errors else None,
                   first_player=G['first_wins'] / max(G['decided'], 1), first_ci=wilson(G['first_wins'], G['decided']), decided=G['decided'],
                   avg_turns=sum(T) / len(T), median_turns=T[len(T) // 2], p10_turns=T[len(T) // 10], p90_turns=T[9 * len(T) // 10],
                   reasons=dict(reasons), no_action=inter['no_action'] / max(inter['decided'], 1), few_actions=inter['le2'] / max(inter['decided'], 1),
                   stalled=inter['stalled'] / max(G['games'], 1), snowball=snowball, snowball_life=snowball_life,
                   ahead_wr=ahead_all[1] / max(ahead_all[0], 1), behind_wr=behind_all[1] / max(behind_all[0], 1))
    return C, overall, dict(loops=loops, repeats=repeats, fetched=fetched, noninter=noninter_w, stall=stall_c, ngames=G['games'],
                            n_noninter=inter['no_action'], n_stall=inter['stalled'])


# ------------------------------------------------------------------ head-to-head tests (the same deck with and without)
def ab_test(names, games, bot, seed, tick, stop, decks=None):
    """Play a deck with the card(s) against the identical deck without them. decks=(with, without) fixes the two decks,
    decks=f(seed) builds them per game; otherwise each game adds the card(s) to a fresh random deck."""
    rng = random.Random(seed); w = l = d = fast = fast_base = wins_t = base_t = 0; loops = []; errors = 0; plays = 0; turns = 0
    for i in range(games):
        if stop(): break
        gs = rng.randrange(1 << 30)
        if callable(decks): a, base = decks(gs)                             # built per game (a fresh replacement each time)
        elif decks: a, base = decks
        else:
            dr = random.Random(gs); base = start_deck(dr); a = base
            for j, nm in enumerate(names): a = force_card(a, nm, random.Random(gs + 7 + j), protect=names)
        if not legal(a): tick(); continue
        try: r, g = play([a, base], bot, gs)
        except Exception: errors += 1; tick(); continue
        tick(); loops += [dict(x, seed=gs) for x in g.loops] + ([dict(turn=g.turn_count, phase='game', recent=g.tr.recent[-12:], seed=gs, runaway=True)] if g.reason == 'loop_guard' else [])
        loops += [dict(x, seed=gs, repeat=True, phase='repeat') for x in g.tr.repeats if x['player'] == 0]
        plays += sum(g.plays[0].get(n, 0) for n in names); turns += g.turn_count
        if r == 0: w += 1; wins_t += g.turn_count; fast += g.turn_count <= FAST[0]
        elif r == 1: l += 1; base_t += g.turn_count; fast_base += g.turn_count <= FAST[0]
        else: d += 1
    lo, hi = wilson(w, w + l)
    return dict(cards=list(names), games=w + l + d, wins=w, losses=l, draws=d, rate=w / max(w + l, 1), lo=lo, hi=hi, errors=errors,
                fast=fast / max(w, 1), fast_base=fast_base / max(l, 1), win_turn=wins_t / max(w, 1), loss_turn=base_t / max(l, 1),
                plays=plays / max(w + l + d, 1), loops=loops[:5], nloops=len(loops), avg_turns=turns / max(w + l + d, 1))


FAST = [6]          # "wins by a set turn": set from the field's 10th percentile game length


def verdict(t):
    if t is None: return None
    if t['lo'] >= .58: return 'BROKEN'
    if t['lo'] >= .54: return 'OVERPOWERED'
    if t['lo'] >= .515: return 'STRONG'
    if t['hi'] < .485: return 'WEAK'
    return 'BALANCED'


def logit(p): p = min(max(p, .01), .99); return math.log(p / (1 - p))


def synergy(t, singles):
    """How much better the cards do together than the sum of their separate effects (log-odds), as a z score."""
    if any(s is None for s in singles): return None
    se = lambda q, m: 1 / math.sqrt(max(m * min(max(q, .01), .99) * (1 - min(max(q, .01), .99)), 1))
    n = t['wins'] + t['losses']
    z = (logit(t['rate']) - sum(logit(s['rate']) for s in singles)) / math.sqrt(se(t['rate'], n) ** 2 + sum(se(s['rate'], s['wins'] + s['losses']) ** 2 for s in singles))
    return round(z, 2)


# ------------------------------------------------------------------ archetype search: what the strongest decks of each style play
def _mutate_typed(deck, rng):
    """Swap one non-Sparr card for another of the same kind (same Entity type, or Rune for Rune, Symbiote for Symbiote), staying legal."""
    for _ in range(30):
        t = list(deck); i = rng.choice([k for k, n in enumerate(t) if n != 'Sparr']); kind = DEFS[t[i]]['type']
        t[i] = rng.choice([d['name'] for d in POOL if d['type'] == kind])
        if legal(t): return t
    return deck


def archetype_search(P, bot, seed, tick, stop, note):
    rng = random.Random(seed); out = {}
    for ai, (arch, mix) in enumerate(ARCHETYPES.items()):
        pop = [dict(deck=random_deck(rng, sparr=rng.randint(11, 16), runes=rng.randint(3, 8), symbiotes=rng.randint(2, 6), mix=mix, curve=False), w=0.0, n=0) for _ in range(P['arch_pop'])]
        fit = lambda m: (m['w'] + 3) / (m['n'] + 6); keep = []
        for gen in range(P['arch_gens']):
            if stop(): break
            note(f'Archetype search: best {arch} decks, generation {gen + 1} of {P["arch_gens"]}')
            for m in pop:
                for _ in range(P['arch_games']):
                    gs = rng.randrange(1 << 30)
                    try: r, _g = play([m['deck'], start_deck(random.Random(gs))], bot, gs, track=False)
                    except Exception: r = 1
                    m['w'] += 1 if r == 0 else .5 if r is None else 0; m['n'] += 1; tick()
            pop.sort(key=fit, reverse=True)
            if gen == P['arch_gens'] - 1: break
            surv = pop[:max(2, len(pop) // 3)]
            pop = surv + [dict(deck=_mutate_typed(_mutate_typed(rng.choice(surv)['deck'], rng), rng), w=0.0, n=0) for _ in range(P['arch_pop'] - len(surv))]
        top = pop[:P['arch_keep']]
        out[arch] = dict(decks=[m['deck'] for m in top], rate=[round(fit(m), 3) for m in top])
    share = defaultdict(dict)
    for arch, v in out.items():
        N = len(v['decks'])
        for n in {x for d in v['decks'] for x in d} - {'Sparr'}: share[n][arch] = sum(n in d for d in v['decks']) / N
    return out, share


# ------------------------------------------------------------------ testing each card in a deck built around it
def gauntlet(P, bot, seed, tick, stop, note):
    """Strong opponents to tune decks against: the best few decks of each style from a short archetype search."""
    G = dict(arch_gens=P['g_gens'], arch_pop=P['g_pop'], arch_games=P['g_games'], arch_keep=P['g_keep'])
    arch, _ = archetype_search(G, bot, seed, tick, stop, note)
    decks = [d for v in arch.values() for d in v['decks']]
    return decks or [start_deck(random.Random(seed))], {a: v['rate'] for a, v in arch.items()}


def best_partner(deck, names, partners):
    c = Counter(deck)
    opts = [(w, c[n], n) for n, w in partners.items() if w >= 2 and c[n] and n not in names
            and not (DEFS[n]['rarity'] == 'ANCIENT' and any(DEFS[x]['rarity'] == 'ANCIENT' for x in names))]
    return max(opts)[2] if opts else None


def card_job(j):
    """Build a deck around j['cards'], test the card(s) in it with and without, and test the card with its best partner.
    A top-level function so it can run in a worker process."""
    names = list(j['cards']); rng = random.Random(j['seed']); P = j['P']; partners = j['partners']; tb = j['test_bot']
    nothing = lambda *a: None; never = lambda: False

    def result(d, opp, gs):
        try: r, _ = play([d, opp], j['build_bot'], gs, track=False)
        except Exception: return 0.0
        return 1.0 if r == 0 else .5 if r is None else 0.0
    deck, fit = builder.build(names, rng, partners, result, j['gauntlet'], P)
    p = best_partner(deck, names, partners) if j.get('pair') else None
    if j.get('pair') and not p: skipped(weight(tb) * 3 * j['combo_games'])   # no partner to test with: count those games as done now
    W = lambda d, ns, gs, ex=(): builder.without(d, ns, random.Random(gs), exclude=ex)      # an average card in their place, fresh each game
    ab = ab_test(names, j['ab_games'], tb, j['seed'] + 1, nothing, never, decks=lambda gs: (deck, W(deck, names, gs)))
    c = Counter(deck)
    linked = sorted(((n, c[n], round(w, 1)) for n, w in partners.items() if c[n] and n not in names and w >= 1), key=lambda x: (-x[2], -x[1]))
    rnd = ab_test(names, j['ab_games'], tb, j['seed'] + 5, nothing, never)    # the same test in random (average) decks, for comparison
    out = dict(cards=names, deck=dict(sorted(c.items(), key=lambda x: (x[0] != 'Sparr', builder.cat(x[0]), x[0]))), fitness=fit, ab=ab,
               ab_random=rnd, partners=[list(x) for x in linked[:8]], pair=None)
    if p:
        ip = [i for i, n in enumerate(deck) if n == p]; ia = [i for i, n in enumerate(deck) if n in names]

        def four(gs):
            """deck with both, with neither, with only the card(s), with only the partner: the same replacements throughout."""
            none = W(W(deck, names, gs, [p]), [p], gs + 1, names)
            only_a = list(deck); only_p = list(deck)
            for i in ip: only_a[i] = none[i]
            for i in ia: only_p[i] = none[i]
            return none, only_a, only_p
        g = j['combo_games']
        t = ab_test(names + [p], g, tb, j['seed'] + 2, nothing, never, decks=lambda gs: (deck, four(gs)[0]))
        ta = ab_test(names, g, tb, j['seed'] + 3, nothing, never, decks=lambda gs: (four(gs)[1], four(gs)[0]))
        tp = ab_test([p], g, tb, j['seed'] + 4, nothing, never, decks=lambda gs: (four(gs)[2], four(gs)[0]))
        if t['games'] and ta['games'] and tp['games']:
            z = synergy(t, [ta, tp])
            t.update(z=z, singles=[ta['rate'], tp['rate']], combo=bool(z is not None and z >= 2.5 and t['rate'] >= max(ta['rate'], tp['rate']) + .02),
                     named=partners.get(p, 0) >= 3, fast_flag=bool(t['wins'] >= 15 and t['fast'] >= .25 and t['fast'] >= 2 * max(t['fast_base'], .05)),
                     context=' + '.join(names))
            out['pair'] = t
    return out


CREDIT = [None]     # adds games a job skips (e.g. no partner to test with) to the progress count, so the bar does not jump at the end


def skipped(units):
    if CREDIT[0] and units > 0: CREDIT[0](units)


def _init_worker(power, fast, beat=None):
    B.POWER.clear(); B.POWER.update(power); FAST[0] = fast; wlog.mark('ready')
    if beat is not None:                                 # heartbeat: count every finished game, so the main process can tell slow from stuck
        def credit(k): beat.value += k
        CREDIT[0] = credit
        play0 = _engine.Game.play
        def play(g, *a, **k):
            try: return play0(g, *a, **k)
            finally: beat.value += getattr(g.bots[0], 'WEIGHT', 1)
        _engine.Game.play = play


def workers():
    import os
    if os.environ.get('IGNARIS_WORKERS', '').isdigit(): return max(1, int(os.environ['IGNARIS_WORKERS']))   # set by the Windows build check
    return max(1, min(8, (os.cpu_count() or 2) - 1))


WORKER_WAIT = 300            # seconds without a single finished game (in any worker) before the worker processes are given up on.
                             # Not per card: one card can take many minutes on a slow PC or with the Planner/Spike bots.
WORKER_START = 150           # seconds for the worker processes to start and answer at all


SERIAL = ['']                # why the worker processes were given up on ('' = they are in use): shown with the progress


def _why_not(ex, e):
    """How far the worker processes got, for the message when they do not answer (e.g. '7 launched, 7 running; 7 started, 0 ready')."""
    try:
        ps = list((getattr(ex, '_processes', None) or {}).values()); got = wlog.furthest(); pids = {p.pid for p in ps}
        step = lambda k: sum(1 for pid, s in got.items() if pid in pids and wlog.STEPS.index(s) >= k)
        return (f'{len(ps)} launched, {sum(p.is_alive() for p in ps)} running; {step(0)} started, {step(1)} loaded the card engine, '
                f'{step(2)} ready' + (f'; exit codes {sorted({p.exitcode for p in ps if p.exitcode is not None})}' if any(p.exitcode is not None for p in ps) else ''))
    except Exception as x: return f'{e.__class__.__name__}; no details: {x.__class__.__name__}'


def _ping(_=None):
    return True


def run_jobs(jobs, on_done, stop, n_workers=None, note=None, played=None, fn=None):
    """Run card jobs on every spare CPU core, or one at a time if worker processes are not available.
    A worker that crashes or never answers does not stall the test: the rest are then run here, one at a time.
    played(n), if given, hears how many games the jobs have finished so far (for a progress bar that moves during a job).
    fn runs one job (a top-level function, so worker processes can run it); card_job by default."""
    import time
    n_workers = workers() if n_workers is None else n_workers; out = []; done = set(); note = note or (lambda m: None); SERIAL[0] = ''
    played = played or (lambda n: None); extra = [0]; fn = fn or card_job
    if n_workers > 1 and len(jobs) > 1:
        ex = None
        try:
            from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
            import multiprocessing as mp
            ctx = mp.get_context(); beat = ctx.Value('q', 0, lock=False); seen = 0; wlog.reset()
            ex = ProcessPoolExecutor(n_workers, mp_context=ctx, initializer=_init_worker, initargs=(dict(B.POWER), FAST[0], beat))
            # every worker must start and answer before the cards are handed out (security software can hold them back)
            try:
                for f in [ex.submit(_ping) for _ in range(n_workers)]: f.result(timeout=WORKER_START)
            except Exception as e: raise RuntimeError(f'did not start within {WORKER_START} s ({_why_not(ex, e)})') from e
            pending = {ex.submit(fn, jb): jb for jb in jobs}; last = time.time()
            while pending:
                if stop(): return out
                fin, _ = wait(list(pending), timeout=2, return_when=FIRST_COMPLETED)
                for f in fin:
                    jb = pending.pop(f); r = f.result()
                    out.append(r); done.add(id(jb)); on_done(r); last = time.time()
                if beat.value != seen: seen = beat.value; last = time.time(); played(seen)   # games are still finishing: slow, not stuck
                if pending and time.time() - last > WORKER_WAIT:
                    raise TimeoutError(f'stopped finishing games for {WORKER_WAIT // 60} min' if WORKER_WAIT >= 120 else f'stopped finishing games for {WORKER_WAIT} s')
            return out
        except Exception as e:
            print('worker processes failed, testing one card at a time:', repr(e), flush=True)
            SERIAL[0] = str(e) if isinstance(e, (RuntimeError, TimeoutError)) and str(e).startswith(('did not', 'stopped')) else f'failed ({e.__class__.__name__}: {str(e)[:80]})'
            note(f'Worker processes {SERIAL[0]}: testing the remaining cards one at a time (slower)')
            try: extra[0] = beat.value
            except Exception: pass
        finally:
            if ex is not None:
                for p in list((getattr(ex, '_processes', None) or {}).values()):
                    try: p.terminate()
                    except Exception: pass
                ex.shutdown(wait=False, cancel_futures=True)
    n = [extra[0]]; orig = _engine.Game.play; shown = [0.0]

    def play(g, *a, **k):                                                   # count the games played here, for the progress bar
        try: return orig(g, *a, **k)
        finally:
            n[0] += getattr(g.bots[0], 'WEIGHT', 1)
            if time.time() - shown[0] > 0.5: shown[0] = time.time(); played(n[0])
    _engine.Game.play = play

    def credit(k):
        n[0] += k
    CREDIT[0] = credit
    try:
        for jb in jobs:
            if stop(): break
            if id(jb) in done: continue
            r = fn(jb); out.append(r); on_done(r)
    finally: _engine.Game.play = orig; CREDIT[0] = None
    return out


def make_jobs(groups, P, gaunt, link, seed, build_bot, test_bot, ab_games=None, pair=True):
    jobs = []
    for k, names in enumerate(groups):
        partners = Counter()
        for n in names:
            for m, w in link.get(n, {}).items():
                if m not in names: partners[m] = max(partners[m], w)
        jobs.append(dict(cards=list(names), seed=seed + 7919 * (k + 1), P=P, gauntlet=gaunt, partners=dict(partners), build_bot=build_bot,
                         test_bot=test_bot, ab_games=ab_games or P['ab_games'], combo_games=P['combo_games'], pair=pair))
    return jobs


def test_cards(groups, effort='quick', bot='careful', seed=1, progress=None, stop=None, note=None):
    """Test chosen cards (each group is one card, or several tested together): build a deck around each group, then play it
    with and without. Decks are built with a fast bot; with Spike, only the final games use Spike (fewer of them)."""
    P = card_effort(effort, bot); stop = stop or (lambda: False); note = note or (lambda m: None); progress = mono(progress)
    build_bot = bot if bot in ('careful', 'greedy') else 'careful'
    pair = all(len(g) == 1 for g in groups); unit = job_units(P, pair, bot)
    total = card_units(effort, bot, len(groups), pair); done = [0]

    def tick(k=1):
        before = done[0]; done[0] += k
        if progress and (done[0] // 25 > before // 25 or k > 1): progress(min(done[0], total), total)
    note('Building strong opponent decks to tune against')
    gaunt, _ = gauntlet(P, build_bot, seed + 7, tick, stop, note)
    jobs = make_jobs(groups, P, gaunt, card_links(), seed, build_bot, bot, pair=pair); out = []

    def got(r):
        out.append(r); tick(unit); note(f'Tested {len(out)} of {len(jobs)}: {" + ".join(r["cards"])}' + (f' · one card at a time (worker processes {SERIAL[0]})' if SERIAL[0] else ''))
    if not stop():
        note(f'Building a deck around {jobs[0]["cards"][0] if len(jobs) == 1 else str(len(jobs)) + " cards"} and testing it')
        run_jobs(jobs, got, stop, note=note, played=live(progress, done, total, len(jobs) * unit))
    return out


def live(progress, done, total, span):
    """A progress callback for run_jobs: moves the bar as games finish inside the card jobs, never past what is left,
    never backwards (finished jobs add their full share through tick)."""
    base = done[0]

    def f(n):
        if progress: progress(min(base + max(done[0] - base, min(n, span - 1)), total), total)
    return f


def mono(progress):
    """A progress callback that never goes backwards (finished jobs and games inside jobs both report)."""
    if not progress: return progress
    top = [0]

    def f(d, t):
        if d >= top[0]: top[0] = d; progress(d, t)
    return f


def card_links(tut=None):
    return builder.links(named_synergies(), tut if tut is not None else tutors(), _fits)


# ------------------------------------------------------------------ putting it together
def zscore(vals):
    xs = [v for v in vals.values() if v is not None]
    if len(xs) < 3: return {k: 0.0 for k in vals}
    m = sum(xs) / len(xs); sd = (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** .5 or 1.0
    return {k: (0.0 if v is None else (v - m) / sd) for k, v in vals.items()}


def rate(n, w): return w / n if n else None


def card_rows(C, overall, ext, tut, stats):
    rows = {}; base_ahead = overall['ahead_wr']; base_behind = overall['behind_wr']
    for d in POOL:
        n = d['name']; c = C.get(n, Counter()); seen, ns = c['seen_n'], c['ns_n']
        gih = rate(seen, c['seen_w']); gns = rate(ns, c['ns_w']); iwd = gih - gns if gih is not None and gns is not None and seen >= 20 and ns >= 20 else None
        se = math.sqrt(.25 / max(seen, 1) + .25 / max(ns, 1)); iwd_z = iwd / se if iwd is not None else None
        plays = c['plays']; ca = c['ca'] / plays if plays else None
        ca_sd = math.sqrt(max(c['ca2'] / plays - ca * ca, 0)) if plays else None
        row = dict(card=n, type=d['type'], set=d['set'], rarity=d['rarity'], level=d['level'], decks=c['deck_n'],
                   deck_wr=rate(c['deck_n'], c['deck_w']), oh_wr=rate(c['oh_n'], c['oh_w']), oh_n=c['oh_n'], gih_wr=gih, gns_wr=gns, iwd=iwd, iwd_z=iwd_z,
                   played_wr=rate(c['pl_n'], c['pl_w']), notplayed_wr=rate(c['np_n'], c['np_w']),
                   play_rate=c['games_played'] / c['deck_n'] if c['deck_n'] else None,
                   dead_rate=c['dead_n'] / seen if seen else None,
                   plays_per_game=plays / c['deck_n'] if c['deck_n'] else None,
                   ca=ca, ca_n=plays, repeatable=bool(c['ab_plays']) or (d['type'] in ENTITY and (d['effect'] or '').startswith(('Once per turn', 'While', 'If'))),
                   swing=c['swing'] / plays if plays else None,
                   ahead_wr=rate(c['ahead_n'], c['ahead_w']), behind_wr=rate(c['behind_n'], c['behind_w']), ahead_n=c['ahead_n'], behind_n=c['behind_n'],
                   tutor=tut.get(n), stat=stats.get(n), free=FREE.get(n), recursion=RECUR.get(n))
        row['snow'] = (row['ahead_wr'] - base_ahead) if row['ahead_wr'] is not None and c['ahead_n'] >= 25 else None
        row['comeback'] = (row['behind_wr'] - base_behind) if row['behind_wr'] is not None and c['behind_n'] >= 25 else None
        nint = ext['noninter'].get(n, 0); row['noninter_lift'] = (nint / max(ext['n_noninter'], 1)) / max(c['deck_n'] / max(2 * ext['ngames'], 1), 1e-3) if ext['n_noninter'] >= 10 and nint >= 5 else None
        nst = ext['stall'].get(n, 0); row['stall_lift'] = (nst / max(ext['n_stall'], 1)) / max(c['deck_n'] / max(2 * ext['ngames'], 1), 1e-3) if ext['n_stall'] >= 10 and nst >= 5 else None
        rows[n] = row
    # Improvement when drawn has a shared bias (cards drawn in longer or better-going games); judge each card against the average card
    ws = [(r['iwd'], C[n]['seen_n']) for n, r in rows.items() if r['iwd'] is not None]
    avg = sum(x * k for x, k in ws) / max(sum(k for _, k in ws), 1) if ws else 0.0
    for n, r in rows.items():
        r['iwd_raw'] = r['iwd']
        if r['iwd'] is not None:
            c = C[n]; se = math.sqrt(.25 / max(c['seen_n'], 1) + .25 / max(c['ns_n'], 1)); r['iwd'] = r['iwd'] - avg; r['iwd_z'] = r['iwd'] / se
    overall['iwd_avg'] = avg
    return rows


SEVERITY = ['WEAK', 'BALANCED', 'STRONG', 'OVERPOWERED', 'BROKEN']


def worst(*tiers):
    """The more severe verdict: a card that is too strong in either kind of deck is a problem. Weak only if weak in both."""
    ts = [t for t in tiers if t]
    if not ts: return None
    strong = [t for t in ts if t not in ('WEAK', 'BALANCED')]
    if strong: return max(strong, key=SEVERITY.index)
    return 'WEAK' if all(t == 'WEAK' for t in ts) else 'BALANCED'


def score(rows, ab, share, abr=None):
    """Overall power (0-100, 50 = average) and a tier, from every signal that has enough data."""
    ca_z = zscore({n: r['ca'] if r['ca_n'] >= 20 else None for n, r in rows.items()})
    sw_z = zscore({n: r['swing'] if r['ca_n'] >= 20 else None for n, r in rows.items()})
    for n, r in rows.items():
        parts = []                                                        # (weight, z)
        if r['iwd_z'] is not None: parts.append((3.0, max(-4, min(4, r['iwd_z']))))
        t = ab.get(n); tr = (abr or {}).get(n)
        for x, wt in ((t, 4.0 if not tr else 2.5), (tr, 2.5)):
            if x and x['wins'] + x['losses']:
                se = math.sqrt(.25 / max(x['wins'] + x['losses'], 1)); parts.append((wt, max(-5, min(5, (x['rate'] - .5) / se))))
        if r['played_wr'] is not None and r['notplayed_wr'] is not None and r['ca_n'] >= 20:
            parts.append((1.0, max(-3, min(3, (r['played_wr'] - r['notplayed_wr']) / .05))))
        if r['ca_n'] >= 20: parts.append((1.0 + (0.5 if r['repeatable'] else 0), ca_z[n]))
        if r['ca_n'] >= 20: parts.append((0.7, sw_z[n]))
        if r['stat']: parts.append((0.6, r['stat']['z']))
        wsum = sum(w for w, _ in parts)
        z = sum(w * x for w, x in parts) / wsum if wsum else 0.0
        r['power'] = round(50 + 12 * z, 1); r['power_z'] = round(z, 2); r['ab'] = t; r['ab_random'] = tr; r['ab_verdict'] = verdict(t); r['random_verdict'] = verdict(tr)
        avg = sum(share.values()) / len(share) if share else 0
        r['built_share'] = share.get(n); r['auto_include'] = bool(share.get(n) is not None and share[n] >= .5 and share[n] >= 2.5 * avg)
        tier = worst(verdict(t), verdict(tr)) if (t or tr) else None
        if not tier:
            if r['iwd'] is not None and r['iwd_z'] is not None:
                if r['iwd'] >= .12 and r['iwd_z'] >= 4: tier = 'BROKEN'
                elif r['iwd'] >= .07 and r['iwd_z'] >= 3: tier = 'OVERPOWERED'
                elif r['iwd'] >= .035 and r['iwd_z'] >= 2: tier = 'STRONG'
                elif r['iwd'] <= -.035 and r['iwd_z'] <= -2: tier = 'WEAK'
                else: tier = 'BALANCED'
            else: tier = 'UNKNOWN'
        r['tier'] = tier
        r['blind'] = r['dead_rate'] is not None and r['dead_rate'] >= .75 and r['type'] != 'SYMBIOTE' and (r['decks'] or 0) >= 40


def reasons(r, combos):
    """Plain-English evidence for one card, strongest first. Each item: (kind, text)."""
    out = []
    if r.get('loop_games', 0) >= 2 and r.get('loop_hits', 0) >= 3:
        out.append(('loop', f"Possible unbounded loop: its effect was used more times in one turn than a deck can hold copies, for no Sparr, or took over a whole turn until the loop guard stopped it, {r['loop_hits']} times in {r['loop_games']} games. Look at its wording for a missing 'once per turn'."))
    t = r['ab']
    if t: out.append(('ab', f"In a deck built around it, the deck beats the same deck with an average card in its place {t['rate']:.0%} of the time (95% range {t['lo']:.0%}-{t['hi']:.0%})."))
    tr = r.get('ab_random')
    if tr: out.append(('ab', f"In random decks, adding it wins {tr['rate']:.0%} against the same deck without it (95% range {tr['lo']:.0%}-{tr['hi']:.0%})" + (": strong in average decks, less so in a tuned one." if t and tr['lo'] > t['hi'] - .02 else ".")))
    if r['iwd'] is not None and abs(r['iwd_z'] or 0) >= 2:
        out.append(('data', f"Decks win {r['gih_wr']:.0%} when they draw it and {r['gns_wr']:.0%} when they don't: {r['iwd']:+.1%} compared with the average card."))
    if r['ca'] is not None and r['ca_n'] >= 20 and r['ca'] >= .6:
        out.append(('ca', f"Card advantage: {r['ca']:+.1f} cards per play" + (', and it can do it again every turn' if r['repeatable'] else '') + '.'))
    for x in r['tutor'] or []:
        f = x['flags']
        if 'unrestricted' in f or ('cheap' in f and 'repeatable' in f):
            out.append(('tutor', f"Searches for {x['fetches']} ({x['share']:.0%} of the card pool) from the {x['source']}, {x['cost']}."))
    if r['free']: out.append(('free', f"Skips the Sparr curve: {r['free']}."))
    if r['stat'] and r['stat']['z'] >= 1.5:
        out.append(('stats', f"Stats {r['stat']['stats']} against an expected {r['stat']['expected']} for its level and Seals ({r['stat']['z']:+.1f} standard deviations)."))
    if r['snow'] is not None and r['snow'] >= .06 and (r['swing'] or 0) > 0:
        out.append(('snow', f"Snowballs: played while ahead, its player wins {r['ahead_wr']:.0%} (all cards: {r['ahead_wr'] - r['snow']:.0%})."))
    if r['comeback'] is not None and r['comeback'] >= .08:
        out.append(('comeback', f"Comeback card: played while behind, its player still wins {r['behind_wr']:.0%} (all cards: {r['behind_wr'] - r['comeback']:.0%})."))
    if r.get('auto_include'): out.append(('meta', f"Chosen for {r['built_share']:.0%} of the decks built around other cards: an auto-include."))
    for c in combos:
        if r['card'] in c['cards'] and c.get('combo'):
            out.append(('combo', f"Combo with {' + '.join(x for x in c['cards'] if x != r['card'])}: together {c['rate']:.0%} head to head (synergy z {c['z']:+.1f})."))
    if r['noninter_lift'] and r['noninter_lift'] >= 1.8: out.append(('inter', f"Shows up {r['noninter_lift']:.1f}x as often as usual in games the loser never got to act in."))
    if r['stall_lift'] and r['stall_lift'] >= 1.8: out.append(('stall', f"Shows up {r['stall_lift']:.1f}x as often as usual in stalled games."))
    if r['blind']: out.append(('blind', f"The bots rarely play it once drawn ({r['dead_rate']:.0%} of the time it stays in hand): its rating is unreliable."))
    if r['recursion']: out.append(('recur', f"Recursion: {r['recursion']}."))
    if r.get('paid_repeats', 0) >= 3: out.append(('recur', f"Used 4 or more times in one turn {r['paid_repeats']} times, paying for revives in between (bounded, but a strong engine)."))
    return out


def abuse(r):
    """Will players build around it? Strong, cheap to include, and repeatable or everywhere."""
    if r['tier'] not in ('BROKEN', 'OVERPOWERED', 'STRONG'): return None
    why = []
    if r.get('auto_include'): why.append('goes in almost every deck')
    if any('unrestricted' in x['flags'] or 'repeatable' in x['flags'] for x in r['tutor'] or []): why.append('repeatable or open search')
    if r['repeatable'] and (r['ca'] or 0) >= .5: why.append('repeatable card advantage')
    if r['free']: why.append('cheats on cost')
    if (r['play_rate'] or 0) >= .6: why.append('always played when drawn')
    if r.get('loop_games', 0) >= 2 and r.get('loop_hits', 0) >= 3: why.insert(0, 'unbounded loop')
    if r['tier'] in ('BROKEN', 'OVERPOWERED') and not why: why.append('wins too often to ignore')
    return ', '.join(why) or None


def run_balance(effort='quick', bot='careful', seed=1, progress=None, stop=None, note=None, teach=True, data_dir=None, only=None):
    P = EFFORT[effort]; t0 = time.time(); total = total_games(P, len(only) if only else None); done = [0]; progress = mono(progress)
    stop = stop or (lambda: False); note_fn = note or (lambda m: True)

    def tick(k=1):
        before = done[0]; done[0] += k
        if progress and (done[0] // 25 > before // 25): progress(min(done[0], total), total)

    # 2 + 3: the cards themselves
    tut = tutors(); stats, baseline = stat_baseline(); syn = named_synergies()

    # 5 + 6 + 7: a big field of random decks
    note_fn('Playing the field of random decks'); C, overall, ext = field_study(P, bot, seed, tick, stop, note_fn)
    FAST[0] = max(overall['p10_turns'], 2)
    rows = card_rows(C, overall, ext, tut, stats)
    score(rows, {}, {})                                                     # first pass: data only

    # teach the bots: rate every card and let them value it when fetching, keeping and summoning
    taught = 0
    if teach:
        taught = B.set_power({n: r['power_z'] for n, r in rows.items() if r['decks'] >= 40 and not r['blind']}, data_dir)

    # 4: every card in a deck built around it. Each deck starts from the card's partners (cards that name it, searches
    # that fetch it, its type's support) and the strongest cards that fit, and is tuned against a gauntlet of strong decks.
    # Then the deck plays the same deck without the card, and the card is tested with its best partner.
    note_fn('Building strong opponent decks to tune against')
    gaunt, gaunt_rates = gauntlet(P, bot, seed + 7, tick, stop, note_fn) if not stop() else ([], {})
    link = card_links(tut)
    names = [n for n in (only or [d['name'] for d in POOL]) if n in DEFS and n != 'Sparr']
    jobs = make_jobs([[n] for n in names], P, gaunt, link, seed, bot, bot)
    ab = {}; abr = {}; built = {}; combos = []; per = job_games(P, pair=True)

    def done_card(r):
        n = r['cards'][0]; ab[n] = r['ab']; abr[n] = r['ab_random']; built[n] = r; tick(per)
        if r['pair']: combos.append(r['pair'])
        note_fn(f'Tested {len(ab)} of {len(jobs)} cards in decks built around them (last: {n})' + (f' · one card at a time (worker processes {SERIAL[0]})' if SERIAL[0] else ''))
    note_fn(f'Building a deck around each of {len(jobs)} cards and testing it')
    if gaunt and not stop(): run_jobs(jobs, done_card, stop, note=note_fn, played=live(progress, done, total, len(jobs) * per))
    best = {}
    for c in combos:                                                     # one entry per pair: keep the stronger evidence
        k = tuple(sorted(c['cards']))
        if k not in best or (c['z'] or -9) > (best[k]['z'] or -9): best[k] = c
    combos = sorted(best.values(), key=lambda c: -(c['z'] or -9))
    # how often each card was chosen for the decks built around other cards (an auto-include shows up everywhere)
    share = {}
    if built:
        for n in [d['name'] for d in POOL]:
            others = [r for k, r in built.items() if k != n]
            if others: share[n] = sum(1 for r in others if n in r['deck']) / len(others)

    # loops: which card dominates the actions in each capped turn, runaway game or repeated play
    loops = ext['loops'] + [x for c in combos + list(ab.values()) + list(abr.values()) for x in c.get('loops', [])]; repeats = ext['repeats']
    dom = Counter(); seeds = defaultdict(set); paid = Counter()
    for l in loops + repeats:
        names = [x.split(' ', 2)[2] for x in l.get('recent', []) if x.count(' ') >= 2]
        if l.get('card'):
            if l.get('free'): dom[l['card']] += 1; seeds[l['card']].add(l.get('seed'))
            else: paid[l['card']] += 1                                       # reused after paid revives: bounded, just noted
            continue
        if names:
            n, k = Counter(names).most_common(1)[0]
            if k >= .5 * len(l.get('recent', [])): dom[n] += 1; seeds[n].add(l.get('seed'))
    # final scoring with everything
    score(rows, ab, share, abr)
    for n, r in rows.items():
        b = built.get(n)
        if b: r.update(deck=b['deck'], fitness=b['fitness'], partners=b['partners'])
        r['loop_hits'] = dom.get(n, 0); r['loop_games'] = len(seeds.get(n, ())); r['paid_repeats'] = paid.get(n, 0)
        if r['loop_games'] >= 2 and r['loop_hits'] >= 3: r['tier'] = 'BROKEN'; r['power'] = max(r['power'], 90.0)
    for r in rows.values():
        r['reasons'] = reasons(r, combos); r['abuse'] = abuse(r)
    if teach: taught = B.set_power({n: r['power_z'] for n, r in rows.items() if r['decks'] >= 40 and not r['blind']}, data_dir)

    lc = Counter(tuple(sorted({x.split(' ', 2)[2] for x in l.get('recent', []) if x.count(' ') >= 2})) for l in loops)
    loop_groups = [dict(cards=list(k), count=v) for k, v in lc.most_common(10)]
    fetched = Counter()
    for (src, where, got), k in ext['fetched'].items(): fetched[(src, got)] += k
    fetch_top = defaultdict(list)
    for (src, got), k in fetched.most_common():
        if len(fetch_top[src]) < 5: fetch_top[src].append([got, k])
    for n, lst in tut.items():
        hits = fetch_top.get(n, [])
        for x in lst: x['fetched'] = hits
    tiers = Counter(r['tier'] for r in rows.values())
    cards = sorted(rows.values(), key=lambda r: -r['power'])
    return dict(effort=effort, bot=bot, seed=seed, seconds=round(time.time() - t0, 1), stopped=bool(stop()), games=done[0],
                overall=overall, baseline=baseline, fast_turn=FAST[0], tiers=dict(tiers), cards=cards,
                tutors={n: lst for n, lst in tut.items()}, combos=combos, synergies=[list(p) for p in syn],
                gauntlet=dict(decks=len(gaunt), rates=gaunt_rates), tested=len(built), workers=workers(),
                loops=dict(capped=len([l for l in loops if not l.get('repeat') and not l.get('runaway')]), runaway=len([l for l in loops if l.get('runaway')]),
                           repeat_plays=sum(1 for x in repeats + loops if x.get('card') and x.get('free')), groups=loop_groups,
                           repeat_cards=Counter(x['card'] for x in repeats + loops if x.get('card') and x.get('free')).most_common(10),
                           sample=(loops + repeats)[:3]),
                taught=taught)


def _fits(d, fetches):
    for pat, test in TARGET:
        m = re.search(pat, fetches)
        if m: return test(d, m) if 'Sparr' not in fetches else False
    return False


# ------------------------------------------------------------------ plain-text summary (CLI)
def text_report(R):
    o = R['overall']; L = []
    L.append(f"Card balance report: {R['effort']} effort, {R['bot']} bots, {R['games']} games, {R['seconds']}s")
    L.append(f"First player wins {o['first_player']:.1%} (95% {o['first_ci'][0]:.1%}-{o['first_ci'][1]:.1%}); games last {o['avg_turns']:.1f} turns on average (median {o['median_turns']})")
    sb = next((s for s in o['snowball'] if s['turn'] >= 6), None)
    if sb: L.append(f"Snowball: the player ahead after turn {sb['turn']} wins {sb['leader_wins']:.0%}")
    L.append(f"Interaction: {o['no_action']:.1%} of games end before the loser makes a meaningful play; {o['stalled']:.1%} stall")
    L.append(f"Loop guard: {R['loops']['capped']} capped turns, {R['loops']['runaway']} runaway games, {R['loops']['repeat_plays']} repeated plays")
    L.append('Tiers: ' + ', '.join(f'{k} {v}' for k, v in sorted(R['tiers'].items())))
    L.append('')
    for r in R['cards'][:25]:
        L.append(f"{r['power']:5.1f}  {r['tier']:<12} {r['card']:<14} " + (f"[abuse: {r['abuse']}]" if r['abuse'] else ''))
        for k, t in r['reasons'][:3]: L.append(f"        - {t}")
    if R['combos']:
        L.append(''); L.append('Combos (synergy z >= 2.5 = combo):')
        for c in R['combos'][:10]: L.append(f"  {' + '.join(c['cards']):<40} {c['rate']:.0%}  z {c['z']}  {'COMBO' if c['combo'] else ''} {'FAST' if c['fast_flag'] else ''}")
    return '\n'.join(L)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--effort', default='quick', choices=list(EFFORT)); ap.add_argument('--bot', default='careful')
    ap.add_argument('--seed', type=int, default=1); ap.add_argument('--out'); ap.add_argument('--no-teach', action='store_true')
    a = ap.parse_args()
    R = run_balance(a.effort, a.bot, a.seed, progress=lambda d, t: print(f'\r{d}/{t}', end='', flush=True), teach=not a.no_teach)
    print('\n' + text_report(R))
    if a.out: json.dump(R, open(a.out, 'w'), indent=1, default=str)
