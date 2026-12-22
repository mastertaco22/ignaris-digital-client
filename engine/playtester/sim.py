"""Run many automated games and summarise. CLI: python sim.py --games 2000 --bot0 greedy --bot1 greedy"""
import argparse, json, random, time, traceback
from collections import Counter
from engine import Game, DEFS
from bots import BOTS
from decks import random_deck, label, force_card, strip_card, ALL
import fx

DEFAULT_DECK = dict(sparr=13, runes=6, symbiotes=5, mix=[1, 1, 1], curve=True)


def _make(spec, seed):
    if spec.get('list'): return list(spec['list'])
    if spec.get('pool'): return list(random.Random(seed).choice(spec['pool']))   # one of a set of tuned decks
    return random_deck(random.Random(seed), **{k: v for k, v in spec.items() if k not in ('list', 'name')})


def build_decks(cfg, gseed):
    spec = [{**DEFAULT_DECK, **cfg.get('deck0', {})}, {**DEFAULT_DECK, **cfg.get('deck1', {})}]
    fc = cfg.get('force_card')
    if fc:  # A/B test: player 0 gets the card added to a deck, player 1 plays the identical deck without it
        names = fc if isinstance(fc, list) else [fc]
        base = strip_card(_make(spec[0], gseed), names, random.Random(gseed + 5)); a = base
        for j, nm in enumerate(names): a = force_card(a, nm, random.Random(gseed + 7 + j), protect=names)
        return spec, [a, base]
    return spec, [_make(spec[k], gseed + k) for k in (0, 1)]


def wilson(w, n, z=1.96):
    if n == 0: return 0.0, 1.0
    p = w / n; d = 1 + z * z / n; c = p + z * z / (2 * n); r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** .5)
    return (c - r) / d, (c + r) / d


def run(cfg, progress=None, stop=None):
    n = cfg.get('games', 1000); seed = cfg.get('seed', 1); max_turns = cfg.get('max_turns', 200)
    bots = [BOTS[cfg.get('bot0', 'greedy')](), BOTS[cfg.get('bot1', 'greedy')]()]
    first_opt = cfg.get('first', 'random'); check = cfg.get('check', False); rng = random.Random(seed)
    R = dict(cfg=cfg, games=0, wins=[0, 0], draws=0, errors=0, first_wins=0, first_games=0, turns=[], reasons=Counter(),
             cards={}, cons={}, seat={}, force_plays=0, fast=[0, 0], win_turns=[0, 0], matchups={}, error_sample=None, effect_plays=0, total_plays=0, started=time.time())
    shown = 0
    for g_i in range(n):
        if stop and stop(): break
        gseed = rng.randrange(1 << 30); spec, decks = build_decks(cfg, gseed)
        try:
            g = Game(decks, bots, seed=gseed, max_turns=max_turns, first=None if first_opt == 'random' else first_opt, sick=cfg.get('sick', False), para2=cfg.get('para2', False))
            w = g.play()
            if check: g.check()
        except Exception:
            R['errors'] += 1
            if R['error_sample'] is None: R['error_sample'] = f'seed {gseed}\n' + traceback.format_exc()
            continue
        R['games'] += 1; R['turns'].append(g.turn_count); R['reasons'][g.reason] += 1
        if w is None: R['draws'] += 1
        else:
            R['wins'][w] += 1; R['first_games'] += 1; R['first_wins'] += (w == g.first); R['win_turns'][w] += g.turn_count
            if g.turn_count <= 4: R['fast'][w] += 1
        lab = tuple(spec[k].get('name') or label(tuple(spec[k]['mix'])) for k in (0, 1))
        if cfg.get('force_card'):
            fn = cfg['force_card'] if isinstance(cfg['force_card'], list) else [cfg['force_card']]
            lab = (' + '.join(fn) + ' added', 'same deck without'); R['force_plays'] += sum(g.plays[0].get(x, 0) for x in fn)
        bt = g_i * 10 // max(n, 1)
        m = R['matchups'].setdefault(f'{lab[0]} vs {lab[1]}', [0, 0, 0]); m[0 if w == 0 else 1 if w == 1 else 2] += 1
        for p in (0, 1):
            for name in set(decks[p]):
                if name == 'Sparr': continue
                c = R['cards'].setdefault(name, [0, 0, 0]); c[0] += 1; c[1] += (w == p); c[2] += g.plays[p].get(name, 0)
                cb = R['cons'].setdefault(name, [[0, 0] for _ in range(10)]); cb[bt][0] += 1; cb[bt][1] += (w == p)
                st = R['seat'].setdefault(name, [0, 0, 0, 0]); st[2 * p] += 1; st[2 * p + 1] += (w == p)
            for name, k in g.plays[p].items():
                R['total_plays'] += k; R['effect_plays'] += k if (DEFS[name]['has_effect'] and DEFS[name]['type'] != 'SYMBIOTE' and name not in fx.IMPLEMENTED and not DEFS[name].get('tfx') and not DEFS[name].get('cfx')) else 0
        if progress and (time.time() - shown > 0.4 or g_i + 1 == n): progress(g_i + 1, n); shown = time.time()   # often enough for slow bots
    R['seconds'] = round(time.time() - R.pop('started'), 2); R['reasons'] = dict(R['reasons'])
    return R


def sample_game(cfg):
    """Play one game with a full event log."""
    seed = cfg.get('seed', 1); bots = [BOTS[cfg.get('bot0', 'greedy')](), BOTS[cfg.get('bot1', 'greedy')]()]
    spec, decks = build_decks(cfg, seed)
    g = Game(decks, bots, seed=seed, max_turns=cfg.get('max_turns', 200), first=None if cfg.get('first', 'random') == 'random' else cfg['first'], trace=True, sick=cfg.get('sick', False), para2=cfg.get('para2', False))
    w = g.play(); g.log.append(f'RESULT: winner {w} ({g.reason}) after {g.turn_count} turns'); return g.log


def summary(R):
    t = R['turns']; g = max(R['games'], 1)
    return '\n'.join([f"games {R['games']}  (errors {R['errors']})  {R['seconds']}s",
        f"P0 wins {R['wins'][0]/g:.1%}  P1 wins {R['wins'][1]/g:.1%}  draws/stalemates {R['draws']/g:.1%}",
        f"first player wins {R['first_wins']/max(R['first_games'],1):.1%} of decided games",
        f"avg turns {sum(t)/max(len(t),1):.1f}  (both players' turns combined)   end reasons {R['reasons']}",
        f"plays of effect cards without coded effects: {R['effect_plays']/max(R['total_plays'],1):.1%}"])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=1000); ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--bot0', default='greedy'); ap.add_argument('--bot1', default='greedy')
    ap.add_argument('--first', default='random'); ap.add_argument('--max-turns', type=int, default=200)
    ap.add_argument('--runes', type=int, default=6); ap.add_argument('--check', action='store_true'); ap.add_argument('--out')
    a = ap.parse_args()
    cfg = dict(games=a.games, seed=a.seed, bot0=a.bot0, bot1=a.bot1, first=a.first if a.first == 'random' else int(a.first), max_turns=a.max_turns,
               check=a.check, deck0=dict(runes=a.runes), deck1=dict(runes=a.runes))
    R = run(cfg); print(summary(R))
    if R['error_sample']: print(R['error_sample'])
    if a.out: json.dump(R, open(a.out, 'w'), indent=1)
