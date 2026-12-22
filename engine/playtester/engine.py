"""Ignaris rules engine v2: core rules, combat, Life Cards. Card effects live in fx.py."""
import json, random, re
from itertools import combinations
import assets

ENTITY = ('BEAST', 'WARRIOR', 'LORD')
WEAK_TO = {'BEAST': 'WARRIOR', 'WARRIOR': 'LORD', 'LORD': 'BEAST'}
MAX_FIELD, HAND_LIMIT, MAX_SYM, LIFE_CARDS = 4, 9, 3, 4
SYM_LIMIT = {'COMMON': 99, 'PRIME': 2, 'GOLDEN': 1}
ANCIENT_LOOP = {'Emorth': 'Clovis', 'Clovis': 'Ignar', 'Ignar': 'Emorth'}


def parse_symbiote(text):
    s = {'atk': 0, 'hp': 0, 'armor': 0, 'stay': 0, 'seals': {}}
    m = re.search(r'Add (\d+) (Beast|Warrior|Lord) Phantom Seal', text)
    if m: s['seals'][m.group(2).upper()] = int(m.group(1))
    for k, pat in (('atk', r'gains (\d+) ATK'), ('hp', r'gains (\d+) HP'), ('armor', r'takes (\d+) less ATK when weakened'),
                   ('stay', r'stays on the field with (\d+) HP')):
        m = re.search(pat, text)
        if m: s[k] = int(m.group(1))
    m = re.search(r'[Ww]hile weakened, the mutated Entity has (\d+) more HP', text)        # the reviewed wording of the same bonus
    if m: s['armor'] = int(m.group(1))
    return s


EDITS_FILE = 'card_edits.json'          # the card editor's changes, kept beside the app's other saved data
BUILTIN = json.loads(assets.CARDS_JSON)  # the card list built into this version of the app


def edits_path():
    """Where the card editor saves. Only used when the app has a data folder (the desktop app and server set one)."""
    import os
    d = os.environ.get('IGNARIS_DATA')
    return os.path.join(d, EDITS_FILE) if d else None


def read_edits():
    """{'cards': {name: card}, 'removed': [names]}: cards added or changed in the editor, and built-in cards taken out."""
    import os
    f = edits_path()
    try:
        if f and os.path.exists(f):
            e = json.load(open(f, encoding='utf-8'))
            return dict(cards=dict(e.get('cards') or {}), removed=list(e.get('removed') or []))
    except (OSError, ValueError) as ex: print('card edits not loaded:', repr(ex))
    return dict(cards={}, removed=[])


TRIALS_FILE = 'card_trials.json'        # versions of cards being tried out in tests: not saved to the cards (or the sheet) yet


def trials_path():
    import os
    d = os.environ.get('IGNARIS_DATA')
    return os.path.join(d, TRIALS_FILE) if d else None


def read_trials():
    """{name: card}: the version of each card being tried out, used by every test instead of the saved one."""
    import os
    f = trials_path()
    try:
        if f and os.path.exists(f): return dict(json.load(open(f, encoding='utf-8')).get('cards') or {})
    except (OSError, ValueError) as ex: print('card trials not loaded:', repr(ex))
    return {}


def card_list(edits=None, trials=True):
    """The cards in play: the built-in list with the editor's changes on top, and the versions being tried out on top of that."""
    e = read_edits() if edits is None else edits
    out = {c['name']: dict(c) for c in BUILTIN if c['name'] not in e['removed']}
    for n, c in e['cards'].items(): out[n] = dict(c)
    if trials:
        for n, c in read_trials().items():
            if n in out: out[n] = dict(c, name=n)
    return list(out.values())


def load_cards(cards=None):
    defs = {}
    for c in (card_list() if cards is None else cards):
        c = dict(c)
        if c['type'] == 'SYMBIOTE': c['sym'] = parse_symbiote(c['effect'] or '')
        c['has_effect'] = bool(c['effect']) and c['effect'] != '[No Effect]'
        defs[c['name']] = c
    defs['Sparr'] = dict(name='Sparr', set='-', type='SPARR', rarity='COMMON', level=None, summon=None, gy_cost=None, seals=None,
                         hp=None, hp_weak=None, atk=None, effect=None, has_effect=False)
    return defs


DEFS = load_cards()
ON_RELOAD = []                           # other modules register here to rebuild their card tables


def reload_cards():
    """Apply saved card edits without restarting: DEFS is updated in place, then every registered table is rebuilt."""
    new = load_cards(); DEFS.clear(); DEFS.update(new)
    for f in ON_RELOAD: f()
TOKEN = dict(name='Token', set='-', type=None, rarity='COMMON', level=0, summon=None, gy_cost=0, seals=0, hp=0, hp_weak=0, atk=0,
             effect=None, has_effect=False)


class Card:
    __slots__ = ('d', 'uid', 'owner')
    def __init__(s, d, uid, owner): s.d = d; s.uid = uid; s.owner = owner


class Ent:
    def __init__(s, card, owner, turn=0, cdef=None):
        s.card = card; s.cdef = cdef; s.owner = owner; s.ctrl = owner; s.turn = turn
        s.exerted = False; s.syms = []; s.atk_b = 0; s.hp_b = 0; s.t_atk = 0; s.t_hp = 0; s.pen = 0
        s.otype = None; s.otype_temp = False; s.neg = None; s.mount = None; s.awake = False
        s.para = None; s.blind = None; s.fw = None; s.whp = None; s.prot = None; s.ov = None; s.swap = None
        s.amult = 1; s.atk0 = False; s.noslot = False; s.tok = False; s.used = {}; s.attacked = False
        s.steal = None; s.fxn = None; s.partner = None; s.mounted_on = None; s.tcards = []
    @property
    def d(s): return s.cdef or s.card.d
    @property
    def type(s): return s.otype or s.d['type']
    @property
    def name(s):
        """Who this Entity is for the rules: a card played from its wording (textfx) gets a '#' name, so programmed code keyed by name skips it."""
        return s.fxn or (('#' + s.d['name']) if (s.d.get('tfx') or s.d.get('cfx')) else s.d['name'])
    @property
    def label(s): return s.d['name']


class Slot:
    __slots__ = ('card', 'up', 'chip')
    def __init__(s, card): s.card = card; s.up = False; s.chip = None


class Player:
    def __init__(s):
        s.deck = []; s.hand = []; s.life = []; s.field = []; s.gy = []; s.runes = []
        s.charged = 0; s.exerted = 0; s.symcount = {}; s.mirror = None; s.chambered = False
        s.collected = 0; s.no_attack = False; s.para_turn = -1
    @property
    def level(s): return s.charged - s.exerted


class Game:
    def __init__(s, decks, bots, seed=None, max_turns=200, first=None, trace=False, sick=False, para2=False):
        s.sick = sick; s.para2 = para2; s.rng = random.Random(seed); s.bots = bots; s.max_turns = max_turns; s.trace = trace
        s.P = [Player(), Player()]; s.winner = None; s.turn_count = 0; s.reason = None; s.cur = 0
        s.log = []; s.plays = [{}, {}]; s.once = [set(), set()]; s._uid = 0; s.decks = decks; s.chip_acc = {}
        s.first = s.rng.randrange(2) if first is None else first
        s.tr = None; s.loops = []                 # tr: optional balance tracker (balance.Tracker); loops: runaway-turn records (loop guard)
        for p in (0, 1):
            for name in decks[p]:
                s._uid += 1; s.P[p].deck.append(Card(DEFS[name], s._uid, p))

    # ---------- helpers ----------
    def ev(s, msg):
        if s.trace: s.log.append(msg)

    def pick(s, p, kind, options, key=None):
        if not options: return None
        if len(options) == 1: return options[0]
        return s.bots[p].pick(s, p, kind, options, key)

    def human(s, p):
        """A seat played by a person (the Ignaris Digital client): it makes the choices the rules leave to the player."""
        return getattr(s.bots[p], 'interactive', False)

    def choose(s, p, kind, options, auto):
        """A choice the rules give the player (which face-down Life Card, which Entity to Flick...). A person picks;
        a bot keeps the engine's own choice, auto(), so bot games play exactly as before."""
        if not options: return None
        if s.human(p) and len(options) > 1: return s.bots[p].pick(s, p, kind, options, None)
        return auto()

    def may(s, p, kind, key=None):
        return s.bots[p].pick(s, p, kind, [True, False], key or (lambda x: 1 if x else 0))

    def note_play(s, p, c):
        n = c.d['name']; s.plays[p][n] = s.plays[p].get(n, 0) + 1

    def draw(s, p, n):
        P = s.P[p]
        for _ in range(n):
            if P.deck:
                P.hand.append(P.deck.pop())
                if s.tr: s.tr.seen[p].add(P.hand[-1].d['name'])

    def charge(s, p):
        """Charge every Sparr card in hand. Charging is optional: a seat with manual_charge charges with ('charge', i) actions
        instead (a person may keep a Sparr in hand); bots, and people who leave it on, charge them all automatically."""
        P = s.P[p]
        if getattr(s.bots[p], 'manual_charge', False): return
        while any(c.d['type'] == 'SPARR' for c in P.hand):
            P.hand.remove(next(c for c in P.hand if c.d['type'] == 'SPARR')); P.charged += 1

    def lvl(s, p):
        P = s.P[p]; return max(P.level, P.mirror or 0)

    def slots(s, p): return sum(1 for e in s.P[p].field if not e.noslot)

    def place(s, p, e): e.ctrl = p; s.P[p].field.append(e)

    def lose(s, p):
        if s.winner is None: s.winner = 1 - p

    # ---------- stats ----------
    def weakened(s, e):
        if e.fw: return True
        seals = e.ov[3] if e.ov else e.d['seals']
        t = WEAK_TO.get(e.type)
        if not seals or t is None: return False
        cnt = 0
        for x in s.P[1 - e.ctrl].field:
            if x.type == t: cnt += 1
            for sc in x.syms: cnt += sc.d['sym']['seals'].get(t, 0)
        return cnt >= seals

    def hp(s, e):
        w = s.weakened(e); d = e.d
        h0, hw = (e.ov[0], e.ov[1]) if e.ov else (d['hp'], d['hp_weak'])
        if e.whp is not None and e.whp[1] == s.turn_count: hw = e.whp[0]          # Vorlakk: weakened HP copied until end of turn
        v = (hw if w else h0) + e.hp_b + e.t_hp - e.pen + fx.dyn_hp(s, e)
        for sc in e.syms:
            y = sc.d['sym']; v += y['hp'] + (y['armor'] if w else 0)
        if e.mount: v += s.hp(e.mount)
        return max(0, v)

    def atk(s, e):
        if e.atk0: return 0
        d = e.d
        v = (e.ov[2] if e.ov else d['atk']) + e.atk_b + e.t_atk + sum(sc.d['sym']['atk'] for sc in e.syms) + fx.dyn_atk(s, e)
        if e.mount: v += s.atk(e.mount)
        return v * e.amult

    def mod(s, e, atk=0, hp=0, temp=False):
        old = s.atk(e)
        if temp: e.t_atk += atk; e.t_hp += hp
        else: e.atk_b += atk; e.hp_b += hp
        fx.on_change(s, e, old, atk > 0, hp > 0)

    # ---------- card movement ----------
    def bounce(s, e):
        """Return an Entity (with Symbiotes and any mounted Entity) to its owner's hand."""
        if e not in s.P[e.ctrl].field: return
        s.P[e.ctrl].field.remove(e); fx.on_leave(s, e); H = s.P[e.owner].hand
        if e.card is not None and not e.tok: H.append(e.card)
        for c in e.syms + e.tcards: s.P[c.owner].hand.append(c)
        e.syms = []; e.tcards = []
        if e.mount:
            m = e.mount; e.mount = None; s.P[m.owner].hand.append(m.card)
            for c in m.syms: s.P[c.owner].hand.append(c)
            m.syms = []
        s.ev(f'  {e.label} returned to hand')

    def to_gy(s, e):
        """Send an Entity (and its Symbiotes) to the Graveyard without slaying it: no 'when slain' effects."""
        P = s.P[e.ctrl]
        if e not in P.field: return
        P.field.remove(e); fx.on_leave(s, e)
        if e.card is not None and not e.tok: s.P[e.owner].gy.append(e.card)
        for c in e.syms + e.tcards: s.P[c.owner].gy.append(c)
        e.syms = []; e.tcards = []
        if e.mount:
            m = e.mount; e.mount = None; s.P[m.owner].gy.append(m.card)
            for c in m.syms: s.P[c.owner].gy.append(c)
            m.syms = []
        s.ev(f'  {e.label} goes to the Graveyard')

    def slay(s, e, by=()):
        p = e.ctrl; P = s.P[p]
        if e not in P.field: return
        P.field.remove(e); fx.on_leave(s, e); OP = s.P[e.owner]; s.ev(f'  P{p} {e.label} slain')
        stay = [sc for sc in e.syms if sc.d['sym']['stay']]
        rest = [sc for sc in e.syms if not sc.d['sym']['stay']]
        e.syms = []
        if e.card is not None and not e.tok:
            if e.owner == p and e.type == 'LORD' and any(x.name == 'Ignar' and fx.active(x) for x in P.field):
                OP.deck.append(e.card); s.rng.shuffle(OP.deck)                      # Ignar: each Lord you own that is slain is shuffled into your deck
            else: OP.gy.append(e.card)
        for c in rest + e.tcards: s.P[c.owner].gy.append(c)
        e.tcards = []
        if e.mount:
            m = e.mount; e.mount = None; s.P[m.owner].gy.append(m.card)
            for c in m.syms: s.P[c.owner].gy.append(c)
            m.syms = []
        for sc in stay:                                                              # Regu / Mog stay as a 0-ATK blocker
            r = Ent(sc, sc.owner, s.turn_count, cdef=dict(TOKEN, name=sc.d['name'])); r.hp_b = sc.d['sym']['stay']; r.noslot = True; r.fxn = 'stay'
            s.place(p, r)
        fx.on_slay(s, e, by)

    def summon(s, p, card, how='hand', ent=None):
        e = ent or Ent(card, card.owner, s.turn_count)
        s.place(p, e); s.note_play(p, card); s.ev(f'  P{p} summons {e.label} ({how})'); fx.on_summon(s, p, e, how); return e

    def revive(s, p, card, from_p=None, pay=True):
        src = s.P[card.owner if from_p is None else from_p].gy; src.remove(card)
        if pay: s.P[p].exerted += card.d['gy_cost']
        e = s.summon(p, card, 'revive'); fx.on_revive(s, p, e); return e

    def shatter(s, vp, slot):
        V = s.P[vp]
        if slot in V.life: V.life.remove(slot)
        V.hand.append(slot.card); s.ev(f'  P{vp} life card shattered: {slot.card.d["name"]}')
        fx.on_shatter(s, vp, slot)
        if not V.life: s.lose(vp)

    # ---------- setup and turn flow ----------
    def setup(s):
        for p in (0, 1):
            P = s.P[p]
            i = next((k for k, c in enumerate(P.deck) if c.d['type'] == 'SPARR'), None)
            if i is None: raise ValueError('deck has no Sparr')
            P.deck.pop(i); P.charged = 1; s.rng.shuffle(P.deck)
            P.life = [Slot(P.deck.pop()) for _ in range(LIFE_CARDS)]; s.draw(p, 6)
            for _ in range(2):
                if s.bots[p].mulligan(s, p): P.deck.extend(P.hand); P.hand = []; s.rng.shuffle(P.deck); s.draw(p, 6)
                else: break
        if s.tr: s.tr.on_opening(s)

    def play(s):
        s.setup(); cur = s.first; turns = [0, 0]
        while s.winner is None:
            if s.turn_count >= s.max_turns: s.reason = 'turn_limit'; break
            s.turn_count += 1; turns[cur] += 1; s.cur = cur
            s.take_turn(cur, turns[cur] == 1); cur ^= 1
        if s.winner is not None and s.reason is None: s.reason = 'life_cards'
        return s.winner

    def take_turn(s, p, first_turn):
        P = s.P[p]; fpf = first_turn and p == s.first
        s.ev(f'--- Turn {s.turn_count}: Player {p} ---'); fx.turn_start(s, p)
        if not first_turn:
            for e in P.field: e.exerted = False
            if P.exerted > 0: P.exerted -= 1
        s.draw(p, 2 if fpf else 3); s.charge(p); tr = s.tr
        if tr: tr.turn_start(s, p)
        for _ in range(80):
            acts = s.main_actions(p)
            a = s.bots[p].main(s, p, acts) if acts else ('end',)
            if a[0] == 'end': break
            s.chip_acc = {}
            if tr: tk = tr.before(s, p, a)
            s.do_main(p, a); s.charge(p)
            if tr: tr.after(s, p, a, tk)
            if s.winner is not None: return
            fx.counter_window(s, p, 'main', a)
            if s.winner is not None: return
        else: s.loop_guard(p, 'main')
        if not fpf and not P.no_attack:
            fx.strike_start(s, p); fx.counter_window(s, p, 'strike', None)
            for _ in range(40):
                acts = s.strike_actions(p)
                if not acts: break
                a = s.bots[p].strike(s, p, acts)
                if a[0] == 'end': break
                s.chip_acc = {}
                if tr: tk = tr.before(s, p, a)
                s.do_strike(p, a)
                if tr: tr.after(s, p, a, tk)
                if s.winner is not None: return
                if a[0] != 'attack': fx.counter_window(s, p, 'strike', a)
                if s.winner is not None: return
            else: s.loop_guard(p, 'strike')
        while len(P.hand) > HAND_LIMIT: P.gy.append(P.hand.pop(s.bots[p].discard(s, p)))
        fx.turn_end(s, p)
        if tr: tr.turn_end(s, p)

    def loop_guard(s, p, phase):
        """A phase hit its action cap: the bot kept finding things to do. Record it (a possible unbounded loop) and move on."""
        s.loops.append(dict(turn=s.turn_count, player=p, phase=phase, recent=list(s.tr.recent[-12:]) if s.tr else []))

    # ---------- main phase ----------
    def main_actions(s, p):
        P = s.P[p]; L = s.lvl(p); acts = []; free = s.slots(p) < MAX_FIELD
        if getattr(s.bots[p], 'manual_charge', False):
            i = next((k for k, c in enumerate(P.hand) if c.d['type'] == 'SPARR'), None)
            if i is not None: acts.append(('charge', i))
        for i, c in enumerate(P.hand):
            d = c.d; t = d['type']
            if t in ENTITY:
                if free and d['level'] <= L: acts.append(('summon', i))
            elif t == 'SYMBIOTE': acts += s.mutate_actions(p, i)
            elif t == 'RUNE' and d['level'] <= L and fx.rune_ok(s, p, d['name']): acts.append(('rune', i))
        if free:
            for i, c in enumerate(P.gy):
                if c.d['type'] in ENTITY and c.d['gy_cost'] <= P.level: acts.append(('revive', i))
        return acts + fx.abilities(s, p, 'main')

    def mutate_actions(s, p, i):
        P = s.P[p]; d = P.hand[i].d
        if P.symcount.get(d['rarity'], 0) >= SYM_LIMIT[d['rarity']]: return []
        return [('mutate', i, j) for j, e in enumerate(P.field) if fx.can_mutate(e)]

    def do_main(s, p, a):
        P = s.P[p]; k = a[0]
        if k == 'charge': P.hand.pop(a[1]); P.charged += 1; s.ev(f'  P{p} charges a Sparr card')
        elif k == 'summon': s.summon(p, P.hand.pop(a[1]))
        elif k == 'revive': s.revive(p, P.gy[a[1]])
        elif k == 'mutate':
            c = P.hand.pop(a[1]); e = P.field[a[2]]; old = s.atk(e); oh = s.hp(e); e.syms.append(c)
            P.symcount[c.d['rarity']] = P.symcount.get(c.d['rarity'], 0) + 1; s.note_play(p, c); s.ev(f'  P{p} mutates {e.label} with {c.d["name"]}')
            fx.on_change(s, e, old, s.atk(e) > old, s.hp(e) > oh); fx.on_mutate(s, p, e)
        elif k == 'rune': fx.cast_rune(s, p, P.hand[a[1]])
        elif k == 'ab': fx.do_ability(s, p, a)

    # ---------- strike phase ----------
    def can_attack(s, e):
        return not e.exerted and not e.attacked and not e.noslot and not e.para and not (fx.ensnared(s) and s.weakened(e)) and not (s.sick and e.turn == s.turn_count)

    def open_defenders(s, vp):
        return [e for e in s.P[vp].field if not e.exerted and not e.blind]

    def strike_actions(s, p):
        P = s.P[p]; O = s.P[1 - p]
        att = [i for i, e in enumerate(P.field) if s.can_attack(e)]
        acts = []
        if att:
            targets = [('ent', j) for j in range(len(O.field))]
            if not s.open_defenders(1 - p):
                targets += [('life', k) for k, sl in enumerate(O.life) if sl.up]
                if any(not sl.up for sl in O.life): targets.append(('life', 'down'))
            # Ruling A2: you may attack your own Entities. Only offered where it can pay off, to keep the bots' choices small:
            # your Groak (it revives with double ATK), or one of your Beasts when Nykrone attacks (it bounces an opposing Entity).
            grk = [j for j, e in enumerate(P.field) if e.name == 'Groak' and fx.active(e)]
            nyk = any(P.field[i].name == 'Nykrone' and fx.active(P.field[i]) for i in att) and O.field
            for r in range(1, len(att) + 1):
                for sub in combinations(att, r):
                    for t in targets: acts.append(('attack', sub, t))
                    own = set(grk)
                    if nyk and any(P.field[i].name == 'Nykrone' for i in sub): own |= {j for j, e in enumerate(P.field) if e.type == 'BEAST'}
                    for j in sorted(own):
                        if j not in sub: acts.append(('attack', sub, ('own', j)))
        for i, c in enumerate(P.hand):                                  # Symbiotes can be attached any time during your turn
            if c.d['type'] == 'SYMBIOTE': acts += s.mutate_actions(p, i)
        return acts + fx.abilities(s, p, 'strike')

    def do_strike(s, p, a):
        if a[0] == 'attack': s.attack(p, a[1], a[2])
        elif a[0] == 'mutate': s.do_main(p, a)
        else: fx.do_ability(s, p, a)

    def target_obj(s, p, t):
        if t[0] == 'ent': return ('ent', s.P[1 - p].field[t[1]])
        if t[0] == 'own': return ('ent', s.P[p].field[t[1]])
        return ('life', 1 - p, t[1])

    def exert_attackers(s, p, atts):
        clovis = any(x.name == 'Clovis' and fx.active(x) for x in s.P[p].field)
        for a in atts:
            if not (clovis and a.type == 'WARRIOR'): a.exerted = True
            a.attacked = True

    def attack(s, p, sub, t):
        atts = [s.P[p].field[i] for i in sub]; tgt = s.target_obj(p, t)
        s.ev(f'  P{p} attacks {t[0]} with {[a.label for a in atts]}')
        s.exert_attackers(p, atts); fx.on_attack(s, p, atts); s.resolve_attack(p, atts, tgt)

    def ens_bonus(s, atts, d):
        return 10 * len(atts) if (fx.ensnared(s) and s.weakened(d)) else 0

    def resolve_attack(s, p, atts, tgt, respond=True):
        if respond and not (tgt[0] == 'ent' and tgt[1].ctrl == p):
            r = fx.window_attack(s, p, atts, tgt)
            if r is None: return
            atts, tgt = r
        atts = [a for a in atts if a in s.P[a.ctrl].field]
        if not atts: return
        if tgt[0] == 'ent': s.battle(p, atts, tgt[1])
        else: s.attack_life(p, atts, tgt[1], tgt[2], tgt[3] if len(tgt) > 3 else p)

    def battle(s, p, atts, d):
        total = sum(s.atk(a) for a in atts) + s.ens_bonus(atts, d)
        counter = not d.exerted
        lost = [a for a in atts if counter and s.atk(d) + (10 if fx.ensnared(s) and s.weakened(a) else 0) >= s.hp(a)]
        kill = total >= s.hp(d)
        if kill: s.slay(d, by=atts)
        for a in lost: s.slay(a, by=[d])

    def attack_life(s, p, atts, vp, k, chooser=None):
        V = s.P[vp]; down = [i for i, sl in enumerate(V.life) if not sl.up]
        if k == 'down':
            if not down: return
            c = p if chooser is None else chooser
            sl = s.choose(c, 'life_down', [V.life[i] for i in down], lambda: V.life[s.rng.choice(down)])
            k = V.life.index(sl)
        if k >= len(V.life): return
        slot = V.life[k]
        if slot.chip:                                                    # Krona Chip: needs 2 attacks at once
            s.chip_acc[id(slot)] = s.chip_acc.get(id(slot), 0) + len(atts)
            if s.chip_acc[id(slot)] < 2: return
            fx.drop_chip(s, vp, slot)
        slot.up = True; d = slot.card.d
        for a in atts:
            if ANCIENT_LOOP.get(a.name) == d['name']: s.lose(p); s.reason = 'ancient_loop'; return
        if d['type'] in ENTITY:
            e = Ent(slot.card, vp, s.turn_count); e.ctrl = vp
            total = sum(s.atk(a) for a in atts) + s.ens_bonus(atts, e)
            lost = [a for a in atts if s.atk(e) + (10 if fx.ensnared(s) and s.weakened(a) else 0) >= s.hp(a)]
            if total >= s.hp(e): s.shatter(vp, slot)
            for a in lost: s.slay(a, by=[e])
        else:
            if d['type'] == 'RUNE' and d['summon'] == 'COUNTER SUMMON' and fx.life_counter(s, vp, slot): return
            s.shatter(vp, slot)

    def preview(s, p, sub, t):
        """What an attack would do, without changing anything: dict(kills, lost(field indexes), unknown, target)."""
        P = s.P[p]; atts = [P.field[i] for i in sub]
        if t[0] == 'life' and t[1] == 'down': return dict(kills=None, lost=[], unknown=True, target=None)
        if t[0] == 'ent': d = s.P[1 - p].field[t[1]]; counter = not d.exerted
        elif t[0] == 'own': d = P.field[t[1]]; counter = not d.exerted
        else:
            c = s.P[1 - p].life[t[1]].card
            if c.d['type'] not in ENTITY: return dict(kills=True, lost=[], unknown=False, target=None)
            d = Ent(c, 1 - p); d.ctrl = 1 - p; counter = True
        return s.preview_ent(atts, d, counter, sub)

    def preview_ent(s, atts, d, counter=True, sub=None):
        total = sum(s.atk(a) for a in atts) + s.ens_bonus(atts, d)
        lost = [(sub[k] if sub else k) for k, a in enumerate(atts) if counter and s.atk(d) >= s.hp(a)]
        return dict(kills=total >= s.hp(d), lost=lost, unknown=False, target=d)

    # ---------- invariants ----------
    def check(s):
        cnt = [0, 0]
        def add(c):
            if c is not None: cnt[c.owner] += 1
        def add_ent(e):
            if e.card is not None and not e.tok: add(e.card)
            for c in e.syms + e.tcards: add(c)
            if e.mount: add_ent(e.mount)
        for p in (0, 1):
            P = s.P[p]; cnt[p] += P.charged
            for c in P.deck + P.hand + P.gy: add(c)
            for sl in P.life: add(sl.card)
            for e in P.field: add_ent(e)
            for r in P.runes: add(r['card'])
            assert P.exerted <= P.charged and len(P.field) <= MAX_FIELD + 6
        assert cnt == [50, 50], f'card counts {cnt}'


import fx
