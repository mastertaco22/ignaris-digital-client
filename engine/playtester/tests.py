"""Rule and effect checks. Run: python tests.py"""
import fx
from engine import Game, Ent, Card, Slot, DEFS
from bots import RandomBot


class Scripted(RandomBot):
    """Deterministic test bot: takes the first/best option, says yes to every optional effect, answers attacks with the first response."""
    def mulligan(s, g, p): return False
    def main(s, g, p, acts): return ('end',)
    def strike(s, g, p, acts): return ('end',)
    def pick(s, g, p, kind, options, key=None): return max(options, key=key) if key else options[0]
    def respond(s, g, p, ctx, opts): return opts[0]
    def counter(s, g, p, when, action, opts, incoming): return None


def mk():
    deck = ['Sparr'] * 25 + [n for n, d in DEFS.items() if d['type'] == 'BEAST'][:25]
    g = Game([deck, deck], [Scripted(), Scripted()], seed=1); g.setup(); g.turn_count = 5
    for p in (0, 1): g.P[p].hand = []; g.P[p].charged = 9
    return g


def card(g, p, name): g._uid += 1; return Card(DEFS[name], g._uid, p)
def put(g, p, name, exerted=False):
    e = Ent(card(g, p, name), p, g.turn_count); e.exerted = exerted; g.place(p, e); return e
def give(g, p, *names):
    for n in names: g.P[p].hand.append(card(g, p, n))
    return g.P[p].hand[-1]
def set_life(g, p, name):
    for sl in g.P[p].life: sl.card = card(g, p, name); sl.up = False
def inplay(g, e): return e in g.P[e.ctrl].field


# 1 weakness is all-or-nothing and counts exerted Entities
g = mk(); t = put(g, 0, 'Timagar'); assert g.hp(t) == 440
for _ in range(3): put(g, 1, 'Vectunia')
assert g.hp(t) == 140; g.P[1].field.pop(); assert g.hp(t) == 440

# 2 exerted defenders do not hit back; unexerted ones do
g = mk(); a = put(g, 0, 'Vectunia'); d = put(g, 1, 'Timagar', exerted=True); g.attack(0, (0,), ('ent', 0)); assert inplay(g, d) and inplay(g, a)
g = mk(); a = put(g, 0, 'Vectunia'); d = put(g, 1, 'Reek'); g.attack(0, (0,), ('ent', 0)); assert not inplay(g, a)

# 3 multi-attack: combined ATK, separate counters
g = mk(); a1 = put(g, 0, 'Vectunia'); a2 = put(g, 0, 'Timagar'); d = put(g, 1, 'Timagar'); g.attack(0, (0, 1), ('ent', 0))
assert not inplay(g, d) and inplay(g, a1) and inplay(g, a2)

# 4 Ancient loop: lose at the flip
g = mk(); put(g, 0, 'Emorth'); set_life(g, 1, 'Clovis'); g.attack(0, (0,), ('life', 0)); assert g.winner == 1

# 5 Symbiotes: stats and Phantom Seals count toward weakness
g = mk(); t = put(g, 0, 'Timagar'); w = put(g, 1, 'Vectunia'); w.syms.append(card(g, 1, 'Grukan')); assert g.hp(t) == 140
w.syms.append(card(g, 1, 'Agath')); assert g.atk(w) == 600

# 6 Life Cards: a non-Entity is drawn and shattered
g = mk(); put(g, 0, 'Vectunia'); set_life(g, 1, 'Sparr'); g.attack(0, (0,), ('life', 0)); assert len(g.P[1].life) == 3

# 7 Garganti slays weakened Entities when summoned
g = mk(); t = put(g, 1, 'Timagar'); put(g, 0, 'Vectunia'); put(g, 0, 'Vectunia'); g.summon(0, card(g, 0, 'Garganti')); assert not inplay(g, t)

# 8 Clovis slays every exerted Entity, both sides
g = mk(); x1 = put(g, 0, 'Vectunia', exerted=True); x2 = put(g, 1, 'Timagar', exerted=True); x3 = put(g, 1, 'Reek'); g.summon(0, card(g, 0, 'Clovis'))
assert not inplay(g, x1) and not inplay(g, x2) and inplay(g, x3)

# 9 combo: Exhaust then Garganti
g = mk(); t = put(g, 1, 'Timagar'); r = give(g, 0, 'Exhaust'); fx.cast_rune(g, 0, r); assert g.weakened(t); g.summon(0, card(g, 0, 'Garganti')); assert not inplay(g, t)

# 10 combo: Awaken pushes an Entity to 500+ ATK, which triggers Zenneth
g = mk(); put(g, 0, 'Zenneth'); give(g, 0, 'Awaken', 'Oceaa'); fx.cast_rune(g, 0, g.P[0].hand[0]); assert len(g.P[1].life) == 3

# 11 Reflect redirects the attack onto another of the attacker's Entities
g = mk(); a = put(g, 0, 'Vectunia'); other = put(g, 0, 'Reek'); d = put(g, 1, 'Timagar'); give(g, 1, 'Reflect'); g.attack(0, (0,), ('ent', 0))
assert inplay(g, d) and not inplay(g, other) and any(c.d['name'] == 'Reflect' for c in g.P[1].gy)

# 12 Golemite blocks an attack on another Entity
g = mk(); put(g, 0, 'Vectunia'); d = put(g, 1, 'Timagar'); gol = put(g, 1, 'Golemite'); g.attack(0, (0,), ('ent', 0)); assert inplay(g, d) and gol.exerted

# 13 Krona Chip needs two attacks at once
g = mk(); a1 = put(g, 0, 'Vectunia'); a2 = put(g, 0, 'Timagar'); set_life(g, 1, 'Sparr'); give(g, 1, 'Krona Chip'); fx.cast_rune(g, 1, g.P[1].hand[0])
g.chip_acc = {}; g.attack_life(0, [a1], 1, 0); assert len(g.P[1].life) == 4
g.chip_acc = {}; g.attack_life(0, [a1, a2], 1, 0); assert len(g.P[1].life) == 3

# 14 Restart slays everything and replaces Life Cards
g = mk(); put(g, 0, 'Vectunia'); put(g, 1, 'Timagar'); old = [s.card for s in g.P[1].life]; r = give(g, 0, 'Restart'); fx.cast_rune(g, 0, r)
assert not g.P[0].field and not g.P[1].field and len(g.P[1].life) == 4 and all(c in g.P[1].hand for c in old) and g.P[0].no_attack

# 15 Mamalian mounts an Entity: stats combine, both leave together
g = mk(); m = put(g, 0, 'Mamalian'); t = put(g, 0, 'Timagar'); g.chip_acc = {}; fx.do_ability(g, 0, ('ab', 'mount', 0, 1))
assert g.P[0].field == [m] and g.atk(m) == 360 and g.slots(0) == 1; g.slay(m); assert t.card in g.P[0].gy and m.card in g.P[0].gy

# 16 Toxitaloid lowers HP at the start of each player's turn
g = mk(); put(g, 0, 'Toxitaloid'); t = put(g, 1, 'Timagar'); fx.turn_start(g, 0); assert g.hp(t) == 390; fx.turn_start(g, 1); assert g.hp(t) == 340

# 17 Skrill gains 50 if it did not attack the turn it was summoned
g = mk(); s1 = g.summon(0, card(g, 0, 'Skrill')); fx.turn_end(g, 0); assert g.atk(s1) == 390
g = mk(); s2 = g.summon(0, card(g, 0, 'Skrill')); s2.attacked = True; fx.turn_end(g, 0); assert g.atk(s2) == 340

# 18 Mirror raises your Sparr Level to the opponent's
g = mk(); g.P[0].charged = 1; g.P[1].charged = 7; r = give(g, 0, 'Mirror'); fx.cast_rune(g, 0, r); assert g.lvl(0) == 7

# 19 Grackle steals two Entities until end of turn, then they go home
g = mk(); g.P[0].gy = [card(g, 0, 'Vectunia'), card(g, 0, 'Reek')]; x = put(g, 1, 'Timagar'); y = put(g, 1, 'Reek'); g.summon(0, card(g, 0, 'Grackle'))
assert x in g.P[0].field and y in g.P[0].field; fx.turn_end(g, 0); assert x in g.P[1].field and y in g.P[1].field

# 20 Regu stays on the field when its host is slain
g = mk(); h = put(g, 0, 'Vectunia'); h.syms.append(card(g, 0, 'Regu')); g.slay(h); assert len(g.P[0].field) == 1 and g.hp(g.P[0].field[0]) == 300 and g.slots(0) == 0

# 21 Ignar: reveals 2 opposing Life Cards; while it is out, each slain Lord you own is shuffled into your deck, other types go to the Graveyard
g = mk(); g.P[0].gy = [card(g, 0, 'Vectunia')]; n0 = len(g.P[0].deck); g.summon(0, card(g, 0, 'Ignar'))
assert sum(s.up for s in g.P[1].life) == 2 and len(g.P[0].gy) == 1 and len(g.P[0].deck) == n0
lo = put(g, 0, 'Zytune'); wa = put(g, 0, 'Vectunia'); g.slay(lo); g.slay(wa)
assert len(g.P[0].deck) == n0 + 1 and [c.d['name'] for c in g.P[0].gy] == ['Vectunia', 'Vectunia']

# 22 Ensnare: weakened Entities cannot attack
g = mk(); t = put(g, 0, 'Timagar'); [put(g, 1, 'Vectunia') for _ in range(3)]; assert g.can_attack(t); r = give(g, 1, 'Ensnare'); fx.cast_rune(g, 1, r); assert not g.can_attack(t)

# 23 Arantiko forces their Entity to attack their own Life Card
g = mk(); put(g, 0, 'Arantiko'); put(g, 1, 'Vectunia'); set_life(g, 1, 'Sparr'); fx.do_ability(g, 0, ('ab', 'arantiko', 0, 0, 'down')); assert len(g.P[1].life) == 3

# 24 Wixalon revives on the opponent's turn with weakened HP
g = mk(); g.P[1].gy = [card(g, 1, 'Wixalon')]; put(g, 0, 'Vectunia')
g.P[1].charged = 9; a = put(g, 0, 'Vectunia'); ch = [o for o in fx.responses(g, 1, 0, [a], ('life', 0)) if o[0] == 'wixalon']; assert ch; fx.do_response(g, 1, 0, ch[0], [a], ('life', 0)); e = g.P[1].field[0]; assert g.weakened(e) and g.hp(e) == 30

# 25 Awakened Entity returns to hand at end of turn with effects negated
g = mk(); give(g, 0, 'Awaken', 'Garganti'); t = put(g, 1, 'Timagar'); [put(g, 0, 'Vectunia') for _ in range(2)]; fx.cast_rune(g, 0, g.P[0].hand[0])
assert inplay(g, t); fx.turn_end(g, 0); assert any(c.d['name'] == 'Garganti' for c in g.P[0].hand)

# 26 Chamber negates the opponent's summoning effects
g = mk(); r = give(g, 0, 'Chamber'); fx.cast_rune(g, 0, r); t = put(g, 0, 'Timagar'); [put(g, 1, 'Vectunia') for _ in range(2)]; g.summon(1, card(g, 1, 'Garganti')); assert inplay(g, t)

# 27 Emorth replaces a shattered Life Card only while it is on the field (not from hand, not as a Life Card)
g = mk(); put(g, 0, 'Vectunia'); em = card(g, 1, 'Emorth'); g.P[1].hand = [em]; set_life(g, 1, 'Sparr'); g.attack(0, (0,), ('life', 0)); assert em in g.P[1].hand and len(g.P[1].life) == 3
g = mk(); put(g, 0, 'Vectunia'); e2 = put(g, 1, 'Emorth'); set_life(g, 1, 'Sparr'); g.attack(0, (0,), ('life', 0)); assert not inplay(g, e2) and len(g.P[1].life) == 4 and any(s.card.d['name'] == 'Emorth' and not s.up for s in g.P[1].life)

# 28 only one Paralysis per turn; it locks one Entity until your next turn
g = mk(); put(g, 1, 'Timagar'); put(g, 1, 'Reek'); give(g, 0, 'Paralysis', 'Paralysis'); assert fx.rune_ok(g, 0, 'Paralysis'); fx.cast_rune(g, 0, g.P[0].hand[0])
assert not fx.rune_ok(g, 0, 'Paralysis') and sum(1 for x in g.P[1].field if x.para) == 1

# 29 Restart: players with more than 4 cards in their deck get 4 new Life Cards, however many they had left (ruling A10)
g = mk(); g.P[1].life = g.P[1].life[:1]; r = give(g, 0, 'Restart'); fx.cast_rune(g, 0, r); assert len(g.P[1].life) == 4 and len(g.P[0].life) == 4
g = mk(); g.P[1].life = g.P[1].life[:2]; g.P[1].deck = g.P[1].deck[:3]; r = give(g, 0, 'Restart'); fx.cast_rune(g, 0, r); assert len(g.P[1].life) == 2

# 30 Watunga switches places with a Beast: the Beast goes to the Graveyard without being slain (no Skru gain, no Regu)
g = mk(); sk = put(g, 0, 'Skru'); b = put(g, 0, 'Timagar'); b.syms.append(card(g, 0, 'Regu')); g.P[0].gy = [card(g, 0, 'Watunga')]
a = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'watunga' and g.P[0].field[x[3]] is b][0]; fx.do_ability(g, 0, a)
assert g.atk(sk) == 220 and [x.name for x in g.P[0].field] == ['Skru', 'Watunga'] and {c.d['name'] for c in g.P[0].gy} == {'Timagar', 'Regu'}

# 31 Barbom attacks several Beasts at once: all battles are compared together (ruling B12)
g = mk(); bb = put(g, 0, 'Barbom'); b1 = put(g, 1, 'Mamalian'); b2 = put(g, 1, 'Groak')
fx.do_ability(g, 0, ('ab', 'barbom', 0, (0, 1))); assert not inplay(g, b1) and inplay(g, b2) and inplay(g, bb)
g = mk(); bb = put(g, 0, 'Barbom'); b1 = put(g, 1, 'Aerothia'); b2 = put(g, 1, 'Mamalian')
fx.do_ability(g, 0, ('ab', 'barbom', 0, (0, 1))); assert not inplay(g, bb) and not inplay(g, b2)        # killed by the first Beast, still hits the second

# 32 Olexius' +100 ATK counts as gaining ATK (Goum draws)
g = mk(); put(g, 0, 'Goum'); put(g, 0, 'Zytune'); g.cur = 0; n = len(g.P[0].hand); g.summon(0, card(g, 0, 'Olexius')); assert len(g.P[0].hand) == n + 1

# 33 you may attack your own Entities (ruling A2): Nykrone slays your Beast and bounces an opposing Entity
g = mk(); g.cur = 0; ny = put(g, 0, 'Nykrone'); b = put(g, 0, 'Mamalian'); t = put(g, 1, 'Reek')
acts = g.strike_actions(0); a = ('attack', (0,), ('own', 1)); assert a in acts; g.do_strike(0, a); assert not inplay(g, b) and not inplay(g, t) and inplay(g, ny)
assert ('attack', (1,), ('own', 0)) not in acts                     # no pointless attacks on your own non-Beast

# 34 a deck needs at least 1 Sparr
import decks
try: decks.parse_decklist('3 Vectunia\n' * 16 + '2 Timagar'); raise AssertionError
except ValueError as ex: assert 'Sparr' in str(ex)

# 35 turn flow: first player draws 2 and skips Strike on turn 1; later turns draw 3, resurge Entities and 1 Sparr, discard to 9
g = Game([['Sparr'] * 25 + ['Vectunia'] * 25] * 2, [Scripted(), Scripted()], seed=3, first=0); g.setup()
h = len(g.P[0].hand); g.turn_count = 1; g.take_turn(0, True); assert len(g.P[0].hand) + g.P[0].charged - 1 == h + 2
P = g.P[1]; e = put(g, 1, 'Vectunia', exerted=True); P.charged = 5; P.exerted = 2; P.hand = [card(g, 1, 'Vectunia') for _ in range(12)]
g.turn_count = 2; g.take_turn(1, False); assert not e.exerted and P.exerted == 1 and len(P.hand) == 9

# 36 revive: exert the Graveyard Cost (no level check), free slot needed; exerted Sparr lower your level
g = mk(); P = g.P[0]; P.charged = 3; P.exerted = 0; P.gy = [card(g, 0, 'Reek')]; assert ('revive', 0) in g.main_actions(0)
g.do_main(0, ('revive', 0)); assert P.exerted == DEFS['Reek']['gy_cost'] and P.level == 3 - DEFS['Reek']['gy_cost'] and g.P[0].field[-1].name == 'Reek'
g = mk(); P = g.P[0]; [put(g, 0, 'Vectunia') for _ in range(4)]; P.gy = [card(g, 0, 'Mamalian')]; assert not any(a[0] == 'revive' for a in g.main_actions(0))

# 37 a Life Card Entity that survives stays face up and can be attacked again
g = mk(); put(g, 0, 'Mamalian'); set_life(g, 1, 'Aerothia'); g.attack(0, (0,), ('life', 0)); assert len(g.P[1].life) == 4 and sum(s.up for s in g.P[1].life) == 1

# 38 Zenneth chooses which Life Card to shatter without seeing face-down cards
g = mk(); put(g, 0, 'Zenneth'); set_life(g, 1, 'Sparr'); g.P[1].life[2].card = card(g, 1, 'Aerothia'); w = put(g, 0, 'Vectunia'); g.cur = 0
g.mod(w, atk=500 - g.atk(w)); assert len(g.P[1].life) == 3 and any(s.card.d['name'] == 'Aerothia' for s in g.P[1].life)

# 39 Grimly revives an opponent's Entity onto THEIR field (takes one of their slots), free, with 0 ATK
g = mk(); gr = put(g, 0, 'Grimly'); [put(g, 1, 'Vectunia') for _ in range(3)]; g.P[1].gy = [card(g, 1, 'Reek')]; lv = g.P[0].level
a = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'grimly'][0]; fx.do_ability(g, 0, a)
r = g.P[1].field[-1]; assert r.name == 'Reek' and r.owner == 1 and g.atk(r) == 0 and gr.exerted and g.P[0].level == lv and len(g.P[0].field) == 1
assert not any(x[1] == 'grimly' for x in fx.abilities(g, 0, 'main'))           # their field is now full

# 40 Ronabeak may hit the same target twice: two hits on one Krona Chip Life Card reveal it
g = mk(); rb = put(g, 0, 'Ronabeak'); set_life(g, 1, 'Sparr'); g.P[1].life = g.P[1].life[:1]; ch = give(g, 1, 'Krona Chip'); fx.cast_rune(g, 1, ch)
a = ('ab', 'ronabeak', 0, ('l', 'down'), ('l', 'down')); assert a in fx.abilities(g, 0, 'strike'); fx.do_ability(g, 0, a); assert g.winner == 0

class Counters(Scripted):
    def counter(s, g, p, when, action, opts, incoming): return opts[0]

# 41 Counter Summons answer any action: Forcefield before Eliminate resolves saves the Entity
g = Game(g.decks, [Scripted(), Counters()], seed=1); g.setup(); g.turn_count = 5; g.cur = 0
for q in (0, 1): g.P[q].hand = []; g.P[q].charged = 9
t = put(g, 1, 'Aerothia'); give(g, 1, 'Forcefield'); r = give(g, 0, 'Eliminate'); fx.cast_rune(g, 0, r); assert inplay(g, t) and t.prot

# 42 ... and Wipeout can answer a mutation
g = Game(g.decks, [Scripted(), Counters()], seed=1); g.setup(); g.turn_count = 5; g.cur = 0
for q in (0, 1): g.P[q].hand = []; g.P[q].charged = 9
e = put(g, 0, 'Vectunia'); give(g, 0, 'Agath'); give(g, 1, 'Wipeout'); g.do_main(0, ('mutate', 0, 0)); fx.counter_window(g, 0, 'main', ('mutate', 0, 0)); assert not e.syms

# 43 Symbiotes can be attached during the Strike Phase too
g = mk(); put(g, 0, 'Vectunia'); give(g, 0, 'Zebel'); a = [x for x in g.strike_actions(0) if x[0] == 'mutate']; assert a; g.do_strike(0, a[0]); assert g.P[0].field[0].syms

# 44 Igli and Goum count each other on either field
g = mk(); g.cur = 0; ig = put(g, 0, 'Igli'); put(g, 1, 'Goum'); g.P[0].gy = [card(g, 0, 'Zebel')]; n = len(g.P[0].hand); g.mod(ig, hp=10)
assert len(g.P[0].hand) == n + 2 and not g.P[0].gy

# 45 Balance tracker: card advantage of a draw effect, a tutor's fetch, and the loop guard on a phase that never ends
import balance, bots as B
g = mk(); g.tr = balance.Tracker(); g.cur = 0; t = give(g, 0, 'Squiblet'); g.P[0].deck.append(card(g, 0, 'Vectunia'))
a = ('summon', len(g.P[0].hand) - 1); tk = g.tr.before(g, 0, a); g.do_main(0, a); g.tr.after(g, 0, a, tk)
a = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'squiblet'][0]; tk = g.tr.before(g, 0, a); fx.do_ability(g, 0, a); g.tr.after(g, 0, a, tk)
pl = g.tr.plays[-1]; (src, where, got), = g.tr.fetched
assert pl[1] == 'Squiblet' and pl[3] == 1 and src == 'Squiblet' and DEFS[got]['level'] == 3 and got in g.tr.seen[0]

class Busy(Scripted):                    # always finds another (pointless) action: the loop guard must stop the phase and record it
    def main(s, g, p, acts): return ('ab', 'noop')
g = Game(g.decks, [Busy(), Busy()], seed=1); g.setup(); _ab = fx.do_ability; _abl = fx.abilities
fx.do_ability = lambda g, p, a: None if a[1] == 'noop' else _ab(g, p, a); fx.abilities = lambda g, p, ph: _abl(g, p, ph) + [('ab', 'noop')]
try: g.turn_count = 1; g.take_turn(0, True); assert g.loops and g.loops[0]['phase'] == 'main'
finally: fx.do_ability = _ab; fx.abilities = _abl

# 46 Stat baseline and tutor reading: Squiblet fetches level 3 Entities, Upgrade Symbiotes; the vanilla fit is sane
st, bl = balance.stat_baseline(); tu = balance.tutors()
assert bl['per_level'] > 0 and tu['Squiblet'][0]['fetches'].startswith('level 3') and 'repeatable' in tu['Squiblet'][0]['flags'] and tu['Upgrade'][0]['source'] == 'deck'
assert ('Aguos', 'Oceaa') in balance.named_synergies() and ('Goum', 'Igli') in balance.named_synergies()

# 47 Learned ratings change what a bot fetches (without saving anything)
saved = dict(B.POWER); B.set_power({'Krolu': 3.0, 'Agath': -3.0}, save=False)
g = mk(); c1, c2 = card(g, 0, 'Agath'), card(g, 0, 'Krolu'); assert B.GreedyBot().pick(g, 0, 'collect', [c1, c2]) is c2
B.set_power(saved, save=False)

# 48 A tiny balance report runs end to end without teaching the saved ratings
R = balance.run_balance('test', 'greedy', seed=3, teach=False, only=['Gogi', 'Igli', 'Reflect'])
assert R['cards'] and R['overall']['games'] > 0 and all('tier' in r and 'power' in r for r in R['cards']) and 'snowball' in R['overall']
assert R['tested'] == 3 and next(r for r in R['cards'] if r['card'] == 'Igli')['deck']['Igli'] == 3

# 49 Loophole the report found: with the original wording two Watungas swap with each other without limit, so the bot attacks
#    again and again in one turn. The new wording ("Once per turn, ...") allows one switch a turn: one fresh attacker at most.
from bots import CarefulBot
WAT_NEW = DEFS['Watunga']['effect']; WAT_OLD = fx.WORDINGS['Watunga'][0]
def wat_attacks(wording):
    DEFS['Watunga']['effect'] = wording
    try:
        g = mk(); g.cur = 0; g.bots = [CarefulBot(), CarefulBot()]; put(g, 0, 'Watunga'); g.P[0].gy = [card(g, 0, 'Watunga')]; attacks = 0
        for _ in range(20):
            a = g.bots[0].strike(g, 0, g.strike_actions(0))
            if a[0] == 'end': break
            g.chip_acc = {}; g.do_strike(0, a); attacks += a[0] == 'attack'
            if g.winner is not None: break
        return attacks
    finally: DEFS['Watunga']['effect'] = WAT_NEW
assert 'per turn' in WAT_NEW.lower() and wat_attacks(WAT_OLD) >= 3 and wat_attacks(WAT_NEW) == 2

import decks as D, sim as S
# 50 Decks built around a card: legal, the card at full copies, its named partner favored; "without" swaps every copy out
import random as _r, builder
from collections import Counter as _C
link = balance.card_links(); assert link['Igli'].get('Goum', 0) >= 3
d = builder.seed_deck(['Igli'], _r.Random(1), link['Igli'])
assert D.legal(d) and d.count('Igli') == 3 and 'Goum' in d
for k in range(30): d = builder.mutate(d, _r.Random(k), link['Igli'], {'Igli'}); assert D.legal(d) and d.count('Igli') == 3
w = builder.without(d, ['Igli'], _r.Random(2))
assert D.legal(w) and 'Igli' not in w and sum(((_C(d) - _C(w)) + (_C(w) - _C(d))).values()) == 6

# 51 Testing chosen cards: one deck built around each, played with and without, plus its best partner
res = balance.test_cards([['Igli']], 'test', 'greedy', seed=2)
assert len(res) == 1 and res[0]['ab']['games'] > 0 and res[0]['deck']['Igli'] == 3 and res[0]['pair'] and 'Goum' in res[0]['pair']['cards']

# 52 Card editor: a new card, a reworded effect and a removed card apply at once everywhere, and undo cleanly
import tempfile, os, cardlib, engine
_old = os.environ.get('IGNARIS_DATA'); os.environ['IGNARIS_DATA'] = tempfile.mkdtemp()
try:
    cardlib.save(dict(name='Testling', set='T1', type='BEAST', rarity='COMMON', level=2, gy_cost=1, seals=1, hp=200, hp_weak=60, atk=150, effect=None))
    assert 'Testling' in DEFS and 'Testling' in D.ALL and any(x['name'] == 'Testling' for x in balance.POOL)
    _, (a, b) = S.build_decks(dict(force_card='Testling'), 5); assert a.count('Testling') == 3 and D.legal(a)
    e = DEFS['Gogi']['effect']; cardlib.save(dict(DEFS['Gogi'], effect=e + ' Draw a card.'), 'Gogi')
    L = {x['card']['name']: x for x in cardlib.library()['cards']}
    assert L['Gogi']['effect'] == 'read' and L['Gogi']['source'] == 'edited' and L['Testling']['source'] == 'new' and L['Testling']['effect'] == 'none'
    cardlib.save(dict(DEFS['Gogi'], effect=e + ' Then juggle the moons.'), 'Gogi')
    assert {x['card']['name']: x for x in cardlib.library()['cards']}['Gogi']['effect'] == 'old' and not DEFS['Gogi']['tfx']
    cardlib.save(dict(name='Testsym', type='SYMBIOTE', rarity='COMMON', effect='Mutated Entity gains 300 ATK.'))
    assert DEFS['Testsym']['sym']['atk'] == 300 and cardlib.library()['cards'] and {x['card']['name']: x for x in cardlib.library()['cards']}['Testsym']['effect'] == 'read'
    cardlib.delete('Reflect'); assert 'Reflect' not in DEFS and 'Reflect' not in D.ALL
    added, upd = cardlib.import_cards('Name,Type,Rarity,Level,GY Cost,Seals,HP,Weak HP,ATK,Effect\nCsvling,Lord,Prime,3,1,1,250,50,220,When summoned, draw 1 card.')
    assert added == ['Csvling'] and {x['card']['name']: x for x in cardlib.library()['cards']}['Csvling']['effect'] == 'missing'
    cardlib.restore('Reflect'); cardlib.restore('Gogi'); assert 'Reflect' in DEFS and DEFS['Gogi']['effect'] == e
    cardlib.reset_all(); assert 'Testling' not in DEFS and 'Testling' not in D.ALL and len(DEFS) == len(engine.BUILTIN) + 1
    try: cardlib.save(dict(name='Bad', type='BEAST', rarity='COMMON', level=2)); raise AssertionError('accepted a card without stats')
    except ValueError: pass
finally:
    if _old is None: os.environ.pop('IGNARIS_DATA', None)
    else: os.environ['IGNARIS_DATA'] = _old
    engine.reload_cards()

# 53 Google Sheet link: an .xlsx export is read tab by tab, near spellings keep their programmed effect, and applying makes the sheet the card list
import sheetsync, io as _io, zipfile as _zf
from xml.sax.saxutils import escape as _x
def _xlsx(tabs):
    b = _io.BytesIO(); z = _zf.ZipFile(b, 'w'); M = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    z.writestr('xl/workbook.xml', f'<workbook xmlns="{M}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' +
               ''.join(f'<sheet name="{_x(t)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, t in enumerate(tabs)) + '</sheets></workbook>')
    z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
               ''.join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(tabs))) + '</Relationships>')
    col = lambda j: chr(65 + j) if j < 26 else 'A' + chr(65 + j - 26)
    for i, rows in enumerate(tabs.values()):
        z.writestr(f'xl/worksheets/sheet{i + 1}.xml', f'<worksheet xmlns="{M}"><sheetData>' + ''.join(f'<row r="{r + 1}">' + ''.join(
            (f'<c r="{col(j)}{r + 1}"><v>{v}</v></c>' if isinstance(v, int) else f'<c r="{col(j)}{r + 1}" t="inlineStr"><is><t>{_x(str(v))}</t></is></c>')
            for j, v in enumerate(row) if v is not None) + '</row>' for r, row in enumerate(rows)) + '</sheetData></worksheet>')
    z.close(); return b.getvalue()
H = ['NAME', 'TYPE', 'RARITY colors', 'LEVEL', 'SUMMON', 'GRAVEYARD COST', 'SEALS', 'HP', 'HP (WEAK)', 'ATK', 'CARD EFFECT']
row = lambda c: [c['name'].upper(), c['type'], c['rarity'], c['level'], c['summon'] or 'N/A', c['gy_cost'], c['seals'], c['hp'], c['hp_weak'], c['atk'], c['effect'] or '[No Effect]']
B = [c for c in engine.BUILTIN if c['name'] not in ('Reflect',)]
rows = [row(c) for c in B]; gi = next(i for i, c in enumerate(B) if c['name'] == 'Gogi'); rows[gi][9] = B[gi]['atk'] + 50
ki = next(i for i, c in enumerate(B) if c['name'] == 'Keligrin'); rows[ki][0] = 'Kelegrin'
rows.append(['Sheetling', 'BEAST', 'COMMON', 2, 'N/A', 1, 1, 210, 40, 160, 'N/A'])
data = _xlsx({'Set#1_ Fierce Mutations': [['Ignaris master list'], H] + [r for r, c in zip(rows, B + [{'set': 'FM'}]) if c['set'] == 'FM'],
              'Expansion#1_ EchoSpawn': [H] + [r for r, c in zip(rows, B) if c['set'] == 'ES'], 'Notes': [['nothing here']]})
_old = os.environ.get('IGNARIS_DATA'); os.environ['IGNARIS_DATA'] = tempfile.mkdtemp()
try:
    cards, probs, al = sheetsync.from_sheet(sheetsync.read_xlsx(data))
    assert not probs and ['Kelegrin', 'Keligrin'] in al and {c['set'] for c in cards} == {'FM', 'ES'}
    p = sheetsync.plan(cards); assert p['added'] == ['Sheetling'] and p['removed'] == ['Reflect'] and [c['name'] for c in p['changed']] == ['Gogi']
    sheetsync.apply(cards); assert 'Sheetling' in DEFS and 'Reflect' not in DEFS and DEFS['Gogi']['atk'] == B[gi]['atk'] + 50 and 'Keligrin' in DEFS
    L = {x['card']['name']: x for x in cardlib.library()['cards']}; assert L['Gogi']['effect'] == 'code' and L['Keligrin']['source'] == 'built-in'
    try: sheetsync.apply(cards[:10]); raise AssertionError('applied a sheet with most cards missing')
    except ValueError: pass
    sheetsync.save_settings(auto=True); assert sheetsync.settings()['auto'] and sheetsync.sheet_id(sheetsync.DEFAULT_URL)
    assert sheetsync.set_code('Expansion#1: EchoSpawn') == 'ES' and cardlib.same_words('Shuffle your deck.', 'shuffle  your deck')
finally:
    if _old is None: os.environ.pop('IGNARIS_DATA', None)
    else: os.environ['IGNARIS_DATA'] = _old
    engine.reload_cards()

# 54 Effects played from their wording: a new card, a reworded programmed card, abilities, always-on bonuses and a Rune
import textfx
_old = os.environ.get('IGNARIS_DATA'); os.environ['IGNARIS_DATA'] = tempfile.mkdtemp()
try:
    new = lambda n, t, eff, **k: cardlib.save(dict(dict(name=n, set='T', type=t, rarity='COMMON', level=2, gy_cost=1, seals=1, hp=300, hp_weak=100, atk=200, effect=eff), **k))
    new('Drawlord', 'LORD', 'When summoned, draw 2 cards.')
    cardlib.save(dict(DEFS['Gogi'], effect='When summoned, draw 1 card.'), 'Gogi')
    new('Boostlord', 'LORD', 'While you control Boostlord, Lords you control gain 100 ATK.')
    new('Sparkbeast', 'BEAST', 'Once per turn, you may exert 1 Sparr card to slay an opponent\'s weakened Entity.')
    new('Growbeast', 'BEAST', 'Growbeast gains 50 ATK for each Beast you control.')
    new('Snipe', 'RUNE', 'Slay an opponent\'s Entity with 200 ATK or less.', summon='NORMAL SUMMON')
    new('Mystery', 'WARRIOR', 'When summoned, juggle the moons.')
    L = {x['card']['name']: x for x in cardlib.library()['cards']}
    assert all(L[n]['effect'] == 'read' for n in ('Drawlord', 'Gogi', 'Boostlord', 'Sparkbeast', 'Growbeast', 'Snipe')), [(n, L[n]['effect_note']) for n in L if L[n]['effect'] == 'missing']
    assert L['Mystery']['effect'] == 'missing' and 'juggle the moons' in L['Mystery']['effect_note']
    g = mk(); g.cur = 0
    for _ in range(10): g.P[0].deck.append(card(g, 0, 'Sparr'))
    n = len(g.P[0].hand); g.summon(0, card(g, 0, 'Drawlord')); assert len(g.P[0].hand) == n + 2
    n = len(g.P[0].hand); sp = sum(c.d['type'] == 'SPARR' for c in g.P[0].hand); g.summon(0, card(g, 0, 'Gogi')); assert len(g.P[0].hand) == n + 1    # Gogi now draws instead of fetching
    g = mk(); g.cur = 0; a = put(g, 0, 'Fowlimar'); b = put(g, 0, 'Boostlord'); assert g.atk(a) == 140 + 100 and g.atk(b) == 300
    g.slay(b); assert g.atk(a) == 140
    g = mk(); g.cur = 0; s1 = put(g, 0, 'Sparkbeast')
    for _ in range(3): put(g, 0, 'Vectunia')
    t = put(g, 1, 'Timagar'); assert g.weakened(t)
    acts = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'text']; assert len(acts) == 1
    lv = g.P[0].level; fx.do_ability(g, 0, acts[0]); assert not inplay(g, t) and g.P[0].level == lv - 1
    assert not [x for x in fx.abilities(g, 0, 'main') if x[1] == 'text']        # once per turn
    g = mk(); a = put(g, 0, 'Growbeast'); put(g, 0, 'Timagar'); assert g.atk(a) == 200 + 100
    g = mk(); g.cur = 0; weak = put(g, 1, 'Domgu'); strong = put(g, 1, 'Reek'); r = give(g, 0, 'Snipe')
    assert ('rune', 0) in g.main_actions(0); g.do_main(0, ('rune', 0)); assert not inplay(g, weak) and inplay(g, strong) and r in g.P[0].gy
    # every effect that can be read, forced to play from its wording, in many full games: no crashes and no lost cards
    import random as _r, bots as B
    saved = {n: d.get('tfx') for n, d in DEFS.items()}; read = 0
    for n, d in DEFS.items():
        if d['type'] in ('BEAST', 'WARRIOR', 'LORD', 'RUNE') and d.get('effect'):
            cl, pr = textfx.parse(d['effect'], n, d['type'])
            if cl and not pr: d['tfx'] = cl; read += 1
    fx.TEXT['any'] = fx.TEXT['static'] = True
    try:
        assert read >= 25
        for k in range(60):
            rng = _r.Random(k); pool = [n for n in DEFS if n != 'Sparr' and DEFS[n]['rarity'] != 'ANCIENT']
            dk = lambda: ['Sparr'] * 20 + [rng.choice(pool) for _ in range(30)]
            g = Game([dk(), dk()], [B.GreedyBot(), B.RandomBot()] if k % 2 else [B.RandomBot(), B.GreedyBot()], seed=k, max_turns=80); g.play(); g.check()
    finally:
        for n, v in saved.items(): DEFS[n]['tfx'] = v
        fx.read_text()
finally:
    if _old is None: os.environ.pop('IGNARIS_DATA', None)
    else: os.environ['IGNARIS_DATA'] = _old
    engine.reload_cards()

# 55 Trying out a new version of a card: tests use it, the saved card (and the sheet) are kept until it is kept or reverted
_old = os.environ.get('IGNARIS_DATA'); os.environ['IGNARIS_DATA'] = tempfile.mkdtemp()
try:
    engine.reload_cards()
    g0 = dict(next(c for c in engine.card_list() if c['name'] == 'Gogi')); orig = g0['effect']; new = 'When summoned, draw 2 cards.'
    cardlib.trial(dict(g0, effect=new))
    assert engine.DEFS['Gogi']['effect'] == new and engine.DEFS['Gogi'].get('tfx'), 'a trial is what tests play'
    x = {y['card']['name']: y for y in cardlib.library()['cards']}['Gogi']
    assert x['trial']['original']['effect'] == orig and x['trial']['fields'] == ['effect'] and cardlib.library()['trials'] == ['Gogi']
    cards = [dict(c) for c in engine.card_list(trials=False)]
    for c in cards:
        if c['name'] == 'Reek': c['atk'] = 999
    assert 'Gogi' not in [c['name'] for c in sheetsync.plan(cards)['changed']], 'a trial is not a difference from the sheet'
    sheetsync.apply(cards); assert engine.DEFS['Reek']['atk'] == 999 and engine.DEFS['Gogi']['effect'] == new, 'a sheet update keeps the trial'
    cardlib.revert('Gogi'); assert engine.DEFS['Gogi']['effect'] == orig and not engine.read_trials()
    cardlib.trial(dict(g0, effect=new)); k = cardlib.keep('Gogi')
    assert k['effect'] == new and not engine.read_trials() and engine.read_edits()['cards']['Gogi']['effect'] == new
    cardlib.trial(dict(k)); assert not engine.read_trials(), 'the saved version is nothing to try'
    cardlib.trial(dict(k, atk=1)); cardlib.save(dict(k, atk=5), 'Gogi'); assert not engine.read_trials() and engine.DEFS['Gogi']['atk'] == 5
    try: cardlib.trial(dict(k, name='Nobody')); raise AssertionError('a new card cannot be tried out')
    except ValueError: pass
finally:
    if _old is None: os.environ.pop('IGNARIS_DATA', None)
    else: os.environ['IGNARIS_DATA'] = _old
    engine.reload_cards()

# 56 Watunga, reworded: "Once per turn, if Watunga is in your Graveyard, it may switch places with a Beast you control."
#    Both wordings are programmed: the card's current wording picks the rules, so trying the new one and reverting both play right.
import cardlib as _cl
for w in (WAT_NEW, WAT_OLD):
    assert _cl.effect_status(dict(DEFS['Watunga'], effect=w))[0] == 'code'
assert _cl.effect_status(dict(DEFS['Watunga'], effect='Watunga gains 100 ATK.'))[0] != 'code'
def wat_switches(wording, turns=1):
    DEFS['Watunga']['effect'] = wording
    try:
        g = mk(); g.cur = 0; put(g, 0, 'Timagar'); put(g, 0, 'Igli'); g.P[0].gy = [card(g, 0, 'Watunga'), card(g, 0, 'Watunga')]; n = 0
        for t in range(turns):
            for _ in range(3):
                a = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'watunga' and g.P[0].field[x[3]].name != 'Watunga']
                if not a: break
                fx.do_ability(g, 0, a[0]); n += 1
            g.turn_count += 1
        return n
    finally: DEFS['Watunga']['effect'] = WAT_NEW
assert wat_switches(WAT_NEW) == 1 and wat_switches(WAT_NEW, turns=2) == 2 and wat_switches(WAT_OLD) == 2
fx.read_text(); assert DEFS['Watunga']['tfx'] is None                  # the built-in wording plays from code, not from the wording reader

# 57 Wendimort, reworded: "Once per turn, you may reveal one of your Life Cards. If it is a Rune card, you may draw it and replace
#    that Life Card with a charged Sparr card." The Rune is drawn, a charged Sparr (an exerted one first) becomes that Life Card in
#    the same place; a non-Rune stays put; once per turn; no charged Sparr, no draw. The original wording still plays as before.
#    (This wording is now an earlier one: see 63 for the built-in "unexerted charged Sparr" wording.)
WEN_NEW = DEFS['Wendimort']['effect']; WEN_OLD = fx.WORDINGS['Wendimort'][0]; WEN_MID = fx.WORDINGS['Wendimort'][1]
assert 'unexerted charged sparr' in WEN_NEW.lower() and 'top card of your deck' in WEN_OLD
assert 'charged sparr' in WEN_MID.lower() and 'unexerted' not in WEN_MID.lower()
for w in (WEN_NEW, WEN_MID, WEN_OLD): assert _cl.effect_status(dict(DEFS['Wendimort'], effect=w))[0] == 'code'
fx.read_text(); assert DEFS['Wendimort']['tfx'] is None
def wen(g):
    a = [x for x in fx.abilities(g, 0, 'main') if x[1] == 'wendimort']; return a and fx.do_ability(g, 0, a[0]) is None and bool(a)
DEFS['Wendimort']['effect'] = WEN_MID
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); g.P[0].exerted = 2; L = list(g.P[0].life); deck = len(g.P[0].deck)
assert wen(g)
i = next(k for k, sl in enumerate(g.P[0].life) if sl not in L)
assert [c.d['name'] for c in g.P[0].hand] == ['Raid'] and g.P[0].life[i].card.d['type'] == 'SPARR' and len(g.P[0].life) == len(L)
assert g.P[0].charged == 8 and g.P[0].exerted == 1 and len(g.P[0].deck) == deck              # an exerted Sparr went: level unchanged
assert not wen(g)                                                                              # once per turn
g.turn_count += 1; set_life(g, 0, 'Raid'); assert wen(g) and len(g.P[0].hand) == 2                   # again next turn
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Timagar'); assert wen(g) and not g.P[0].hand and g.P[0].charged == 9   # not a Rune
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); g.P[0].charged = 0; assert wen(g) and not g.P[0].hand            # no charged Sparr
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); g.P[0].charged = 3; assert not fx.wendimort_yes(g, 0)            # bots keep early levels
g.P[0].exerted = 1; assert fx.wendimort_yes(g, 0)
DEFS['Wendimort']['effect'] = WEN_OLD
try:
    g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); deck = len(g.P[0].deck); assert wen(g)
    assert [c.d['name'] for c in g.P[0].hand] == ['Raid'] and g.P[0].charged == 9 and len(g.P[0].deck) == deck - 1   # top of the deck replaces it
finally: DEFS['Wendimort']['effect'] = WEN_NEW
# a Sparr Life Card that is shattered goes to the hand and is charged again
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); wen(g); sp = next(sl for sl in g.P[0].life if sl.card.d['type'] == 'SPARR')
g.shatter(0, sp); g.charge(0); assert g.P[0].charged == 9

# 58 Vorlakk, reworded: "Once per turn, you may weaken one of your Entities. If you do, its weakened HP matches the weakened HP of
#    an opponent's Entity of your choice until end of turn." Weakened now, with their printed weakened HP; both end with the turn.
#    The original wording (a forced attack) still plays as before.
VOR_NEW = DEFS['Vorlakk']['effect']; VOR_OLD = fx.WORDINGS['Vorlakk'][0]
ARA_NEW = DEFS['Arantiko']['effect']; ARA_OLD = fx.WORDINGS['Arantiko'][0]
for n, ws in (('Vorlakk', (VOR_NEW, VOR_OLD)), ('Arantiko', (ARA_NEW, ARA_OLD))):
    for w in ws: assert _cl.effect_status(dict(DEFS[n], effect=w))[0] == 'code', (n, w)
fx.read_text(); assert DEFS['Vorlakk']['tfx'] is None and DEFS['Arantiko']['tfx'] is None
g = mk(); put(g, 0, 'Vorlakk'); m = put(g, 0, 'Timagar'); x = put(g, 1, 'Khog'); hp0 = g.hp(m)
for ph in ('main', 'strike'): assert any(a[1] == 'vorlakk' for a in fx.abilities(g, 0, ph))      # any time on your turn
assert not g.weakened(m) and hp0 == 440
fx.do_ability(g, 0, ('ab', 'vorlakk', 0, 0, 1)); assert g.weakened(m) and g.hp(m) == 230 and not x.exerted
assert not any(a[1] == 'vorlakk' for a in fx.abilities(g, 0, 'strike'))                          # once per turn
fx.turn_end(g, 0); assert not g.weakened(m) and g.hp(m) == 440                                   # until end of turn
g = mk(); put(g, 0, 'Vorlakk'); m = put(g, 0, 'Khog'); put(g, 1, 'Vectunia'); fx.do_ability(g, 0, ('ab', 'vorlakk', 0, 0, 1))
assert g.hp(m) == 0 and g.weakened(m)                                                            # matches, even when lower (0 HP)
from bots import CarefulBot as _CB
g = mk(); put(g, 0, 'Vorlakk'); put(g, 0, 'Timagar'); put(g, 1, 'Vectunia'); acts = [a for a in fx.abilities(g, 0, 'strike') if a[1] == 'vorlakk']
assert acts and all(r[0] <= 0 for r in _CB().strike_scores(g, 0, acts))                                     # bots never copy a lower weakened HP
DEFS['Vorlakk']['effect'] = VOR_OLD
try:
    g = mk(); put(g, 0, 'Vorlakk'); put(g, 0, 'Timagar'); x = put(g, 1, 'Khog')
    assert not any(a[1] == 'vorlakk' for a in fx.abilities(g, 0, 'main'))
    a = [a for a in fx.abilities(g, 0, 'strike') if a[1] == 'vorlakk'][0]; fx.do_ability(g, 0, a); assert x.exerted   # forced to attack
finally: DEFS['Vorlakk']['effect'] = VOR_NEW

# 59 Arantiko, reworded: "... force an opponent's Entity to attack one of their own Life Cards if they have no defending Entities."
#    Only when no other of their Entities could defend (the one forced to attack does not count); the original wording has no condition.
def ara(g): return [a for a in fx.abilities(g, 0, 'strike') if a[1] == 'arantiko']
g = mk(); put(g, 0, 'Arantiko'); put(g, 1, 'Vectunia'); d = put(g, 1, 'Khog'); set_life(g, 1, 'Sparr')
assert not ara(g)                                                                                # Khog and Vectunia can each defend
d.exerted = True; a = ara(g); assert a and all(g.P[1].field[x[3]].name == 'Vectunia' for x in a)
fx.do_ability(g, 0, a[0]); assert len(g.P[1].life) == 3 and g.P[0].field[0].exerted
g = mk(); put(g, 0, 'Arantiko'); put(g, 1, 'Vectunia'); set_life(g, 1, 'Sparr'); assert ara(g)   # a lone Entity can be forced
DEFS['Arantiko']['effect'] = ARA_OLD
try:
    g = mk(); put(g, 0, 'Arantiko'); put(g, 1, 'Vectunia'); put(g, 1, 'Khog'); set_life(g, 1, 'Sparr'); assert ara(g)
finally: DEFS['Arantiko']['effect'] = ARA_NEW

# 60 Effects programmed on this PC (custom.py): files in <data>/effects play their card while WORDING matches its effect. Self events,
#    abilities (with the bots' default worth), always-on stats, Runes, engine patches (undone on reload), bad files and errors caught.
import os as _os, json as _json, tempfile as _tf, engine as _engine, custom as _cx, copy as _copy
_tmp = _tf.mkdtemp(); _os.makedirs(_os.path.join(_tmp, 'effects')); _old_data = _os.environ.get('IGNARIS_DATA')
_B = {c['name']: c for c in _engine.BUILTIN}
_W = dict(Reek="When Reek is summoned, an opponent's Entity loses 100 HP.", Crocalops='Once per turn, Crocalops may gain 70 ATK.',
          Khog='Your Beasts gain 25 ATK.', Raid="Shuffle a card from your opponent's hand into their deck.",
          Timagar='Your Entities cannot be weakened.', Ogrim='Ogrim does something.', Bizak='Bizak breaks.')
_json.dump({'cards': {n: dict(_B[n], effect=w) for n, w in _W.items()}, 'removed': []}, open(_os.path.join(_tmp, 'card_edits.json'), 'w'))
_F = {
 'reek.py': f"CARD = 'Reek'\nWORDING = {_W['Reek']!r}\ndef summoned(g, p, e, how):\n    O = g.P[1 - p]\n    if O.field: g.mod(O.field[0], hp=-100); g.ev('  Reek hits')\n",
 'crocalops.py': f"CARD = 'Crocalops'\nWORDING = {_W['Crocalops']!r}\ndef abilities(g, p, e, phase):\n    return [] if e.used.get('a') == g.turn_count else [(phase, 1)]\ndef use(g, p, e, ch):\n    e.used['a'] = g.turn_count; g.mod(e, atk=70)\n",
 'khog.py': f"CARD = 'Khog'\nWORDING = {_W['Khog']!r}\ndef atk_bonus(g, p, e, x): return 25 if x.ctrl == p and x.type == 'BEAST' else 0\n",
 'raid.py': f"CARD = 'Raid'\nWORDING = {_W['Raid']!r}\ndef can_cast(g, p, card): return bool(g.P[1 - p].hand)\ndef cast(g, p, card):\n    O = g.P[1 - p]; c = O.hand.pop(0); O.deck.append(c)\n",
 'timagar.py': f"import engine\nCARD = 'Timagar'\nWORDING = {_W['Timagar']!r}\ndef setup(api):\n    api.patch(engine.Game, 'weakened', lambda orig, g, e: False if any(x.d['name'] == 'Timagar' and x.ctrl == e.ctrl for x in g.P[e.ctrl].field) else orig(g, e))\n",
 'ogrim.py': "CARD = 'Ogrim'\nWORDING = 'Some other wording.'\ndef summoned(g, p, e, how): raise RuntimeError\n",
 'bizak.py': f"CARD = 'Bizak'\nWORDING = {_W['Bizak']!r}\ndef summoned(g, p, e, how): raise RuntimeError('boom')\n",
 'broken.py': "CARD = 'Arichi'\nWORDING = 'x'\ndef oops(:\n",
}
for _n, _t in _F.items(): open(_os.path.join(_tmp, 'effects', _n), 'w').write(_t)
_os.environ['IGNARIS_DATA'] = _tmp; _engine.reload_cards()
try:
    assert {n for n in _W if DEFS[n].get('cfx')} == {'Reek', 'Crocalops', 'Khog', 'Raid', 'Timagar', 'Bizak'}, [n for n in _W if DEFS[n].get('cfx')]
    assert _cx.FILES['broken.py']['error'] and not DEFS['Ogrim'].get('cfx')                     # bad file reported; other wording not used
    assert _cl.effect_status(DEFS['Reek'])[0] == 'custom' and 'Claude' in _cl.effect_status(DEFS['Reek'])[1]
    assert 'another wording' in _cl.effect_status(DEFS['Ogrim'])[1]
    g = mk(); x = put(g, 1, 'Vectunia'); h0 = g.hp(x); g.summon(0, card(g, 0, 'Reek')); assert g.hp(x) == h0 - 100        # self event
    g = mk(); e = put(g, 0, 'Crocalops'); a0 = g.atk(e); acts = [a for a in fx.abilities(g, 0, 'main') if a[1] == 'custom']
    assert acts == [('ab', 'custom', 0, ('main', 1))]; assert _CB().ab_score(g, 0, acts[0]) > 0                 # the bot sees it is good
    g.do_main(0, acts[0]); assert g.atk(e) == a0 + 70 and not [a for a in fx.abilities(g, 0, 'main') if a[1] == 'custom']
    _war = next(n for n, d in DEFS.items() if d['type'] == 'WARRIOR' and not d.get('has_effect'))
    g = mk(); b = put(g, 0, 'Timagar'); w = put(g, 0, _war); o = put(g, 1, 'Timagar'); a1, a2, a3 = g.atk(b), g.atk(w), g.atk(o); put(g, 0, 'Khog')
    assert (g.atk(b), g.atk(w), g.atk(o)) == (a1 + 25, a2, a3)                                                # always-on: your Beasts only
    g = mk(); r = give(g, 0, 'Raid'); assert not fx.rune_ok(g, 0, 'Raid'); give(g, 1, 'Khog'); assert fx.rune_ok(g, 0, 'Raid')
    fx.cast_rune(g, 0, r); assert not g.P[1].hand and r in g.P[0].gy
    g = mk(); t = put(g, 0, 'Timagar')
    for _ in range(3): put(g, 1, 'Vectunia')
    assert not g.weakened(t) and g.hp(t) == 440                                                             # patched rule
    g = mk(); g.summon(0, card(g, 0, 'Bizak')); assert _cx.ERRORS['Bizak']['count'] == 1 and 'boom' in _cx.ERRORS['Bizak']['last']
    g = mk(); put(g, 0, 'Crocalops'); _copy.deepcopy(g)                                                    # bots can copy the game
    import decks as _dk, random as _rd
    for sd in range(6):
        rg = _rd.Random(sd); d0 = _dk.random_deck(rg, runes=6)
        for n in ('Reek', 'Crocalops', 'Khog', 'Raid'): d0 = _dk.force_card(d0, n, rg)
        Game([d0, d0], [_CB(), RandomBot()], seed=sd).play()
finally:
    if _old_data is None: _os.environ.pop('IGNARIS_DATA', None)
    else: _os.environ['IGNARIS_DATA'] = _old_data
    _engine.reload_cards()
assert not any(d.get('cfx') for d in DEFS.values()) and not _cx.PATCHES
g = mk(); t = put(g, 0, 'Timagar')
for _ in range(3): put(g, 1, 'Vectunia')
assert g.weakened(t)                                                                                       # the patch is undone

# 61 Amalgamation combines any number of Symbiotes: 4 in hand make a 400 ATK / 400 HP Entity with no type that leaves at end of turn
g = mk(); g.P[0].hand = [card(g, 0, n) for n in ('Exox', 'Zebel', 'Greeg', 'Mog')]; a = give(g, 0, 'Amalgamation'); fx.cast_rune(g, 0, a)
e = [x for x in g.P[0].field if x.tok][0]; assert g.atk(e) == 400 and g.hp(e) == 400 and e.type is None and not any(c.d['type'] == 'SYMBIOTE' for c in g.P[0].hand)
fx.turn_end(g, 0); assert not g.P[0].field

# 62 The reviewed wordings keep each card's programmed effect, and the reworded Weakness Reduction Symbiotes still give their HP
B = {c['name']: c for c in fx.BUILTIN}
for n, w in fx.REVIEWED.items(): assert fx.programmed(n, w, B[n]), n
assert engine.parse_symbiote('While weakened, the mutated Entity has 300 more HP.')['armor'] == 300
assert engine.parse_symbiote('Mutated Entity takes 300 less ATK when weakened.')['armor'] == 300

# 63 The reworded built-in cards (Dec 2026)
# Wendimort: "...If it is a Rune card, you may draw it and replace that Life Card with an unexerted charged Sparr card."
#   The Sparr must be an unexerted one, so drawing the Rune costs 1 Sparr Level this turn; with no unexerted Sparr, nothing happens.
assert DEFS['Wendimort']['effect'] == WEN_NEW and fx.wendimort_unexerted(DEFS['Wendimort'])
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); g.P[0].exerted = 2; L = list(g.P[0].life); deck = len(g.P[0].deck)
assert g.P[0].level == 7 and wen(g)
i = next(k for k, sl in enumerate(g.P[0].life) if sl not in L)
assert [c.d['name'] for c in g.P[0].hand] == ['Raid'] and g.P[0].life[i].card.d['type'] == 'SPARR' and len(g.P[0].life) == len(L)
assert g.P[0].charged == 8 and g.P[0].exerted == 2 and g.P[0].level == 6 and len(g.P[0].deck) == deck   # an unexerted Sparr went
assert not wen(g)                                                                                          # once per turn
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); g.P[0].charged = 4; g.P[0].exerted = 4
assert wen(g) and not g.P[0].hand and g.P[0].charged == 4 and all(sl.card.d['type'] == 'RUNE' for sl in g.P[0].life)   # all exerted: no draw
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Timagar'); assert wen(g) and not g.P[0].hand and g.P[0].charged == 9   # not a Rune
g = mk(); put(g, 0, 'Wendimort'); g.P[0].charged = 5; g.P[0].exerted = 1; assert fx.wendimort_yes(g, 0)   # level 4 -> 3: worth it
g.P[0].exerted = 2; assert not fx.wendimort_yes(g, 0)            # level 3 -> 2: bots keep their level (an exerted Sparr no longer helps)
g.P[0].exerted = 0; g.P[0].hand = [card(g, 0, 'Emorth')]; assert not fx.wendimort_yes(g, 0)   # a level 9 Entity in hand: keep the level
g = mk(); put(g, 0, 'Wendimort'); set_life(g, 0, 'Timagar'); g.P[0].life[2].card = card(g, 0, 'Raid'); g.P[0].life[2].up = True
assert wen(g) and [c.d['name'] for c in g.P[0].hand] == ['Raid']                       # picks a Rune Life Card that is already face up
# Ruling: once per turn resets when Wendimort leaves the field and comes back (here: Watunga switches it out, then it is revived)
g = mk(); P = g.P[0]; put(g, 0, 'Wendimort'); set_life(g, 0, 'Raid'); P.exerted = 0; P.gy.append(card(g, 0, 'Watunga'))
assert wen(g) and not wen(g)
fx.do_ability(g, 0, [x for x in fx.abilities(g, 0, 'main') if x[1] == 'watunga'][0]); assert [c.d['name'] for c in P.gy] == ['Wendimort']
g.revive(0, P.gy[0]); set_life(g, 0, 'Raid'); assert P.level == 4 and wen(g) and len(P.hand) == 2 and P.level == 3   # paid: 4 + 1 + 1 Sparr Level
# Paralysis: "Once per turn, choose an Entity. It cannot attack until your next turn. Discard Paralysis then."
assert 'discard paralysis then' in DEFS['Paralysis']['effect'].lower() and _cl.effect_status(DEFS['Paralysis'])[0] == 'code'
g = mk(); x = put(g, 1, 'Timagar'); y = put(g, 1, 'Reek'); give(g, 0, 'Paralysis', 'Paralysis'); assert fx.rune_ok(g, 0, 'Paralysis')
fx.cast_rune(g, 0, g.P[0].hand[0]); assert not fx.rune_ok(g, 0, 'Paralysis')                    # once per turn
assert sum(1 for e in (x, y) if e.para) == 1 and not all(g.can_attack(e) for e in (x, y))
assert any(r['card'].d['name'] == 'Paralysis' for r in g.P[0].runes)                            # stays in play until your next turn
# Reflect: "When one of your Entities is attacked, redirect the attack onto another of your opponent's Entities, or one of their
#   Life Cards if they have no defending Entities."
assert DEFS['Reflect']['effect'].startswith('When one of your Entities is attacked') and _cl.effect_status(DEFS['Reflect'])[0] == 'code'
g = mk(); a = put(g, 0, 'Vectunia'); other = put(g, 0, 'Reek'); d = put(g, 1, 'Timagar'); give(g, 1, 'Reflect'); g.attack(0, (0,), ('ent', 0))
assert inplay(g, d) and not inplay(g, other) and any(c.d['name'] == 'Reflect' for c in g.P[1].gy)   # onto another of their Entities
g = mk(); a = put(g, 0, 'Vectunia'); d = put(g, 1, 'Timagar'); give(g, 1, 'Reflect'); n = len(g.P[0].life); m = len(g.P[1].life)
g.attack(0, (0,), ('ent', 0)); assert inplay(g, d) and len(g.P[0].life) == n - 1 and len(g.P[1].life) == m   # no other: their own Life Card
assert any(c.d['name'] == 'Reflect' for c in g.P[1].gy)
fx.read_text(); assert all(DEFS[n]['tfx'] is None for n in ('Wendimort', 'Paralysis', 'Reflect'))   # all three play from the code

# 64 Watunga and Groak, reworded so their limit is per card name, as the playtester plays it:
#    "...You can switch only one Watunga per turn." / "...You can revive only one Groak this way per turn."
assert 'only one watunga per turn' in DEFS['Watunga']['effect'].lower() and 'only one groak this way per turn' in DEFS['Groak']['effect'].lower()
for n in ('Watunga', 'Groak'):
    for w in [DEFS[n]['effect']] + fx.WORDINGS[n]: assert _cl.effect_status(dict(DEFS[n], effect=w))[0] == 'code', (n, w)
assert wat_switches(DEFS['Watunga']['effect']) == 1 and wat_switches(DEFS['Watunga']['effect'], turns=2) == 2   # two Watungas: one switch a turn
g = mk(); P = g.P[0]; P.exerted = 0; me = put(g, 0, 'Timagar'); g1 = put(g, 0, 'Groak'); g2 = put(g, 0, 'Groak')
g.slay(g1, by=[me]); assert [e.name for e in P.field].count('Groak') == 2 and P.level == 9 - DEFS['Groak']['gy_cost']   # revived
g.slay(g2, by=[me]); assert [e.name for e in P.field].count('Groak') == 1 and [c.d['name'] for c in P.gy] == ['Groak']  # not a second one
r = next(e for e in P.field if e.name == 'Groak'); g.slay(r, by=[me]); assert not [e for e in P.field if e.name == 'Groak']  # nor the same one again
g.turn_count += 1; g3 = put(g, 0, 'Groak'); g.slay(g3, by=[me]); assert any(e.name == 'Groak' for e in P.field)           # next turn: again
fx.read_text(); assert DEFS['Watunga']['tfx'] is None and DEFS['Groak']['tfx'] is None

# 65 A person at the table (the Ignaris Digital client): charging Sparr is optional, and the choices the rules give the player are
#    theirs (bots keep the engine's own choices, so their games are unchanged).
class Person(Scripted):
    interactive = True; manual_charge = True
    def __init__(s, picks=None): s.picks = list(picks or []); s.asked = []
    def pick(s, g, p, kind, options, key=None):
        s.asked.append(kind); f = s.picks.pop(0) if s.picks else None
        return f(options) if f else options[-1]
g = mk(); me = Person(); g.bots[0] = me; P = g.P[0]; P.hand = []; give(g, 0, 'Sparr', 'Timagar', 'Sparr'); c0 = P.charged
g.charge(0); assert P.charged == c0 and sum(c.d['type'] == 'SPARR' for c in P.hand) == 2          # not charged by itself
acts = g.main_actions(0); ch = [a for a in acts if a[0] == 'charge']; assert len(ch) == 1          # one charge action (Sparr are alike)
g.do_main(0, ch[0]); assert P.charged == c0 + 1 and sum(c.d['type'] == 'SPARR' for c in P.hand) == 1
assert not [a for a in g.main_actions(1) if a[0] == 'charge']                                          # a bot never sees it
# a face-down Life Card attack: the attacker picks which one
g = mk(); me = Person([lambda o: o[2]]); g.bots[0] = me; a = put(g, 0, 'Timagar'); V = g.P[1]; set_life(g, 1, 'Sparr')
want = V.life[2]; g.attack(0, (0,), ('life', 'down')); assert want.up and 'life_down' in me.asked and all(not s.up for s in V.life if s is not want)
# Flick and Swap: the responding player picks
g = mk(); me = Person([lambda o: next(x for x in o if x.name == 'Arichi')]); g.bots[1] = me
x = put(g, 0, 'Timagar'); y = put(g, 0, 'Arichi'); d = put(g, 1, 'Bizak'); give(g, 1, 'Flick')
fx.do_response(g, 1, 0, ('flick', 0), [x, y], ('ent', d)); assert inplay(g, x) and not inplay(g, y) and 'flick' in me.asked
g = mk(); me = Person([lambda o: next(c for c in o if c.d['name'] == 'Arichi')]); g.bots[1] = me
x = put(g, 0, 'Timagar'); d = put(g, 1, 'Bizak'); give(g, 1, 'Swap', 'Ogrim', 'Arichi')
r = fx.do_response(g, 1, 0, ('swap', 0), [x], ('ent', d)); assert r[1][1].name == 'Arichi' and 'swap_in' in me.asked
# Reflect: the player who redirects picks the Entity, or which face-down Life Card
g = mk(); me = Person([lambda o: next(e for e in o if getattr(e, 'name', '') == 'Arichi')]); g.bots[1] = me
x = put(g, 0, 'Timagar'); o1 = put(g, 0, 'Reek'); o2 = put(g, 0, 'Arichi'); d = put(g, 1, 'Bizak'); give(g, 1, 'Reflect')
r = fx.do_response(g, 1, 0, ('reflect', 0), [x], ('ent', d)); assert r[1] == ('ent', o2)
g = mk(); me = Person([lambda o: o[1]]); g.bots[1] = me; x = put(g, 0, 'Timagar'); d = put(g, 1, 'Bizak'); give(g, 1, 'Reflect')
r = fx.do_response(g, 1, 0, ('reflect', 0), [x], ('ent', d)); assert r[1] == ('life', 0, 1)
# Vertunos and Wendimort: the player picks the Life Card
g = mk(); me = Person([lambda o: True, lambda o: o[3]]); g.bots[0] = me; give(g, 1, 'Ogrim'); V = g.P[1]; tgt = V.life[3]
fx.s_vertunos(g, 0, put(g, 0, 'Vertunos')); assert tgt.card.d['name'] == 'Ogrim' and 'vert_life' in me.asked
g = mk(); me = Person([lambda o: o[1], lambda o: True]); g.bots[0] = me; P = g.P[0]; set_life(g, 0, 'Sparr'); P.life[1].card = card(g, 0, 'Flick')
e = put(g, 0, 'Wendimort'); fx.do_ability(g, 0, ('ab', 'wendimort', P.field.index(e))); assert 'wendimort_reveal' in me.asked
assert any(c.d['name'] == 'Flick' for c in P.hand)
# a full game with a person on each seat (always the last option) still keeps every card accounted for
for sd in range(3):
    import decks, random
    r = random.Random(sd); dk = [decks.random_deck(r, sparr=15, runes=6, symbiotes=6) for _ in (0, 1)]
    g = Game(dk, [Person(), Person()], seed=sd); g.max_turns = 60; g.play(); g.check()

print('all rule checks passed (65 checks)')
