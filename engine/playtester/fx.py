"""Card effects: every Entity effect and Rune in the sheet, plus the hooks engine.py calls."""
from itertools import combinations
from engine import ENTITY, MAX_FIELD, MAX_SYM, DEFS, TOKEN, Ent, Slot, Card, BUILTIN, ON_RELOAD
import textfx, custom
CX = custom.CX                                # cards played from effect files programmed on this PC (custom.py)
TEXT = dict(any=False, static=False)          # are any cards played from their wording (textfx), and do any have always-on bonuses

TYPES = ('BEAST', 'WARRIOR', 'LORD')


# ================================================================ helpers
def active(e): return not (e.neg or e.awake or e.tok)
# Ruling (Dec 22): 'once per turn' belongs to the Entity on the field. If it leaves the field and comes back (revived, switched
# back in), it is a new Entity and may use the effect again that turn; two copies may each use it. Exceptions kept per card
# name for each player (g.once), as their wording says ('You can switch only one Watunga per turn', 'You can revive only one
# Groak this way per turn'): two Watungas would otherwise swap with each other forever for free.
def once(g, e, k): return e.used.get(k) == g.turn_count
def mark(g, e, k): e.used[k] = g.turn_count
def ensnared(g): return any(r['kind'] == 'Ensnare' for pl in g.P for r in pl.runes)
def unprot(es): return [x for x in es if not x.prot]
def coded(d): return not d.get('tfx') and not d.get('cfx')     # played by the code below (not from its wording or a file on this PC)
def can_mutate(e): return len(e.syms) < MAX_SYM and not e.tok and not e.mount and not e.mounted_on and not e.noslot


def val(d):
    t = d['type']
    if t in ENTITY: return (d['hp'] + d['atk']) / 100 + d['level']
    if t == 'SYMBIOTE': y = d['sym']; return 1 + (y['atk'] + y['hp'] + y['armor']) / 100 + sum(y['seals'].values())
    return 0.5 if t == 'SPARR' else 1.0


def evalue(g, e): return (g.hp(e) + g.atk(e)) / 100 + (e.d['level'] or 0)


def collect(g, p, pred, n=1, src='deck'):
    P = g.P[p]; pool = P.deck if src == 'deck' else P.gy; got = []
    for _ in range(n):
        c = [x for x in pool if pred(x)]
        if not c: break
        x = g.pick(p, 'collect', c, key=lambda y: val(y.d)); pool.remove(x); P.hand.append(x); got.append(x)
        if x.d['type'] == 'SPARR': P.collected += 1
    if src == 'deck' and got: g.rng.shuffle(pool)
    return got


def steal(g, p, t):
    g.P[t.ctrl].field.remove(t); g.place(p, t); t.steal = g.turn_count


# ================================================================ stat hooks
def dyn_hp(g, e): return (textfx.dyn(g, e, 'hp') if TEXT['static'] else 0) + (custom.dyn(g, e, 'hp') if CX['stat'] else 0)


def dyn_atk(g, e):
    v = (textfx.dyn(g, e, 'atk') if TEXT['static'] else 0) + (custom.dyn(g, e, 'atk') if CX['stat'] else 0)
    if e.type == 'LORD' and any(x.name == 'Olexius' and active(x) for x in g.P[e.ctrl].field): v += 100
    if e.name == 'Nurac' and active(e):
        c = g.P[e.ctrl].collected
        if c > 1: v += 20 * (c - 1)
    if e.name == 'Oceaa' and active(e) and e.partner is not None and e.partner is not e and e.partner in g.P[e.ctrl].field:
        v += g.atk(e.partner)
    return v


def on_change(g, e, old, atk_gain, hp_gain):
    """Called whenever an Entity gains or loses stats. Drives Igli, Goum, Vizion, Zanthopolis, Zenneth."""
    if g.winner is not None: return
    new = g.atk(e)
    if TEXT['any'] and getattr(g, '_txdepth', 0) < 4:
        g._txdepth = getattr(g, '_txdepth', 0) + 1
        try:
            if atk_gain: textfx.fire(g, e.ctrl, e, 'self_gain_atk') if active(e) else None; textfx.everyone(g, 'gain_atk')
            if hp_gain: textfx.fire(g, e.ctrl, e, 'self_gain_hp') if active(e) else None; textfx.everyone(g, 'gain_hp')
        finally: g._txdepth -= 1
    if CX['any']: custom.everyone(g, 'any_changed', e, old, atk_gain, hp_gain)
    for p in (0, 1):
        for x in list(g.P[p].field):
            if not active(x): continue
            n = x.name; mine = g.cur == p
            if n == 'Igli' and hp_gain and mine and not once(g, x, 't'):
                mark(g, x, 't'); g.draw(p, 1)
                if any(y.name == 'Goum' for q in (0, 1) for y in g.P[q].field) and g.may(p, 'collect_sym'): collect(g, p, lambda c: c.d['type'] == 'SYMBIOTE', src='gy')
            elif n == 'Goum' and atk_gain and mine and not once(g, x, 't'):
                mark(g, x, 't'); g.draw(p, 1)
                if any(y.name == 'Igli' for q in (0, 1) for y in g.P[q].field) and g.may(p, 'collect_sym'): collect(g, p, lambda c: c.d['type'] == 'SYMBIOTE', src='gy')
            elif n == 'Vizion' and atk_gain and mine and not once(g, x, 't'): mark(g, x, 't')       # information only
            elif n == 'Zanthopolis' and x is e and atk_gain and mine and not once(g, x, 't'):
                opts = [c for c in g.P[p].gy if c.d['type'] == 'RUNE' and rune_ok(g, p, c.d['name']) and c.d['name'] != 'Reflect']
                if opts and g.may(p, 'zanth'):
                    mark(g, x, 't'); cast_rune(g, p, g.pick(p, 'zrune', opts, key=lambda c: c.d['level']), from_gy=True)
            elif n == 'Zenneth' and atk_gain and old < 500 <= new and 'Zenneth' not in g.once[p]:
                g.once[p].add('Zenneth'); V = g.P[1 - p]
                if V.life: g.shatter(1 - p, g.pick(p, 'zen', V.life, key=lambda s: (0 if s.card.d['type'] in ENTITY else 1) if s.up else 0.5))


def on_leave(g, e):
    for pl in (0, 1):
        for x in g.P[pl].field:
            if x.neg is e: x.neg = None
            if x.partner is e: x.partner = None
    if e.swap is not None:
        o = e.swap; o.ov = None; o.swap = None; e.ov = None; e.swap = None
    e.otype = None; e.steal = None


def on_slay(g, e, by):
    if TEXT['any']:
        if not e.neg and not e.tok and not e.awake: textfx.fire(g, e.ctrl, e, 'slain')
        for a in by:
            if a in g.P[a.ctrl].field and active(a): textfx.fire(g, a.ctrl, a, 'slays', e.type)
        textfx.everyone(g, 'ent_slain', e.type); textfx.everyone(g, 'opp_slain', e.type, only=1 - e.ctrl)
    if CX['any']:
        if not e.neg and not e.tok and not e.awake: custom.fire(g, e.ctrl, e, 'slain', list(by))
        for a in by:
            if a in g.P[a.ctrl].field and active(a): custom.fire(g, a.ctrl, a, 'slays', e)
        custom.everyone(g, 'any_slain', e, list(by))
    if e.type == 'BEAST':
        for pl in (0, 1):
            for x in g.P[pl].field:
                if x.name == 'Skru' and active(x) and x is not e: g.mod(x, atk=20)
        for a in by:
            if a.name == 'Nykrone' and active(a) and a in g.P[a.ctrl].field:
                c = unprot(g.P[1 - a.ctrl].field)
                if c: g.bounce(g.pick(a.ctrl, 'nyk', c, key=lambda x: evalue(g, x)))
                break
    if e.name == 'Groak' and not e.neg and e.card is not None and e.card.d['type'] in ENTITY and e.owner == e.ctrl and any(a.ctrl == e.ctrl for a in by) and e.card in g.P[e.owner].gy:
        P = g.P[e.owner]; key = ('groak', g.turn_count)
        if key not in g.once[e.owner] and P.level >= e.card.d['gy_cost'] and g.slots(e.owner) < MAX_FIELD and g.may(e.owner, 'groak'):
            g.once[e.owner].add(key); n = g.revive(e.owner, e.card); n.amult = 2


def on_revive(g, p, e, by=None):
    by = p if by is None else by                         # Brocamor watches the player who did the reviving
    if TEXT['any']:
        if active(e): textfx.fire(g, p, e, 'revived')
        textfx.everyone(g, 'opp_revive', only=1 - by)
    if CX['any'] and active(e): custom.fire(g, p, e, 'revived')
    for x in g.P[1 - by].field:
        if x.name == 'Brocamor' and active(x) and not once(g, x, 'b'): mark(g, x, 'b'); g.mod(x, atk=g.atk(e))


def on_shatter(g, vp, slot):
    V = g.P[vp]
    if CX['any']: custom.everyone(g, 'life_shattered', vp, slot)
    for x in list(V.field):                      # Emorth must be on the field, not in hand and not already a Life Card
        if x.name == 'Emorth' and active(x) and x.owner == vp and x.card is not None and g.may(vp, 'emorth'):
            c = x.card; g.bounce(x)
            if c in V.hand: V.hand.remove(c); V.life.append(Slot(c)); g.ev('  Emorth replaces a shattered Life Card')
            break


def on_attack(g, p, atts):
    if TEXT['any']:
        for a in atts:
            if a in g.P[p].field and active(a): textfx.fire(g, p, a, 'attack')
    if CX['any']:
        for a in atts:
            if a in g.P[p].field and active(a): custom.fire(g, p, a, 'attacks', list(atts))


def on_mutate(g, p, e):
    if not active(e): return
    if TEXT['any']: textfx.fire(g, p, e, 'mutate')
    if CX['any']:
        custom.fire(g, p, e, 'mutated')
        sc = e.syms[-1] if e.syms else None
        if sc is not None and sc.d.get('cfx'): custom.call(sc.d['cfx'], 'attached', g, p, e, sc)
    if e.name == 'Furyko':
        O = g.P[1 - p]; ents = [c for c in O.hand if c.d['type'] in ENTITY]; down = [s for s in g.P[p].life if not s.up]
        if ents and down and g.may(p, 'furyko'):
            g.choose(p, 'furyko_reveal', down, lambda: g.rng.choice(down)).up = True; c = g.pick(p, 'fury', ents, key=lambda c: val(c.d)); O.hand.remove(c); O.gy.append(c)
    if e.name == 'Ryaakin' and not once(g, e, 'r') and any(c.d['type'] == 'RUNE' for c in g.P[p].deck) and g.may(p, 'ryaakin'):
        mark(g, e, 'r'); collect(g, p, lambda c: c.d['type'] == 'RUNE')


# ================================================================ "when summoned" effects
def s_emorth(g, p, e):
    for x in g.P[p].field:
        if x.type == 'BEAST': g.mod(x, atk=100, hp=100)

def s_keligrin(g, p, e):
    c = [x for x in g.P[1 - p].field if x.type == 'BEAST' and active(x) and g.hp(x) > g.hp(e)]
    if c: e.fxn = g.pick(p, 'copy', c, key=lambda x: evalue(g, x)).name

def s_aguos(g, p, e):
    if any(x.type == 'BEAST' for x in g.P[1 - p].field) and g.may(p, 'aguos'): collect(g, p, lambda c: c.d['type'] == 'WARRIOR')

def s_ignar(g, p, e):
    down = [s for s in g.P[1 - p].life if not s.up]
    for sl in g.rng.sample(down, min(2, len(down))): sl.up = True      # slain Lords going back to the deck is handled in engine.slay

def s_gnock(g, p, e):
    P = g.P[p]
    if P.deck and g.may(p, 'gnock'):
        top = [P.deck.pop() for _ in range(min(6, len(P.deck)))]
        for _ in range(2):
            if top: c = g.pick(p, 'gn', top, key=lambda c: val(c.d)); top.remove(c); P.hand.append(c)
        P.deck.extend(top); g.rng.shuffle(P.deck)

def s_lektrigo(g, p, e):
    for x in g.P[1 - p].field: g.mod(x, atk=-50, temp=True)
    for x in g.P[p].field: g.mod(x, atk=50, temp=True)

def s_nimian(g, p, e):
    o = [x for x in g.P[p].field if x is not e and x.type == 'LORD' and active(x) and x.name in ON_SUMMON and x.name != 'Nimian']
    if o and g.may(p, 'nimian'): ON_SUMMON[g.pick(p, 'nim', o, key=lambda x: evalue(g, x)).name](g, p, e)

def s_zytune(g, p, e):
    n = sum(1 for x in g.P[p].field if x is not e and x.type == 'LORD')
    if n: g.mod(e, hp=50 * n)

def s_fowlimar(g, p, e):
    c = [x for x in g.P[1 - p].field if x.neg is None and not x.tok and x.d['has_effect']]
    if c: g.pick(p, 'fow', c, key=lambda x: evalue(g, x)).neg = e

def s_kerugel(g, p, e):
    if g.may(p, 'kerugel'): collect(g, p, lambda c: c.d['type'] == 'SYMBIOTE')

def s_gogi(g, p, e): collect(g, p, lambda c: c.d['type'] == 'SPARR')

def s_yaag(g, p, e):
    P = g.P[p]
    if P.level >= 2 and g.may(p, 'yaag', key=lambda x: (1 if P.level >= 5 else 0) if x else 0.5):
        P.exerted += 2; g.draw(p, 1)

def s_stoul(g, p, e):
    if g.P[p].exerted > 0 and g.may(p, 'stoul'): g.P[p].exerted -= 1

def s_entaloon(g, p, e):
    for x in g.P[p].field:
        if g.weakened(x): g.mod(x, hp=50)

def s_garganti(g, p, e):
    for x in list(g.P[1 - p].field):
        if g.weakened(x): g.slay(x, by=[e])

def s_clovis(g, p, e):
    for pl in (0, 1):
        for x in list(g.P[pl].field):
            if x.exerted and x is not e: g.slay(x, by=[e])

def s_polymorth(g, p, e):
    c = [x for x in g.P[1 - p].field if x.type == 'WARRIOR']
    if g.weakened(e) and c and g.may(p, 'poly'): steal(g, p, g.pick(p, 'pol', c, key=lambda x: evalue(g, x)))

def s_grackle(g, p, e):
    if sum(1 for c in g.P[p].gy if c.d['type'] in ENTITY) >= 2:
        c = sorted(g.P[1 - p].field, key=lambda x: -evalue(g, x))[:2]
        if c and g.may(p, 'grackle'):
            for t in c: steal(g, p, t)

def s_skelecrypt(g, p, e):
    if {x.type for x in g.P[p].field} >= set(TYPES): collect(g, p, lambda c: True, n=3, src='gy')

def s_vertunos(g, p, e):
    V = g.P[1 - p]
    if V.hand and V.life and g.may(p, 'vert'):
        c = g.pick(p, 'vc', V.hand, key=lambda c: -val(c.d)); sl = g.choose(p, 'vert_life', V.life, lambda: g.rng.choice(V.life))
        if sl.chip: drop_chip(g, 1 - p, sl)
        V.hand.remove(c); V.hand.append(sl.card); sl.card = c; sl.up = False


ON_SUMMON = {'Emorth': s_emorth, 'Keligrin': s_keligrin, 'Aguos': s_aguos, 'Ignar': s_ignar, 'Gnock': s_gnock, 'Lektrigo': s_lektrigo,
             'Nimian': s_nimian, 'Zytune': s_zytune, 'Fowlimar': s_fowlimar, 'Kerugel': s_kerugel, 'Gogi': s_gogi, 'Yaag': s_yaag,
             'Stoul': s_stoul, 'Entaloon': s_entaloon, 'Garganti': s_garganti, 'Clovis': s_clovis, 'Polymorth': s_polymorth,
             'Grackle': s_grackle, 'Skelecrypt': s_skelecrypt, 'Vertunos': s_vertunos}


def gain_dyn(g, ents, before):
    """An always-on bonus (Olexius, Oceaa) just raised these Entities' ATK: tell the 'gains ATK' effects."""
    for x, old in zip(ents, before):
        if x in g.P[x.ctrl].field and g.atk(x) > old: on_change(g, x, old, True, False)


def on_summon(g, p, e, how):
    if e.name == 'Olexius' and active(e):                # not a summoning effect, so Chamber does not stop it
        lords = [x for x in g.P[p].field if x.type == 'LORD']; gain_dyn(g, lords, [g.atk(x) - 100 for x in lords])
    if not g.P[p].chambered and active(e):
        h = ON_SUMMON.get(e.name)
        if h: h(g, p, e)
        elif e.d.get('cfx'): custom.fire(g, p, e, 'summoned', how)
        elif TEXT['any']: textfx.fire(g, p, e, 'summon')
    if CX['any']: custom.everyone(g, 'any_summoned', e, how)


# ================================================================ turn hooks
def turn_start(g, p):
    P = g.P[p]
    for r in list(P.runes):
        if r.get('exp'): expire(g, p, r)
    P.no_attack = False; P.collected = 0; P.symcount = {}; P.mirror = None
    if TEXT['any']: textfx.until_next_turn(g, p); textfx.everyone(g, 'turn_start', only=p); textfx.everyone(g, 'any_turn_start')
    if CX['any']: custom.everyone(g, 'turn_start', p)
    for pl in (0, 1):                                    # Toxitaloid: an opposing Entity loses 50 HP at the start of each player's turn
        for x in list(g.P[pl].field):
            if x.name == 'Toxitaloid' and active(x):
                c = g.P[1 - pl].field
                if c: g.pick(pl, 'tox', c, key=lambda y: evalue(g, y)).pen += 50


def turn_end(g, p):
    if TEXT['any']: textfx.everyone(g, 'turn_end', only=p)
    if CX['any']: custom.everyone(g, 'turn_end', p)
    for x in g.P[p].field:                               # Skrill: summoned this turn and did not attack
        if x.name == 'Skrill' and active(x) and x.turn == g.turn_count and not x.attacked: g.mod(x, atk=50, hp=50)
    for pl in (0, 1):
        for x in list(g.P[pl].field):
            x.t_atk = 0; x.t_hp = 0; x.attacked = False
            if x.whp is not None:                        # Vorlakk: the weakening and the copied weakened HP end with the turn
                x.whp = None
                if x.fw == 'vorlakk': x.fw = None
            if x.otype_temp: x.otype = None; x.otype_temp = False
    for pl in (0, 1):
        for x in list(g.P[pl].field):
            if x.awake: g.bounce(x)
            elif x.tok and x.d['name'] == 'Amalgamation':
                g.P[pl].field.remove(x)
                for c in x.tcards: g.P[c.owner].gy.append(c)
                x.tcards = []
            elif x.steal == g.turn_count:
                g.P[pl].field.remove(x); x.steal = None; g.place(x.owner, x)
    g.P[p].mirror = None


# ================================================================ Runes
def stay(g, p, card, kind, exp=True, **kw):
    r = dict(card=card, kind=kind, exp=exp, **kw); g.P[p].runes.append(r); return r


def undo(g, p, r):
    for pl in (0, 1):
        for x in g.P[pl].field:
            for a in ('para', 'blind', 'fw', 'prot'):
                if getattr(x, a) is r: setattr(x, a, None)
    if r['kind'] == 'Chamber': g.P[1 - p].chambered = False
    if r['kind'] == 'KronaChip' and r.get('slot') is not None: r['slot'].chip = None


def expire(g, p, r):
    undo(g, p, r); g.P[p].runes.remove(r); g.P[p].gy.append(r['card'])


def drop_chip(g, vp, slot):
    r = slot.chip; slot.chip = None
    if r in g.P[vp].runes: g.P[vp].runes.remove(r); g.P[vp].gy.append(r['card'])


def balance(g, p): return sum(1 for x in g.P[1 - p].field if g.weakened(x)) - sum(1 for x in g.P[p].field if g.weakened(x))


def evolve_options(g, p):
    base = balance(g, p); out = []
    for pl in (0, 1):
        for x in unprot(g.P[pl].field):
            if x.tok or x.noslot: continue
            old = x.otype
            for t in TYPES:
                if t == x.type: continue
                x.otype = t; b = balance(g, p); x.otype = old
                if b > base: out.append((b - base, x, t))
    return out


def r_raid(g, p, c):
    O = g.P[1 - p]; top = [O.deck.pop() for _ in range(min(8, len(O.deck)))]
    for x in sorted([x for x in top if x.d['type'] in ENTITY], key=lambda x: -val(x.d))[:4]: top.remove(x); O.gy.append(x)
    O.deck.extend(top); g.rng.shuffle(O.deck); return 'gy'

def r_deactivate(g, p, c):
    P = g.P[p]; O = g.P[1 - p]; OL = O.level
    x = g.pick(p, 'deact', list(range(0, P.level + 1)), key=lambda n: min(n, OL) - 0.5 * n)
    P.exerted += x; O.exerted += min(x, OL); P.no_attack = True; return 'gy'

def r_restart(g, p, c):
    for pl in (0, 1):
        for x in list(g.P[pl].field):
            if not x.prot: g.slay(x)
    for pl in (0, 1):
        V = g.P[pl]
        if len(V.deck) > 4:                              # ruling A10: draw the remaining Life Cards, then lay 4 new ones as in setup
            for sl in V.life:
                if sl.chip: drop_chip(g, pl, sl)
                V.hand.append(sl.card)
            V.life = [Slot(V.deck.pop()) for _ in range(4)]
    g.P[p].no_attack = True; return 'gy'

def r_eat(g, p, c):
    b = [x for x in g.P[p].field if x.type == 'BEAST' and x.syms and not x.exerted and not x.tok]
    g.pick(p, 'eat', b, key=lambda x: -evalue(g, x)).exerted = True
    for x in list(unprot(g.P[1 - p].field)):
        if x.type == 'LORD': g.slay(x)
    return 'gy'

def r_eliminate(g, p, c):
    t = sorted([x for x in unprot(g.P[1 - p].field) if 5 <= (x.d['level'] or 0) <= 8], key=lambda x: -evalue(g, x))[:2]
    for x in t: g.slay(x)
    return 'gy'

def swap_ent(g, p, x, y):
    g.bounce(x); g.P[p].hand.remove(y); return g.summon(p, y)

def r_swap(g, p, c):
    P = g.P[p]; x = g.pick(p, 'swx', [x for x in P.field if not x.tok and not x.noslot], key=lambda x: -evalue(g, x))
    y = g.pick(p, 'swy', [c for c in P.hand if c.d['type'] in ENTITY], key=lambda c: val(c.d)); swap_ent(g, p, x, y); return 'gy'

def r_upgrade(g, p, c):
    P = g.P[p]
    for sym in collect(g, p, lambda c: c.d['type'] == 'SYMBIOTE', n=3):
        t = [x for x in P.field if can_mutate(x)]
        if not t: break
        e = g.pick(p, 'upg', t, key=lambda x: g.atk(x)); P.hand.remove(sym); old = g.atk(e); oh = g.hp(e); e.syms.append(sym)
        on_change(g, e, old, g.atk(e) > old, g.hp(e) > oh); on_mutate(g, p, e)
    return 'gy'

def r_jak(g, p, c):
    P = g.P[p]; x = g.pick(p, 'jak', [x for x in P.field if not x.tok and not x.noslot and x.card is not None and x.card.d['type'] in ENTITY], key=lambda x: evalue(g, x))
    j = Ent(c, p, g.turn_count, cdef=x.card.d); g.place(p, j); on_summon(g, p, j, 'jak'); return 'field'

def r_forcefield(g, p, c):
    rec = stay(g, p, c, 'Forcefield'); x = g.pick(p, 'ff', [x for x in g.P[p].field if not x.prot], key=lambda x: evalue(g, x)); x.prot = rec; return 'stay'

def strike_start(g, p):
    """Optional reading of Paralysis ('once per turn' while it stays in play): the defender may also use it on the attacker's turn."""
    if not g.para2: return
    q = 1 - p
    for r in g.P[q].runes:
        if r['card'].d['name'] != 'Paralysis' or not coded(r['card'].d): continue
        opts = [x for x in unprot(g.P[p].field) if not x.para and g.can_attack(x)]
        if opts:
            x = g.pick(q, 'par', opts, key=lambda x: g.atk(x)); x.para = r; g.ev(f'  P{q} Paralysis stops {x.name} attacking')


def r_paralysis(g, p, c):
    rec = stay(g, p, c, 'Paralysis'); g.P[p].para_turn = g.turn_count
    x = g.pick(p, 'par', unprot(g.P[1 - p].field), key=lambda x: g.atk(x)); x.para = rec; return 'stay'

def r_exhaust(g, p, c):
    rec = stay(g, p, c, 'Exhaust')
    for x in unprot(g.P[1 - p].field): x.fw = rec
    return 'stay'

def r_wipeout(g, p, c):
    O = g.P[1 - p]; syms = [(x, s) for x in unprot(O.field) for s in x.syms]
    for x, s in sorted(syms, key=lambda t: -val(t[1].d))[:3]: x.syms.remove(s); g.P[s.owner].gy.append(s)
    return 'gy'

def r_blind(g, p, c):
    rec = stay(g, p, c, 'Blind'); x = g.pick(p, 'bl', unprot(g.P[1 - p].field), key=lambda x: g.atk(x)); x.blind = rec; return 'stay'

def r_chip(g, p, c):
    sl = g.pick(p, 'chip', [s for s in g.P[p].life if not s.chip and not s.up]); rec = stay(g, p, c, 'KronaChip', exp=False, slot=sl); sl.chip = rec; return 'stay'

def r_dispell(g, p, c):
    O = g.P[1 - p]; r = g.pick(p, 'dis', O.runes, key=lambda r: r['card'].d['level'])
    undo(g, 1 - p, r); O.runes.remove(r); O.gy.append(r['card']); return 'gy'

def r_conjure(g, p, c):
    collect(g, p, lambda x: x.d['name'] != 'Conjure', src='gy'); return 'gy'

def r_mirror(g, p, c): g.P[p].mirror = g.P[1 - p].level; return 'gy'

def r_awaken(g, p, c):
    P = g.P[p]; y = g.pick(p, 'awk', [x for x in P.hand if x.d['type'] in ENTITY], key=lambda x: val(x.d)); P.hand.remove(y)
    e = Ent(y, p, g.turn_count); e.awake = True; g.summon(p, y, 'awaken', ent=e); g.mod(e, atk=300, hp=300, temp=True); return 'gy'

def r_flick(g, p, c):
    od = g.open_defenders(1 - p)
    def key(x):
        v = evalue(g, x)
        if g.cur == p and x in od: v += 40 if len(od) == 1 else 5          # on your own turn, an untapped defender is the one that matters
        elif g.cur == p and x.exerted: v -= 20
        return v
    g.bounce(g.pick(p, 'flick', unprot(g.P[1 - p].field), key=key)); return 'gy'

def r_amalg(g, p, c):
    P = g.P[p]; syms = sorted([x for x in P.hand if x.d['type'] == 'SYMBIOTE'], key=lambda x: -val(x.d))     # any number: every Symbiote in hand
    for s in syms: P.hand.remove(s)
    e = Ent(None, p, g.turn_count, cdef=dict(TOKEN, name='Amalgamation')); e.tok = True; e.tcards = syms; e.atk_b = e.hp_b = 100 * len(syms)
    g.place(p, e); return 'gy'

def r_ensnare(g, p, c): stay(g, p, c, 'Ensnare'); return 'stay'

def r_chamber(g, p, c): stay(g, p, c, 'Chamber'); g.P[1 - p].chambered = True; return 'stay'

def r_evolve(g, p, c):
    _, x, t = g.pick(p, 'evo', evolve_options(g, p), key=lambda o: o[0]); x.otype = t; x.otype_temp = True; return 'gy'


RUNE = {'Raid': r_raid, 'Deactivate': r_deactivate, 'Restart': r_restart, 'Eat': r_eat, 'Eliminate': r_eliminate, 'Swap': r_swap,
        'Upgrade': r_upgrade, 'Jak': r_jak, 'Forcefield': r_forcefield, 'Paralysis': r_paralysis, 'Exhaust': r_exhaust,
        'Wipeout': r_wipeout, 'Blind': r_blind, 'Krona Chip': r_chip, 'Dispell': r_dispell, 'Conjure': r_conjure, 'Mirror': r_mirror,
        'Awaken': r_awaken, 'Flick': r_flick, 'Amalgamation': r_amalg, 'Ensnare': r_ensnare, 'Chamber': r_chamber, 'Evolve': r_evolve}
# Reflect is resolved inside the attack response window (see do_response)


def _free(g, p): return g.slots(p) < MAX_FIELD

RUNE_OK = {
    'Raid': lambda g, p: len(g.P[1 - p].deck) > 0,
    'Deactivate': lambda g, p: g.P[1 - p].level >= 1 and g.P[p].level >= 1,
    'Restart': lambda g, p: True,
    'Eat': lambda g, p: any(x.type == 'BEAST' and x.syms and not x.exerted and not x.tok for x in g.P[p].field) and any(x.type == 'LORD' for x in unprot(g.P[1 - p].field)),
    'Eliminate': lambda g, p: any(5 <= (x.d['level'] or 0) <= 8 for x in unprot(g.P[1 - p].field)),
    'Swap': lambda g, p: any(not x.tok and not x.noslot for x in g.P[p].field) and any(c.d['type'] in ENTITY for c in g.P[p].hand),
    'Upgrade': lambda g, p: any(can_mutate(x) for x in g.P[p].field) and any(c.d['type'] == 'SYMBIOTE' for c in g.P[p].deck),
    'Jak': lambda g, p: _free(g, p) and any(not x.tok and not x.noslot and x.card is not None and x.card.d['type'] in ENTITY for x in g.P[p].field),
    'Forcefield': lambda g, p: any(not x.prot for x in g.P[p].field),
    'Paralysis': lambda g, p: bool(unprot(g.P[1 - p].field)) and g.P[p].para_turn != g.turn_count,
    'Exhaust': lambda g, p: bool(unprot(g.P[1 - p].field)),
    'Wipeout': lambda g, p: any(x.syms for x in unprot(g.P[1 - p].field)),
    'Blind': lambda g, p: bool(unprot(g.P[1 - p].field)),
    'Krona Chip': lambda g, p: any(not s.chip and not s.up for s in g.P[p].life),
    'Dispell': lambda g, p: bool(g.P[1 - p].runes),
    'Conjure': lambda g, p: any(c.d['name'] != 'Conjure' for c in g.P[p].gy),
    'Mirror': lambda g, p: g.P[1 - p].level > g.P[p].level,
    'Awaken': lambda g, p: _free(g, p) and any(c.d['type'] in ENTITY for c in g.P[p].hand),
    'Flick': lambda g, p: bool(unprot(g.P[1 - p].field)),
    'Amalgamation': lambda g, p: _free(g, p) and sum(c.d['type'] == 'SYMBIOTE' for c in g.P[p].hand) >= 2,
    'Ensnare': lambda g, p: not ensnared(g),
    'Chamber': lambda g, p: not g.P[1 - p].chambered,
    'Evolve': lambda g, p: bool(evolve_options(g, p)),
    'Reflect': lambda g, p: False,
}


def rune_ok(g, p, name):
    d = DEFS.get(name)
    if d is not None and d.get('tfx'): return textfx.rune_ok(g, p, d)
    if d is not None and d.get('cfx'): return custom.can_cast(g, p, d)
    return RUNE_OK.get(name, lambda g, p: False)(g, p)


def dispell_window(g, p, card):
    """The other player may answer a Rune being played with Dispell (Counter Summon)."""
    o = 1 - p; O = g.P[o]
    d = next((c for c in O.hand if c.d['name'] == 'Dispell' and coded(c.d)), None)
    if d and g.lvl(o) >= 4 and g.may(o, 'dispell'):
        O.hand.remove(d); O.gy.append(d); g.note_play(o, d); g.ev(f'  P{o} Dispell negates {card.d["name"]}'); return True
    return False


def akri(g, p, card=None):
    if CX['any']: custom.everyone(g, 'rune_played', p, card)
    if TEXT['any']: textfx.everyone(g, 'opp_rune', only=1 - p); textfx.everyone(g, 'own_rune', only=p)
    for x in g.P[1 - p].field:
        if x.name == 'Akri' and active(x): g.mod(x, atk=20)


PROTECTABLE = ('Eliminate', 'Eat', 'Flick', 'Restart', 'Paralysis', 'Blind', 'Exhaust', 'Wipeout', 'Evolve')


def cast_rune(g, p, card, from_gy=False):
    P = g.P[p]; (P.gy if from_gy else P.hand).remove(card); g.note_play(p, card); g.ev(f'  P{p} plays Rune {card.d["name"]}')
    akri(g, p, card)
    if dispell_window(g, p, card): P.gy.append(card); return
    if card.d.get('tfx'):
        if textfx.cast(g, p, card) == 'gy': P.gy.append(card)
        return
    if card.d.get('cfx'):
        if custom.cast(g, p, card) == 'gy': P.gy.append(card)
        return
    if g.cur == p and card.d['name'] in PROTECTABLE:
        counter_window(g, p, 'rune', None, incoming=card)                     # e.g. Forcefield before Eliminate lands
        if not rune_ok(g, p, card.d['name']): P.gy.append(card); g.ev('  ...it has nothing left to affect'); return
    res = RUNE[card.d['name']](g, p, card)
    if res == 'gy': P.gy.append(card)


def life_counter(g, vp, slot):
    """A Counter Summon Rune was flipped as a Life Card: it may be played for free instead of drawn."""
    n = slot.card.d['name']; text = bool(slot.card.d.get('tfx')); cx = bool(slot.card.d.get('cfx'))
    if (text or cx or (n in RUNE and n != 'Reflect')) and rune_ok(g, vp, n) and g.may(vp, 'lifecounter'):
        V = g.P[vp]; V.life.remove(slot); g.note_play(vp, slot.card); g.ev(f'  P{vp} plays {n} from a Life Card')
        akri(g, vp, slot.card)
        r = textfx.cast(g, vp, slot.card) if text else custom.cast(g, vp, slot.card) if cx else RUNE[n](g, vp, slot.card)
        if r == 'gy': V.gy.append(slot.card)
        on_shatter(g, vp, slot)
        if not V.life: g.lose(vp)
        return True
    return False


# ================================================================ responses to attacks (Counter Summons, Golemite, Wixalon)
def responses(g, vp, p, atts, tgt):
    V = g.P[vp]; opts = []; L = g.lvl(vp)
    if tgt[0] == 'ent':
        for x in V.field:
            if x.name == 'Golemite' and active(x) and not x.exerted and x is not tgt[1] and tgt[1].ctrl == vp: opts.append(('golemite', x))
    for i, c in enumerate(V.hand):
        d = c.d
        if d['type'] != 'RUNE' or d['summon'] != 'COUNTER SUMMON' or d['level'] > L or not coded(d): continue
        n = d['name']
        if n == 'Reflect' and (any(x not in atts and not x.noslot for x in g.P[p].field) or g.P[p].life): opts.append(('reflect', i))
        elif n == 'Flick' and unprot(atts): opts.append(('flick', i))
        elif n == 'Swap' and tgt[0] == 'ent' and tgt[1].ctrl == vp and not tgt[1].tok and any(c2.d['type'] in ENTITY for c2 in V.hand): opts.append(('swap', i))
        elif n == 'Upgrade' and rune_ok(g, vp, 'Upgrade'): opts.append(('upgrade', i))
        elif n == 'Wipeout' and any(a.syms for a in unprot(atts)): opts.append(('wipeout', i))
    if g.slots(vp) < MAX_FIELD:
        for i, c in enumerate(V.gy):
            if c.d['name'] == 'Wixalon' and coded(c.d) and c.d['gy_cost'] <= V.level: opts.append(('wixalon', i)); break
    if CX['any']: opts += custom.responses(g, vp, atts, tgt)
    return opts


def do_response(g, vp, p, ch, atts, tgt):
    V = g.P[vp]; k = ch[0]
    if k == 'golemite': ch[1].exerted = True; g.ev('  Golemite blocks the attack'); return 'cancel'
    if k == 'wixalon':
        e = g.revive(vp, V.gy[ch[1]]); e.fw = 'self'; return None
    card = V.hand[ch[1]]; V.hand.remove(card); g.note_play(vp, card); g.ev(f'  P{vp} responds with {card.d["name"]}')
    akri(g, vp, card)
    if dispell_window(g, vp, card): V.gy.append(card); return None
    V.gy.append(card)
    if k == 'cx': return custom.respond(g, vp, card, atts, tgt)
    if k == 'flick':
        t = unprot(atts)
        if not t: return None
        g.bounce(g.choose(vp, 'flick', t, lambda: max(t, key=lambda a: g.atk(a)))); return [a for a in atts if a in g.P[a.ctrl].field], tgt
    if k == 'swap':
        hs = [c for c in V.hand if c.d['type'] in ENTITY]
        y = g.choose(vp, 'swap_in', hs, lambda: max(hs, key=lambda c: c.d['hp'])); n = swap_ent(g, vp, tgt[1], y); return atts, ('ent', n)
    if k == 'upgrade': r_upgrade(g, vp, card); return None
    if k == 'wipeout': r_wipeout_on(g, atts); return None
    if k == 'reflect':
        A = g.P[p]; others = [x for x in A.field if x not in atts and not x.noslot]
        life_ok = bool(A.life) and not [x for x in others if not x.exerted]
        if g.human(vp):                                  # a person redirects it: any other attacker-side Entity, or a Life Card
            down = [sl for sl in A.life if not sl.up]
            opts = (down if life_ok else []) + others
            if not opts: return 'cancel'
            ch = g.choose(vp, 'reflect', opts, lambda: opts[0])
            if isinstance(ch, Slot): return atts, ('life', p, A.life.index(ch))
            return atts, ('ent', ch)
        if life_ok: return atts, ('life', p, 'down', vp)
        if others:
            good = [x for x in others if g.preview_ent(atts, x, not x.exerted)['kills']]
            return atts, ('ent', max(good or others, key=lambda x: evalue(g, x)))
        return 'cancel'
    return None


def r_wipeout_on(g, atts):
    syms = [(a, s) for a in unprot(atts) for s in a.syms]
    for a, s in sorted(syms, key=lambda t: -val(t[1].d))[:3]: a.syms.remove(s); g.P[s.owner].gy.append(s)


def window_attack(g, p, atts, tgt):
    vp = tgt[1].ctrl if tgt[0] == 'ent' else tgt[1]
    for _ in range(3):
        opts = responses(g, vp, p, atts, tgt)
        if not opts: break
        ch = g.bots[vp].respond(g, vp, (p, atts, tgt), opts)
        if ch is None: break
        r = do_response(g, vp, p, ch, atts, tgt)
        if r == 'cancel': return None
        if r: atts, tgt = r
        atts = [a for a in atts if a in g.P[a.ctrl].field]
        if not atts: return None
        if tgt[0] == 'ent' and tgt[1] not in g.P[tgt[1].ctrl].field: return None
        vp = tgt[1].ctrl if tgt[0] == 'ent' else tgt[1]
    return atts, tgt


# ================================================================ Counter Summons in reply to any action
COUNTER_ANY = ('Flick', 'Swap', 'Upgrade', 'Forcefield', 'Wipeout', 'Amalgamation', 'Evolve', 'Dispell')


def counter_options(g, o):
    """Counter Summon Runes player o may play right now on the opponent's turn (Reflect only answers attacks)."""
    O = g.P[o]; out = []
    for i, c in enumerate(O.hand):
        d = c.d
        if d['type'] == 'RUNE' and d['summon'] == 'COUNTER SUMMON' and d['name'] in COUNTER_ANY and coded(d) and d['level'] <= O.level and rune_ok(g, o, d['name']):
            out.append(i)
        elif d.get('cfx') and d['type'] == 'RUNE' and (d['level'] or 0) <= O.level and custom.counter_ok(g, o, c): out.append(i)
    return out


def counter_window(g, p, when, action, incoming=None):
    """After an action by p (or, with incoming, before p's Rune resolves) the opponent may answer with Counter Summon Runes."""
    o = 1 - p
    for _ in range(3):
        if g.winner is not None: return
        opts = counter_options(g, o)
        if incoming is not None: opts = [i for i in opts if g.P[o].hand[i].d['name'] == 'Forcefield']
        if not opts: return
        ask = getattr(g.bots[o], 'counter', None)
        i = ask(g, o, when, action, opts, incoming) if ask else None
        if i is None: return
        cast_rune(g, o, g.P[o].hand[i])


# ================================================================ activated abilities
def life_targets(O): return [k for k, s in enumerate(O.life) if s.up] + (['down'] if any(not s.up for s in O.life) else [])


def abilities(g, p, phase):
    P = g.P[p]; O = g.P[1 - p]; acts = []; free = g.slots(p) < MAX_FIELD
    for i, e in enumerate(P.field):
        if not active(e): continue
        n = e.name; fresh = not once(g, e, 'a')
        if phase == 'main':
            if n == 'Wendimort' and fresh and P.life: acts.append(('ab', 'wendimort', i))
            elif n == 'Vorlakk' and fresh and vorlakk_weaken(e.d): acts += vorlakk_acts(g, p, i)
            elif n == 'Squiblet' and fresh and any(c.d['type'] in ENTITY and c.d['level'] == 3 for c in P.deck): acts.append(('ab', 'squiblet', i))
            elif n == 'Tythal' and fresh and P.deck: acts.append(('ab', 'tythal', i))
            elif n == 'Marok' and fresh and g.slots(p) == 1 and any(c.d['type'] in ENTITY for c in P.deck): acts.append(('ab', 'marok', i))
            elif n == 'Grimly' and fresh and not e.exerted and g.slots(1 - p) < MAX_FIELD:      # ruling B2: onto their own field
                for k, c in enumerate(O.gy):
                    if c.d['type'] in ENTITY: acts.append(('ab', 'grimly', i, k))
            elif n == 'Mamalian' and e.mount is None and not e.mounted_on:
                for j, x in enumerate(P.field):
                    if x is not e and x.owner == p and not x.tok and not x.noslot and x.mount is None and not x.mounted_on: acts.append(('ab', 'mount', i, j))
            elif n == 'Oceaa' and e.partner is None:
                for j, x in enumerate(P.field):
                    if x.name == 'Aguos' and active(x): acts.append(('ab', 'oceaa', i, j))
            elif n == 'Grillian' and fresh and not e.exerted and e.swap is None:
                for j, x in enumerate(O.field):
                    if not x.tok and not x.noslot and x.swap is None: acts.append(('ab', 'grillian', i, j))
        else:
            if n == 'Narlah' and fresh and P.level >= 1:
                for j, x in enumerate(P.field):
                    if x.exerted: acts.append(('ab', 'narlah', i, j))
            elif n == 'Arantiko' and fresh and not e.exerted and O.life:
                for j, x in enumerate(O.field):
                    if not x.exerted and not x.noslot and not x.para:
                        if arantiko_nodef(e.d) and any(d is not x for d in g.open_defenders(1 - p)): continue   # new wording: only with no other defender
                        for k in life_targets(O): acts.append(('ab', 'arantiko', i, j, k))
            elif n == 'Vorlakk' and fresh and vorlakk_weaken(e.d): acts += vorlakk_acts(g, p, i)
            elif n == 'Vorlakk' and fresh:
                for j, x in enumerate(O.field):
                    if not x.exerted and not x.noslot and not x.para:
                        for m in range(len(P.field)): acts.append(('ab', 'vorlakk', i, j, m))
            elif n == 'Ronabeak' and fresh and g.can_attack(e) and P.level >= 2:
                ts = [('e', j) for j in range(len(O.field))]
                if not g.open_defenders(1 - p): ts += [('l', k) for k in life_targets(O)]
                for a, b in combinations(ts, 2): acts.append(('ab', 'ronabeak', i, a, b))
                for a in ts: acts.append(('ab', 'ronabeak', i, a, a))          # the same target twice (e.g. a Krona Chip Life Card)
            elif n == 'Barbom' and g.can_attack(e):
                bs = [j for j, x in enumerate(O.field) if x.type == 'BEAST']
                for r in range(2, len(bs) + 1):
                    for sub in combinations(bs, r): acts.append(('ab', 'barbom', i, sub))
            elif n == 'Aerothia' and 'Aerothia' not in g.once[p] and g.can_attack(e) and O.life and g.open_defenders(1 - p) \
                    and all(x.type == 'BEAST' for x in P.field if not x.noslot):
                for k in life_targets(O): acts.append(('ab', 'aerothia', i, k))
    if phase == 'main' and TEXT['any']: acts += textfx.abilities(g, p)
    if CX['any']: acts += custom.abilities(g, p, phase)
    for gi, c in enumerate(P.gy):                        # Watunga: switch with a Beast on your turn (once per turn with the new wording)
        if c.d['name'] == 'Watunga' and coded(c.d):
            if watunga_once(c.d) and ('Watunga', g.turn_count) in g.once[p]: break
            for j, x in enumerate(P.field):
                if x.type == 'BEAST' and not x.tok and not x.noslot and x.mount is None: acts.append(('ab', 'watunga', gi, j))
            break
    return acts


def do_ability(g, p, a):
    P = g.P[p]; O = g.P[1 - p]; k = a[1]
    if k == 'text': textfx.use(g, p, a); return
    if k in ('custom', 'cardx'): custom.use(g, p, a); return
    g.ev(f'  P{p} uses ability {k}')
    if k == 'watunga':
        c = P.gy.pop(a[2])
        if watunga_once(c.d): g.once[p].add(('Watunga', g.turn_count))
        g.to_gy(P.field[a[3]]); g.summon(p, c, 'switch'); return
    e = P.field[a[2]]
    if k in ('wendimort', 'squiblet', 'tythal', 'marok', 'narlah', 'grimly', 'grillian', 'arantiko', 'vorlakk', 'ronabeak'): mark(g, e, 'a')
    if k == 'wendimort':
        known = [x for x in P.life if x.up and x.card.d['type'] == 'RUNE']   # a Life Card already face up (e.g. by Ignar) that is a Rune
        down = [x for x in P.life if not x.up]
        sl = known[0] if known else g.choose(p, 'wendimort_reveal', down or P.life, lambda: g.rng.choice(down or P.life))   # the player picks a face-down one
        if sl.card.d['type'] != 'RUNE': return
        if wendimort_sparr(e.d):                         # new wording: may draw it; a charged Sparr takes its place
            unex = wendimort_unexerted(e.d)              # current wording: it must be an unexerted Sparr, so it costs 1 Sparr Level
            if (P.level < 1 if unex else P.charged < 1) or not g.may(p, 'wendimort', key=lambda x: wendimort_yes(g, p) == x): return
            if sl.chip: drop_chip(g, p, sl)
            if P.exerted and not unex: P.exerted -= 1    # earlier wording: an exerted Sparr is used first, so no level is lost
            P.charged -= 1; g._uid += 1
            P.life[P.life.index(sl)] = Slot(Card(DEFS['Sparr'], g._uid, p)); P.hand.append(sl.card)
            g.ev(f'  P{p} Wendimort: draws {sl.card.d["name"]}, a charged Sparr becomes that Life Card'); return
        if P.deck:                                       # original wording: draw it, the top card of the deck replaces it
            if sl.chip: drop_chip(g, p, sl)
            P.life.remove(sl); P.hand.append(sl.card); P.life.append(Slot(P.deck.pop()))
    elif k == 'squiblet': collect(g, p, lambda c: c.d['type'] in ENTITY and c.d['level'] == 3)
    elif k == 'tythal':
        top = [P.deck.pop() for _ in range(min(2, len(P.deck)))]; keep = g.pick(p, 'tyt', top, key=lambda c: val(c.d)); P.hand.append(keep)
        for c in top:
            if c is not keep: P.gy.append(c)
    elif k == 'marok': collect(g, p, lambda c: c.d['type'] in ENTITY)
    elif k == 'narlah': P.exerted += 1; P.field[a[3]].exerted = False
    elif k == 'grimly':
        e.exerted = True; c = O.gy[a[3]]                 # ruling B2: no cost, onto their field (uses one of their slots), 0 ATK, summoning effect triggers
        if g.slots(1 - p) < MAX_FIELD:
            O.gy.remove(c); n = Ent(c, 1 - p, g.turn_count); n.atk0 = True; g.summon(1 - p, c, 'revive', ent=n); on_revive(g, 1 - p, n, by=p)
    elif k == 'mount':
        m = P.field[a[3]]; P.field.remove(m); e.mount = m; m.mounted_on = e; m.neg = e
    elif k == 'oceaa': old = g.atk(e); e.partner = P.field[a[3]]; gain_dyn(g, [e], [old])
    elif k == 'grillian':
        e.exerted = True; t = O.field[a[3]]
        be = e.ov or (e.d['hp'], e.d['hp_weak'], e.d['atk'], e.d['seals']); bt = t.ov or (t.d['hp'], t.d['hp_weak'], t.d['atk'], t.d['seals'])
        e.ov, t.ov, e.swap, t.swap = bt, be, t, e
    elif k == 'arantiko':
        e.exerted = True; x = O.field[a[3]]; g.exert_attackers(1 - p, [x]); g.resolve_attack(1 - p, [x], ('life', 1 - p, a[4]), respond=False)
    elif k == 'vorlakk' and vorlakk_weaken(e.d):          # new wording: weaken one of yours; its weakened HP copies theirs until end of turn
        x = O.field[a[3]]; m = P.field[a[4]]; vorlakk_apply(g, m, x)
        g.ev(f'  P{p} Vorlakk weakens {m.label}: weakened HP {m.whp[0]} (as {x.label}) until end of turn')
    elif k == 'vorlakk':
        x = O.field[a[3]]; m = P.field[a[4]]; g.exert_attackers(1 - p, [x]); g.resolve_attack(1 - p, [x], ('ent', m))
    elif k == 'ronabeak':
        P.exerted += 2; ts = []; down = [s for s in O.life if not s.up]; g.rng.shuffle(down)
        for t in a[3:5]:
            if t[0] == 'e': ts.append(('ent', O.field[t[1]]))
            elif t[1] == 'down': ts.append(('slot', down[0] if a[3] == a[4] else down.pop(0)))      # same face-down card twice, or two different ones
            else: ts.append(('slot', O.life[t[1]]))
        e.attacked = True
        for t in ts:
            if e not in P.field or g.winner is not None: break
            if t[0] == 'ent' and t[1] not in g.P[t[1].ctrl].field: continue
            if t[0] == 'slot':
                if t[1] not in O.life: continue
                t = ('life', 1 - p, O.life.index(t[1]))
            g.resolve_attack(p, [e], t)
        if e in P.field: g.exert_attackers(p, [e])
    elif k == 'barbom':
        ts = [O.field[j] for j in a[3]]; g.exert_attackers(p, [e])            # ruling B12: each Beast is compared and strikes back at the same time
        kills = [t for t in ts if g.atk(e) + g.ens_bonus([e], t) >= g.hp(t)]
        dies = any(not t.exerted and g.atk(t) + (10 if ensnared(g) and g.weakened(e) else 0) >= g.hp(e) for t in ts)
        for t in kills: g.slay(t, by=[e])
        if dies: g.slay(e, by=[t for t in ts if not t.exerted])
    elif k == 'aerothia':
        g.once[p].add('Aerothia'); g.exert_attackers(p, [e]); g.resolve_attack(p, [e], ('life', 1 - p, a[3]))


# Effects the sheet describes as information only (no board effect): Vizion, Glimmix, Rimostaur
IMPLEMENTED = set(ON_SUMMON) | set(RUNE) | {'Reflect', 'Skru', 'Groak', 'Brocamor', 'Nykrone', 'Zanthopolis', 'Golemite', 'Ronabeak', 'Barbom',
    'Arantiko', 'Olexius', 'Skrill', 'Grimly', 'Tythal', 'Akri', 'Squiblet', 'Grillian', 'Narlah', 'Igli', 'Goum', 'Glimmix', 'Mamalian',
    'Wixalon', 'Furyko', 'Vizion', 'Nurac', 'Oceaa', 'Zenneth', 'Toxitaloid', 'Vorlakk', 'Marok', 'Aerothia', 'Watunga', 'Ryaakin',
    'Wendimort', 'Rimostaur'}


# Other wordings that are programmed too, besides the built-in one. The code reads the card's current wording to pick the rules,
# so trying out a new wording and reverting to the original both play correctly.
WORDINGS = {
    'Vorlakk': ['Once per turn, you may force an opponent\u2019s Entity to attack one of your Entities.'],                 # original: a forced attack
    'Arantiko': ["Once per turn, you may exert Arantiko to force an opponent's Entity to attack one of their own Life Cards."],   # original: even with defenders
    'Wendimort': ['Once per turn, you may reveal one of your Life Cards. If it is a Rune card, draw it and replace that Life Card with the top card of your deck.',
                  'Once per turn, you may reveal one of your Life Cards. If it is a Rune card, you may draw it and replace that Life Card with a charged Sparr card.'],   # any charged Sparr (an exerted one first)
    'Paralysis': ['Once per turn, choose an Entity. It cannot attack until your next turn. Discard Paralysis on your next turn.'],
    'Reflect': ['Reflect back ATK damage onto another Entity of your choice, or a Life Card if there are no defending Entities.'],
    'Watunga': ['If Watunga is in your Graveyard, it may switch places with a Beast you control.',    # original: no once-per-turn limit
                'Once per turn, if Watunga is in your Graveyard, it may switch places with a Beast you control.'],
    'Groak': ['Once per turn, if Groak is slayed by an Entity you control, you may immediately revive it with Sparr to gain double ATK until slayed.'],
}

# The clearer wordings suggested in the card wording review (Dec 2026). Each one means what the card is already programmed
# to do, so a card keeps its programmed effect when the master sheet switches to it.
REVIEWED = {
    "Aerothia": "Once per game, if you control only Beasts, Aerothia can attack a Life Card even if your opponent has defending Entities.",
    "Akri": "Each time an opponent plays a Rune card, Akri gains 20 ATK until slayed.",
    "Amalgamation": "Combine 2 or more Symbiotes from your hand into a typeless Entity on your field with 100 ATK/HP per Symbiote. Discard it at end of turn.",
    "Barbom": "Barbom may attack multiple Beasts at once.",
    "Chamber": "Your opponent's \"When summoned\" effects are negated until your next turn. Discard Chamber then.",
    "Clovis": "When summoned, all exerted Entities are slayed. Warriors you control do not exert when they attack, but still attack once per turn. If Clovis attacks a Life Card that is Ignar, you lose the game.",
    "Conjure": "Collect 1 card except Conjure from your Graveyard.",
    "Deactivate": "Exert X of your Sparr cards. Your opponent exerts X of theirs, or as many as they can. You cannot attack this turn.",
    "Dispell": "Negate and discard a Rune card in play.",
    "Emorth": "When summoned, Beasts you control gain 100 ATK/HP. If one of your Life Cards is shattered, you may replace it with Emorth from your field. If Emorth attacks a Life Card that is Clovis, you lose the game.",
    "Ensnare": "All weakened Entities cannot attack, and attackers gain 10 ATK against them until your next turn. Discard Ensnare on your next turn.",
    "Evolve": "Turn any Entity's type into another of your choice until end of turn.",
    "Flick": "Return 1 of your opponent's Entities to their hand.",
    "Fowlimar": "When summoned, negate an opponent's Entity's effect until Fowlimar is slayed.",
    "Furyko": "When Furyko is mutated, your opponent reveals their hand. You may reveal one of your Life Cards to slay an Entity in their hand.",
    "Glimmix": "If Glimmix is drawn or collected outside the Draw Phase, look at an opponent's Life Card.",
    "Golemite": "If another Entity you control is attacked, you may exert Golemite to cancel the attack.",
    "Goum": "Once during your turn, if an Entity gains ATK, draw 1 card. If Igli is in play, you may also collect a Symbiote from your Graveyard.",
    "Grackle": "When summoned, if you have 2 or more Entities in your Graveyard, you may take control of 2 Entities your opponent controls until the end of turn.",
    "Grillian": "Once per turn, you may exert Grillian to switch HP/ATK/weakened HP with an opponent's Entity until either is slayed.",
    "Grimly": "Once per turn, you may exert Grimly to revive an opponent's Entity onto their field, with 0 ATK.",
    "Groak": "Once per turn, if Groak is slayed by an Entity you control, you may immediately revive it by paying its Graveyard cost. It has double ATK until slayed.",
    "Igli": "Once during your turn, if an Entity gains HP, draw 1 card. If Goum is in play, you may also collect a Symbiote from your Graveyard.",
    "Ignar": "When summoned, reveal 2 opponent Life Cards. While you control Ignar, your Lords that are slayed are shuffled into your deck. If Ignar attacks a Life Card that is Emorth, you lose the game.",
    "Jak": "Jak becomes a duplicate of any Entity you control. It takes one of your 4 Entity slots. Jak stays on the field until slayed.",
    "Keligrin": "When summoned, if your opponent controls a Beast with higher HP than Kelegrin, Kelegrin gains that Beast's effect.",
    "Krona Chip": "Attach Krona Chip to one of your Life Cards. It now requires 2 attacks in one turn to reveal.",
    "Lektrigo": "When summoned, all opponent Entities lose 50 ATK and all your Entities gain 50 ATK until the end of turn.",
    "Mamalian": "If Mamalian is in play, you may mount 1 Entity onto it. (Combine ATK/HP; mounted Entity's effects cancel, and neither can be mutated.)",
    "Mirror": "If your Sparr Level is lower than your opponent's, use their Sparr Level this turn to summon Entities or play Rune cards.",
    "Nimian": "When summoned, if you control another Lord, Nimian may perform that Lord's summoning effect.",
    "Olexius": "While you control Olexius, Lords you control gain 100 ATK.",
    "Paralysis": "Once per turn, choose an Entity. It cannot attack until your next turn. Discard Paralysis then.",
    "Polymorth": "When summoned, if Polymorth is weakened, you may gain control of an opponent's Warrior until the end of turn.",
    "Reflect": "When one of your Entities is attacked, redirect the attack onto another of your opponent's Entities, or one of their Life Cards if they have no defending Entities.",
    "Restart": "Slay all Entities. Players with more than 4 cards in their deck draw their remaining Life Cards, then set 4 new ones from the top of their deck. You cannot attack this turn.",
    "Ryaakin": "Once per turn, when Ryaakin is mutated, you may collect a Rune card from your deck. Shuffle your deck.",
    "Skrill": "If Skrill is summoned and doesn't attack this turn, it gains 50 ATK/HP until slayed.",
    "Swap": "Switch any of your Entities on the field with one in your hand, ignoring its level.",
    "Toxitaloid": "At the start of each player's turn, an opponent's Entity of your choice loses 50 HP while Toxitaloid remains on your field.",
    "Upgrade": "Collect up to 3 Symbiotes from your deck and mutate them to your Entities. Shuffle your deck.",
    "Vizion": "Once per turn, if any Entity gains ATK, you can look at one of your Life Cards.",
    "Vorlakk": "Once per turn, you may force an opponent's unexerted Entity to attack one of your Entities.",
    "Wendimort": "Once per turn, you may reveal one of your Life Cards. If it is a Rune card, draw it and replace that Life Card with the top card of your deck. If not, turn it face down.",
    "Wipeout": "Discard up to 3 of your opponent's Symbiotes mutated to their Entities.",
    "Zanthopolis": "Once per turn, if Zanthopolis gains ATK, you may play a Rune card from your Graveyard for free.",
    "Zenneth": "Once per game, if an Entity reaches 500 ATK by stat increase effects, shatter one of your opponent's Life Cards.",
    "Zytune": "When summoned, Zytune gains 50 HP per other Lord on your field until slayed.",
}
for _n, _w in REVIEWED.items(): WORDINGS.setdefault(_n, []).append(_w)


def vorlakk_weaken(d): return 'weaken' in (d.get('effect') or '').lower()
def arantiko_nodef(d): return 'no defending' in (d.get('effect') or '').lower()


def weak_hp(x):
    """An Entity's printed weakened HP (after a Grillian swap, the swapped one)."""
    return x.ov[1] if x.ov else x.d['hp_weak']


def vorlakk_acts(g, p, i):
    P = g.P[p]; O = g.P[1 - p]
    return [('ab', 'vorlakk', i, j, m) for j, x in enumerate(O.field) if not x.noslot
            for m, y in enumerate(P.field) if not y.noslot]


def vorlakk_apply(g, m, x):
    m.whp = (weak_hp(x), g.turn_count)
    if not m.fw: m.fw = 'vorlakk'


def wendimort_sparr(d): return 'sparr' in (d.get('effect') or '').lower()


def wendimort_unexerted(d): return 'unexerted' in (d.get('effect') or '').lower()


def wendimort_yes(g, p):
    """Is drawing the revealed Rune worth a charged Sparr? With the earlier wording, yes if an exerted Sparr can go (no level
    lost this turn). Otherwise yes if the player keeps enough Sparr Level for the Entities in hand."""
    P = g.P[p]; e = next((x for x in P.field if x.name == 'Wendimort'), None)
    unex = e is not None and wendimort_unexerted(e.d)
    if P.exerted and not unex: return True
    need = max([c.d['level'] or 0 for c in P.hand if c.d['type'] in ENTITY] or [0])
    left = (P.level if unex else P.charged) - 1
    return left >= max(3, need)


def watunga_once(d): return 'per turn' in (d.get('effect') or '').lower()     # 'Once per turn' or 'only one Watunga per turn'


def programmed(name, eff, builtin=None):
    """True when this wording of a programmed card is one the code was written for (the built-in wording or one in WORDINGS)."""
    if name not in IMPLEMENTED: return False
    if builtin is None: return True
    return any(textfx.same_words(w, eff) for w in [builtin.get('effect')] + WORDINGS.get(name, []))


def read_text():
    """Decide which cards play from their wording: new cards, and programmed cards whose wording was changed (when it can be read).
    Each card's def gets tfx (the read clauses, or None) and tread (what was read and any sentence that could not be)."""
    B = {c['name']: c for c in BUILTIN}; TEXT['any'] = TEXT['static'] = False
    custom.assign(DEFS)
    for n, d in DEFS.items():
        d['tfx'] = None; d['tread'] = None
        if d['type'] == 'SPARR' or not d.get('has_effect'): continue
        b = B.get(n)
        if b and programmed(n, d['effect'], b): continue
        if custom.apply(d): continue                     # programmed on this PC (a file in the effects folder) for this wording
        if d['type'] == 'SYMBIOTE': continue
        cl, pr = textfx.parse(d['effect'], n, d['type'])
        d['tread'] = dict(problems=pr, summary=textfx.describe(cl) if cl else '')
        if cl and not pr:
            d['tfx'] = cl; TEXT['any'] = True
            if any(c['static'] for c in cl): TEXT['static'] = True


read_text()
ON_RELOAD.insert(0, read_text)
