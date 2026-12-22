"""Bots. Interface: mulligan, main, strike, discard, pick (choices inside effects), respond (answers to attacks)."""
from engine import ENTITY, DEFS, MAX_FIELD, WEAK_TO
import fx
from fx import val, evalue


RUNE_WORTH = {'Reflect': 9, 'Flick': 8, 'Krona Chip': 7, 'Conjure': 6, 'Upgrade': 6, 'Raid': 6, 'Paralysis': 5, 'Restart': 5, 'Exhaust': 5,
              'Eat': 5, 'Eliminate': 5, 'Awaken': 5, 'Jak': 5, 'Swap': 4, 'Mirror': 4, 'Dispell': 4, 'Blind': 4, 'Evolve': 4,
              'Forcefield': 3, 'Wipeout': 3, 'Amalgamation': 3, 'Ensnare': 3, 'Chamber': 3, 'Deactivate': 3}


# Learned card power: each card's rating from the last card balance report (balance.py), as a z score (0 = average,
# +2 = clearly strong). The bots add it to how much they value a card, so they fetch, keep and play the cards that win.
POWER = {}
POWER_FILE = 'card_power.json'


def _power_path(data_dir=None):
    import os
    return os.path.join(data_dir or os.environ.get('IGNARIS_DATA') or os.path.dirname(os.path.abspath(__file__)), POWER_FILE)


def load_power(data_dir=None):
    import json, os
    POWER.clear(); f = _power_path(data_dir)
    try:
        if os.path.exists(f): POWER.update({k: max(-3.0, min(3.0, float(v))) for k, v in json.load(open(f)).items() if k in DEFS})
    except (OSError, ValueError): pass
    return len(POWER)


def set_power(ratings, data_dir=None, save=True):
    """Replace the learned ratings (and save them for later runs and the app's other tools). Returns how many cards are rated."""
    import json
    POWER.clear(); POWER.update({k: round(max(-3.0, min(3.0, float(v))), 3) for k, v in ratings.items() if k in DEFS})
    if save:
        try: json.dump(POWER, open(_power_path(data_dir), 'w'), indent=0)
        except OSError: pass
    return len(POWER)


def card_worth(g, p, c):
    """What a card is worth to have in hand right now (used for Conjure targets, other searches and discards)."""
    d = c.d; t = d['type']; L = g.lvl(p); learned = 1.5 * POWER.get(d['name'], 0.0)
    if t == 'SPARR': return 3.0 if L < 9 else 0.3
    if t in ENTITY:
        w = val(d) * 0.6 + (2 if d['level'] <= L else 0)
        if d['name'] == 'Gogi' and L < 8: w += 4                                   # cheap, re-summonable Sparr ramp
        return w + learned
    if t == 'SYMBIOTE': return val(d) * 0.6 + learned
    w = RUNE_WORTH.get(d['name'], 3)
    if d['name'] == 'Conjure': w += 0.4 * max((card_worth(g, p, x) for x in g.P[p].gy if x.d['name'] != 'Conjure'), default=0)
    return w * (0.7 if d['level'] > L + 3 else 1) + learned


class RandomBot:
    name = 'random'
    def mulligan(s, g, p): return False
    def main(s, g, p, acts): return g.rng.choice(acts + [('end',)])
    def strike(s, g, p, acts): return g.rng.choice(acts) if g.rng.random() < 0.5 else ('end',)
    def discard(s, g, p): return g.rng.randrange(len(g.P[p].hand))
    def pick(s, g, p, kind, options, key=None): return g.rng.choice(options)
    def respond(s, g, p, ctx, opts): return g.rng.choice(opts) if g.rng.random() < 0.3 else None
    def counter(s, g, p, when, action, opts, incoming): return g.rng.choice(opts) if g.rng.random() < 0.1 else None


class GreedyBot:
    name = 'greedy'

    def mulligan(s, g, p):
        h = g.P[p].hand; sp = sum(c.d['type'] == 'SPARR' for c in h)
        if sp == 1 and any(POWER.get(c.d['name'], 0) >= 1.5 and (c.d['level'] or 0) <= 2 for c in h): return False   # a cheap top card is worth keeping
        return sp < 2 or sp > 4

    def pick(s, g, p, kind, options, key=None):
        if kind == 'collect': return max(options, key=lambda c: card_worth(g, p, c))
        if key is None: return options[0]
        return max(options, key=key)

    # ---------- main phase ----------
    def rune_score(s, g, p, card):
        P = g.P[p]; O = g.P[1 - p]; n = card.d['name']
        if card.d.get('tfx'): return fx.textfx.rune_worth(g, p, card.d)          # a Rune played from its wording
        if card.d.get('cfx'): return fx.custom.cast_worth(g, p, card)              # a Rune programmed on this PC
        mine = sum(evalue(g, x) for x in P.field); theirs = sum(evalue(g, x) for x in O.field)
        if n == 'Raid': return 22
        if n == 'Deactivate': return 15 if O.level >= 6 and not any(c.d['type'] in ENTITY and c.d['level'] <= g.lvl(p) for c in P.hand) else 0
        if n == 'Restart': return 45 if theirs - mine >= 4 else 0
        if n == 'Eat': return 30 + 6 * sum(evalue(g, x) for x in O.field if x.type == 'LORD')
        if n == 'Eliminate': return 25 + 3 * sum(evalue(g, x) for x in O.field if 5 <= (x.d['level'] or 0) <= 8)
        if n == 'Swap':
            best = max((val(c.d) for c in P.hand if c.d['type'] in ENTITY), default=0); worst = min((evalue(g, x) for x in P.field if not x.tok), default=99)
            return 12 + (best - worst) * 3 if best - worst >= 2 else 0
        if n == 'Upgrade': return 35
        if n == 'Jak': return 28 + max(evalue(g, x) for x in P.field if not x.tok and x.card is not None and x.card.d['type'] in ENTITY)
        if n == 'Forcefield': return 0                                          # held back to answer an opposing Rune (counter_window)
        if n == 'Paralysis': return 20
        if n == 'Exhaust': return 18 + 10 * sum(1 for x in O.field if not g.weakened(x))
        if n == 'Wipeout': return 8 * min(3, sum(len(x.syms) for x in O.field))
        if n == 'Blind': return 18 if P.field else 0
        if n == 'Krona Chip': return 8
        if n == 'Dispell': return 12
        if n == 'Conjure': return 10 + max((val(c.d) for c in P.gy if c.d['name'] != 'Conjure'), default=0)
        if n == 'Mirror':
            L = g.lvl(p); return 30 if any(c.d['type'] in ENTITY and L < c.d['level'] <= O.level for c in P.hand) else 0
        if n == 'Awaken': return 14 + max(val(c.d) for c in P.hand if c.d['type'] in ENTITY) / 2
        if n == 'Flick':
            od = g.open_defenders(1 - p); mine = sum(1 for e in P.field if g.can_attack(e))
            if len(od) == 1 and mine >= 1 and len(O.life) > 0: return 45 + evalue(g, od[0]) / 2      # remove the lone defender, then swing at a Life Card
            return 8 + max((evalue(g, x) for x in od), default=0) / 2
        if n == 'Amalgamation': return 10 + 4 * sum(c.d['type'] == 'SYMBIOTE' for c in P.hand)
        if n == 'Ensnare':
            d = sum(1 for x in O.field if g.weakened(x)) - sum(1 for x in P.field if g.weakened(x)); return 12 * d if d > 0 else 0
        if n == 'Chamber': return 8
        if n == 'Evolve': return 15 * max(o[0] for o in fx.evolve_options(g, p))
        return 1

    def ab_score(s, g, p, a):
        P = g.P[p]; O = g.P[1 - p]; k = a[1]
        if k == 'text':                                                       # an ability read from a card's wording
            e = P.field[a[2]]; return fx.textfx.worth(g, p, e, fx.textfx.clauses_of(e)[a[3]])
        if k in ('custom', 'cardx'): return fx.custom.worth(g, p, a)             # programmed on this PC
        if k == 'wendimort': return 8
        if k == 'squiblet': return 30
        if k == 'tythal': return 25
        if k == 'marok': return 28
        if k == 'grimly':                                                    # their Entity comes back on THEIR field with 0 ATK: it clogs a slot
            c = O.gy[a[3]].d
            if g.slots(1 - p) != MAX_FIELD - 1 or c['name'] in fx.ON_SUMMON: return 0
            if any(WEAK_TO.get(x.type) == c['type'] for x in P.field): return 0          # it would weaken our Entities
            return 6 + (4 if len(O.hand) >= 3 else 0) - c['hp'] / 200          # their hand is hidden: only its size is known
        if k == 'mount':
            m = P.field[a[3]]; return 10 if not m.d['has_effect'] else 0
        if k == 'oceaa': return 12
        if k == 'grillian':
            t = O.field[a[3]]; e = P.field[a[2]]; diff = evalue(g, t) - evalue(g, e); return 15 + 4 * diff if diff >= 1.5 else 0
        if k == 'watunga':
            b = P.field[a[3]]; c = P.gy[a[2]].d
            if c['name'] == b.d['name']:                                         # Watunga for Watunga: only worth it to get a fresh attacker
                fresh = (b.exerted or b.attacked) and g.cur == p and not P.no_attack and bool(O.life)
                return 26 if fresh and getattr(g, '_phase', None) == 'strike' else 0
            return 20 + 5 * (val(c) - evalue(g, b)) if val(c) - evalue(g, b) >= 1.5 else 0
        return 0

    def main_scores(s, g, p, acts):
        P = g.P[p]; O = g.P[1 - p]; out = []
        for a in acts:
            k = a[0]
            if k == 'summon':
                c = P.hand[a[1]]; n = c.d['name']; sc = 100 + val(c.d) + 2 * POWER.get(n, 0.0)
                if n == 'Clovis': sc += 8 * (sum(evalue(g, x) for x in O.field if x.exerted) - sum(evalue(g, x) for x in P.field if x.exerted)) - 100 * (sc < 0)
                elif n == 'Garganti': sc += 8 * sum(evalue(g, x) for x in O.field if g.weakened(x))
                elif n == 'Gogi' and g.lvl(p) < 8 and any(x.d['type'] == 'SPARR' for x in P.deck): sc += 12
            elif k == 'mutate': c = P.hand[a[1]]; sc = 60 + val(c.d) + g.atk(P.field[a[2]]) / 200 + POWER.get(c.d['name'], 0.0)
            elif k == 'rune': sc = s.rune_score(g, p, P.hand[a[1]]) + 40
            elif k == 'ab': sc = s.ab_score(g, p, a) + 45 if s.ab_score(g, p, a) > 0 else 0
            elif k == 'revive':
                c = P.gy[a[1]]; sc = 20 + val(c.d) - c.d['gy_cost'] + 2 * POWER.get(c.d['name'], 0.0) if P.level - c.d['gy_cost'] >= 0 else 0
                if sc and c.d['name'] == 'Gogi' and g.lvl(p) < 8 and any(x.d['type'] == 'SPARR' for x in P.deck): sc += 30
            else: sc = 0
            if k == 'rune' and s.rune_score(g, p, P.hand[a[1]]) <= 0: sc = 0
            out.append((sc, a))
        return out

    def main(s, g, p, acts):
        best = ('end',); bs = 0
        for sc, a in s.main_scores(g, p, acts):
            if sc > bs: best, bs = a, sc
        return best

    # ---------- strike phase ----------
    def attack_score(s, g, p, sub, t):
        P = g.P[p]; O = g.P[1 - p]; atts = [P.field[i] for i in sub]
        pv = g.preview(p, sub, t)
        if t[0] == 'own':                                                            # ruling A2: attacking your own Entity
            d = P.field[t[1]]; lost_v = sum(evalue(g, P.field[i]) for i in pv['lost'])
            if not pv['kills']: return -1
            if d.name == 'Groak' and fx.active(d) and P.level >= d.d['gy_cost'] and ('groak', g.turn_count) not in g.once[p]:
                return 6 + g.atk(d) / 100 - 1.2 * lost_v                             # comes straight back with double ATK
            if d.type == 'BEAST' and any(a.name == 'Nykrone' for a in atts) and O.field:
                best = max(evalue(g, x) for x in O.field if not x.prot) if any(not x.prot for x in O.field) else 0
                return best - evalue(g, d) - 1.2 * lost_v                            # trade your Beast to bounce their best Entity
            return -1
        lost_v = sum(evalue(g, P.field[i]) for i in pv['lost'])
        if pv['unknown']: score = 30 - 6 * len(pv['lost']) - 2 * len(sub)
        elif pv['target'] is None: score = 30 - 2 * len(sub)                           # known non-Entity Life Card: free shatter
        else:
            score = (evalue(g, pv['target']) if pv['kills'] else 0) - 1.2 * lost_v
            if t[0] == 'life' and pv['kills']: score += 25
            if not pv['kills'] and not pv['lost']: score = -1
        if len(sub) > 1 and score > 0: score -= 0.5 * (len(sub) - 1)
        if t[0] == 'life' and len(sub) < 2 and score > 0:                              # a Krona Chip needs 2 attackers at once
            slots = [sl for sl in O.life if not sl.up] if t[1] == 'down' else [O.life[t[1]]]
            score *= 1 - sum(1 for sl in slots if sl.chip) / max(len(slots), 1)
        return score

    def strike_scores(s, g, p, acts):
        P = g.P[p]; O = g.P[1 - p]; out = []
        for a in acts:
            if a[0] == 'attack': sc = s.attack_score(g, p, a[1], a[2])
            elif a[0] == 'mutate': c = P.hand[a[1]]; sc = 60 + val(c.d) + g.atk(P.field[a[2]]) / 200
            else:
                k = a[1]; sc = 0
                if k == 'arantiko':
                    x = O.field[a[3]]; kk = a[4]; sl = None if kk == 'down' else O.life[kk]
                    sc = 40 + g.atk(x) / 100 + (10 if sl is not None and sl.card.d['type'] not in ENTITY else 4 if kk == 'down' else 0)
                elif k == 'vorlakk' and fx.vorlakk_weaken(P.field[a[2]].d):         # weaken one of ours to copy their weakened HP
                    x = O.field[a[3]]; m = P.field[a[4]]; before = g.hp(m); keep = (m.whp, m.fw)
                    fx.vorlakk_apply(g, m, x); gain = g.hp(m) - before; can = g.can_attack(m); m.whp, m.fw = keep
                    sc = 15 + gain / 20 if gain >= 100 and can else 0          # e.g. not under Ensnare, where weakened Entities cannot attack
                elif k == 'vorlakk':
                    x = O.field[a[3]]; m = P.field[a[4]]
                    kills = g.atk(m) >= g.hp(x) and not x.exerted; dies = g.atk(x) >= g.hp(m)
                    sc = 20 + (evalue(g, x) if kills else 0) - (1.2 * evalue(g, m) if dies else 0)
                elif k == 'ronabeak':
                    sc = 0; parts = []
                    for t in a[3:5]:
                        tt = ('ent', t[1]) if t[0] == 'e' else ('life', t[1])
                        parts.append(s.attack_score(g, p, (a[2],), tt))
                    sc = sum(x for x in parts if x > 0) + 1 if all(x > 0 for x in parts) else 0
                elif k == 'barbom':
                    e = P.field[a[2]]; ts = [O.field[j] for j in a[3]]
                    gain = sum(evalue(g, t) for t in ts if g.atk(e) >= g.hp(t)); risk = 1.2 * evalue(g, e) if any(g.atk(t) >= g.hp(e) and not t.exerted for t in ts) else 0
                    sc = gain - risk if gain - risk > 0 else 0
                elif k == 'aerothia': sc = 28
                elif k == 'narlah':
                    left = [e for e in P.field if g.can_attack(e)]
                    sc = 3 if not left and P.field[a[3]].exerted else 0
                elif k == 'watunga': g._phase = 'strike'; sc = s.ab_score(g, p, a); g._phase = None
                elif k in ('custom', 'cardx'): sc = fx.custom.worth(g, p, a)
            out.append((sc, a))
        return out

    def strike(s, g, p, acts):
        best = None; bs = 0
        for sc, a in s.strike_scores(g, p, acts):
            if sc > bs: best, bs = a, sc
        return best or ('end',)

    def discard(s, g, p):
        P = g.P[p]; return min(range(len(P.hand)), key=lambda i: card_worth(g, p, P.hand[i]))

    # ---------- responses ----------
    def counter(s, g, o, when, action, opts, incoming):
        """Counter Summon on the opponent's turn. Flick, Swap and Dispell are kept for attacks and your own turn
        (Flicking a fresh summon does little: they can summon it again in the same Main Phase)."""
        O = g.P[o]; P = g.P[1 - o]; best = None; bs = 0
        for i in opts:
            n = O.hand[i].d['name']; sc = 0
            if O.hand[i].d.get('cfx'): sc = fx.custom.cast_worth(g, o, O.hand[i])
            elif n == 'Forcefield' and incoming is not None:
                mine = [x for x in O.field if not x.prot]
                if mine: sc = 20 + max(evalue(g, x) for x in mine)
            elif n == 'Amalgamation' and when == 'strike' and action is None and O.life and not g.open_defenders(o): sc = 25
            elif n == 'Wipeout' and action is not None and action[0] == 'mutate':
                v = sorted((val(y.d) for x in fx.unprot(P.field) for y in x.syms), reverse=True)[:3]; sc = 4 * sum(v) - 10
            elif n == 'Evolve' and when == 'strike' and action is None:
                ev = fx.evolve_options(g, o); sc = 12 * max(b for b, _, _ in ev) if ev else 0
            elif n == 'Upgrade' and when == 'strike' and action is None: sc = 15
            if sc > bs: best, bs = i, sc
        return best

    def respond(s, g, p, ctx, opts):
        ap, atts, tgt = ctx; best = None; bs = 5
        kills = False
        if tgt[0] == 'ent': kills = sum(g.atk(a) for a in atts) >= g.hp(tgt[1])
        for o in opts:
            k = o[0]; sc = 0
            if k == 'golemite': sc = 20 if kills else 0
            elif k == 'reflect':
                A = g.P[ap]; others = [x for x in A.field if x not in atts and not x.noslot]
                if A.life and not [x for x in others if not x.exerted]: sc = 40                     # their own attack hits their Life Card
                elif others: sc = 12 + max(evalue(g, x) for x in others if g.preview_ent(atts, x, not x.exerted)['kills']) if any(g.preview_ent(atts, x, not x.exerted)['kills'] for x in others) else (12 if kills or tgt[0] == 'life' else 0)
                else: sc = (15 + evalue(g, tgt[1])) if kills else 12 if tgt[0] == 'life' else 0
            elif k == 'flick': sc = 12 if (kills or tgt[0] == 'life') else 0
            elif k == 'swap': sc = 10 if kills else 0
            elif k == 'upgrade': sc = 8 if kills else 0
            elif k == 'wipeout': sc = 8 if kills and any(a.syms for a in atts) else 0
            elif k == 'wixalon': sc = 12 if tgt[0] == 'life' and not g.open_defenders(p) else 4
            elif k == 'cx': sc = fx.custom.respond_worth(g, p, g.P[p].hand[o[1]], atts, tgt)
            if sc > bs: best, bs = o, sc
        return best


class CarefulBot(GreedyBot):
    """Like greedy, but never attacks with its last ready Entity while the opponent still has Entities that could hit back (unless it wins the game)."""
    name = 'careful'

    def strike(s, g, p, acts):
        P = g.P[p]; O = g.P[1 - p]
        ready = [e for e in P.field if not e.exerted and not e.noslot]; threat = any(not e.noslot for e in O.field)
        def ok(a):
            if a[0] != 'attack' or not threat: return True
            if a[2][0] == 'life' and len(O.life) == 1: return True                       # one attack flips one Life Card: lethal only on the last
            return len(ready) - len(a[1]) >= 1
        return GreedyBot.strike(s, g, p, [a for a in acts if ok(a)])


import copy, random as _random
LIFE = 18


def position(c, p):
    """How good the game looks for player p right now (higher is better)."""
    if c.winner == p: return 1e5
    if c.winner == 1 - p: return -1e5
    P = c.P[p]; O = c.P[1 - p]
    v = (len(P.life) - len(O.life)) * LIFE
    v += 0.6 * (sum(1 for s in P.life if s.chip and not s.up) - sum(1 for s in O.life if s.chip and not s.up)) * 6
    v += sum(evalue(c, x) for x in P.field if not x.noslot) - sum(evalue(c, x) for x in O.field if not x.noslot)
    v += sum(val(x.d) for x in P.hand if x.d['type'] in ENTITY) * 0.15 + 3 * sum(1 for x in P.hand if x.d['type'] == 'RUNE') + 4 * min(c.lvl(p), 9)
    att = sum(1 for x in O.field if not x.noslot); dfn = sum(1 for x in P.field if not x.exerted and not x.noslot and not x.blind)
    if att and dfn == 0:                                                         # no untapped Entity: every attacker can go for a Life Card
        v -= LIFE * (8 if att >= len(P.life) else 0.9 * att)
    elif att and att > dfn: v -= (att - dfn) * 0.35 * LIFE                        # they would have to get through the defenders first
    return v


class PlannerBot(CarefulBot):
    """Thinks ahead: tries each promising action in a copy of the game (with the opponent's hidden cards re-dealt at random so it cannot peek),
    plays out the rest of its turn, and picks the action that leaves it best placed. Slow, but finds lines the simple bots miss."""
    name = 'planner'
    WEIGHT = 90                      # progress bars and time left: one game takes about this many fast-bot games
    KM, KS, WORLDS = 6, 8, 2

    def score(s, c, p): return position(c, p)

    def _world(s, g, p, seed):
        from engine import DEFS
        w = copy.deepcopy(g, {id(d): d for d in DEFS.values()}); w.trace = False; w.log = []; r = _random.Random(seed); O = w.P[1 - p]
        pool = O.hand + O.deck + [sl.card for sl in O.life if not sl.up]; r.shuffle(pool); nh, nd = len(O.hand), len(O.deck)
        O.hand = pool[:nh]; O.deck = pool[nh:nh + nd]; rest = pool[nh + nd:]
        for sl in O.life:
            if not sl.up: sl.card = rest.pop()
        M = w.P[p]; own = M.deck + [sl.card for sl in M.life if not sl.up]; r.shuffle(own); M.deck = own[:len(M.deck)]; rest = own[len(M.deck):]
        for sl in M.life:                                                       # your own face-down Life Cards are hidden from you too
            if not sl.up: sl.card = rest.pop()
        w.rng = _random.Random(seed + 1); w.bots = [CarefulBot(), CarefulBot()]
        return w

    def _finish(s, c, p, phase):
        P = c.P[p]; fpf = c.turn_count == 1 and p == c.first
        if phase == 'main':
            for _ in range(25):
                acts = c.main_actions(p); a = c.bots[p].main(c, p, acts) if acts else ('end',)
                if a[0] == 'end': break
                c.chip_acc = {}; c.do_main(p, a); c.charge(p)
                if c.winner is not None: return
        if not fpf and not P.no_attack:
            for _ in range(15):
                acts = c.strike_actions(p)
                if not acts: break
                a = c.bots[p].strike(c, p, acts)
                if a[0] == 'end': break
                c.chip_acc = {}; c.do_strike(p, a)
                if c.winner is not None: return
        while len(P.hand) > 9: P.gy.append(P.hand.pop(c.bots[p].discard(c, p)))
        fx.turn_end(c, p)

    def _choose(s, g, p, cands, phase):
        if not cands: return ('end',)
        seed = g.rng.randrange(1 << 30); totals = [0.0] * (len(cands) + 1); ok = [0] * (len(cands) + 1)
        for w in range(s.WORLDS):
            base = s._world(g, p, seed + 7 * w)
            for i, a in enumerate(cands + [('end',)]):
                try:
                    c = copy.deepcopy(base)
                    if a[0] != 'end':
                        c.chip_acc = {}
                        if phase == 'main': c.do_main(p, a); c.charge(p)
                        else: c.do_strike(p, a)
                    if c.winner is None: s._finish(c, p, phase)
                    totals[i] += s.score(c, p); ok[i] += 1
                except Exception: pass
        best = None; bv = None
        for i, a in enumerate(cands + [('end',)]):
            if ok[i] < s.WORLDS: continue
            v = totals[i] / ok[i] - (0.01 if a[0] == 'end' else 0)
            if bv is None or v > bv: best, bv = a, v
        return best or ('end',)

    def main(s, g, p, acts):
        sc = sorted(s.main_scores(g, p, acts), key=lambda x: -x[0])
        return s._choose(g, p, [a for v, a in sc[:s.KM] if v > 0], 'main')

    def strike(s, g, p, acts):
        P = g.P[p]; O = g.P[1 - p]; ready = [e for e in P.field if not e.exerted and not e.noslot]; threat = any(not e.noslot for e in O.field)
        def safe(a):                                                              # keep the careful rule: never attack with the last defender unless it wins
            if a[0] != 'attack' or not threat: return True
            return (a[2][0] == 'life' and len(O.life) == 1) or len(ready) - len(a[1]) >= 1
        sc = sorted(s.strike_scores(g, p, [a for a in acts if safe(a)]), key=lambda x: -x[0])
        return s._choose(g, p, [a for v, a in sc[:s.KS] if v > 0], 'strike')


class SpikeBase(CarefulBot):
    """Spike's instincts (fast, no lookahead): knows the combo lines and holds answers instead of spending them early."""
    name = 'spike-base'

    def mulligan(s, g, p):
        h = g.P[p].hand; sp = sum(c.d['type'] == 'SPARR' for c in h); cheap = sum(c.d['type'] in ENTITY and c.d['level'] <= 2 for c in h)
        if sp == 1 and any(c.d['name'] == 'Gogi' for c in h): return False
        if 2 <= sp <= 4 and cheap == 0 and any(POWER.get(c.d['name'], 0) >= 1.5 and (c.d['level'] or 0) <= 4 for c in h): return False
        return sp < 2 or sp > 4 or cheap == 0

    def rune_score(s, g, p, card):
        P = g.P[p]; O = g.P[1 - p]; n = card.d['name']
        if card.d.get('tfx'): return fx.textfx.rune_worth(g, p, card.d)          # a Rune played from its wording
        if card.d.get('cfx'): return fx.custom.cast_worth(g, p, card)              # a Rune programmed on this PC
        if n == 'Flick':
            od = g.open_defenders(1 - p); mine = sum(1 for e in P.field if g.can_attack(e))
            if len(od) == 1 and mine >= 1 and O.life: return 60 + evalue(g, od[0]) / 2       # bounce the lone defender, then hit a Life Card
            if od and mine > len(od) and len(O.life) <= mine: return 20
            return 0                                                                        # otherwise keep it as an answer to their attack
        if n == 'Paralysis':
            theirs = [x for x in O.field if not x.noslot]; mine = [x for x in P.field if not x.noslot]
            if not theirs: return 0
            big = max(g.atk(x) for x in theirs)
            return 32 if len(theirs) >= len(mine) or len(P.life) <= 2 or any(big >= g.hp(x) for x in mine) else 8
        if n == 'Conjure': return 12 + 2 * max((card_worth(g, p, c) for c in P.gy if c.d['name'] != 'Conjure'), default=0)
        if n == 'Krona Chip': return 8 + (12 if len(P.life) <= 2 else 0)
        return GreedyBot.rune_score(s, g, p, card)

    def respond(s, g, p, ctx, opts):
        ap, atts, tgt = ctx; best = GreedyBot.respond(s, g, p, ctx, opts); bs = -1
        if best is not None:
            bs = 30
        for o in opts:
            if o[0] == 'flick':
                if tgt[0] == 'life' and not g.open_defenders(p): sc = 26                        # save a Life Card
                elif tgt[0] == 'ent' and sum(g.atk(a) for a in atts) >= g.hp(tgt[1]): sc = 12 + evalue(g, tgt[1]) / 2
                else: sc = 0
                if sc > bs and sc > 5: best, bs = o, sc
        return best


def spike_position(c, p):
    """Spike's view of the game: same as position(), but the opponent's Life Cards count for more, and pressure on the board is rewarded."""
    v = position(c, p)
    if abs(v) >= 1e5: return v
    P = c.P[p]; O = c.P[1 - p]
    v -= len(O.life) * 8                                                          # every Life Card they still have is a turn longer
    v += 2.5 * (sum(1 for x in P.field if not x.noslot) - sum(1 for x in O.field if not x.noslot))
    return v


def spike_after(c, p):
    """Score after the opponent's reply turn has been played out: Life Cards (theirs count most), board and hand."""
    if c.winner == p: return 1e5
    if c.winner == 1 - p: return -1e5
    P = c.P[p]; O = c.P[1 - p]
    v = len(P.life) * LIFE - len(O.life) * (LIFE + 8)
    v += sum(evalue(c, x) for x in P.field if not x.noslot) - sum(evalue(c, x) for x in O.field if not x.noslot)
    v += 2.5 * (sum(1 for x in P.field if not x.noslot) - sum(1 for x in O.field if not x.noslot))
    v += sum(card_worth(c, p, x) for x in P.hand) * 0.6 + 4 * min(c.lvl(p), 9)
    return v


class SpikeBot(PlannerBot):
    """"Spike": plays to win as fast as possible. Thinks ahead like Planner, using Spike's instincts for the rest of the turn,
    and judges positions by how close it is to taking your last Life Card."""
    name = 'spike'
    WEIGHT = 150
    KM, KS, WORLDS = 7, 9, 3
    mulligan = SpikeBase.mulligan
    rune_score = SpikeBase.rune_score
    respond = SpikeBase.respond

    def _world(s, g, p, seed):
        w = PlannerBot._world(s, g, p, seed); w.bots[p] = SpikeBase(); return w

    SAFE, OPP = True, True

    def score(s, c, p): return spike_after(c, p) if s.OPP else spike_position(c, p)

    def _finish(s, c, p, phase):
        PlannerBot._finish(s, c, p, phase)
        if s.OPP and c.winner is None:                                    # let the opponent take their turn too, so a reckless attack gets punished
            opp_first = c.turn_count == 1
            c.turn_count += 1; c.cur = 1 - p; c.take_turn(1 - p, opp_first); c.cur = p

    def strike(s, g, p, acts):
        if s.SAFE: return PlannerBot.strike(s, g, p, acts)
        sc = sorted(s.strike_scores(g, p, acts), key=lambda x: -x[0])
        return s._choose(g, p, [a for v, a in sc[:s.KS] if v > 0], 'strike')


load_power()

BOTS = {'random': RandomBot, 'greedy': GreedyBot, 'careful': CarefulBot, 'planner': PlannerBot, 'spike': SpikeBot}
