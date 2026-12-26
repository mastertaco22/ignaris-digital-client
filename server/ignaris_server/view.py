"""What one seat is allowed to see of a game, as JSON. The server sends only this, so no client can read hidden cards.

Card names are the printed ones (The Ultimate Ignaris Master Sheet's spelling); rulesName is the engine's name for the card.
Hidden from a seat: the opponent's hand and deck order, and every face-down Life Card (including its own: in Ignaris
your own Life Cards are face down to you too). Spectators (seat None) see neither hand.
"""
from .engine import engine, fx, printed, printed_text

ENTITY = engine.ENTITY


def card(c):
    d = c.d
    return dict(uid=c.uid, name=printed(d['name']), rulesName=d['name'], type=d['type'], rarity=d['rarity'], level=d['level'])


def gained(e):
    """The card whose effect this Entity gained (Kelegrin), or None. The Entity keeps its own card and stats."""
    n = getattr(e, 'fxn', None)
    if not n or n == 'stay' or n == e.d['name'] or n not in engine.DEFS: return None
    return dict(name=printed(n), rulesName=n)


def base_name(e):
    """The engine's name for the Entity's own card: gaining another card's effect (Kelegrin) does not change the card."""
    if getattr(e, 'fxn', None) == 'stay' and e.card is not None: return e.card.d['name']   # Mog / Regu staying on the field: its own card
    if not gained(e): return e.name
    fxn = e.fxn; e.fxn = None
    try: return e.name
    finally: e.fxn = fxn


def ent(g, e, i):
    d = e.d; base = e.ov if e.ov else (d['hp'], d['hp_weak'], d['atk'], d['seals'])
    return dict(
        slot=i, uid=e.card.uid if e.card is not None else None, name=printed_text(e.label), rulesName=base_name(e), gained=gained(e), type=e.type, baseType=d['type'],
        owner=e.owner, ctrl=e.ctrl, level=d['level'], seals=base[3],
        atk=g.atk(e), hp=g.hp(e), baseAtk=base[2], baseHp=base[0], weakHp=base[1], weakened=g.weakened(e),
        exerted=e.exerted, attacked=e.attacked, summonedTurn=e.turn,
        symbiotes=[card(c) for c in e.syms], token=bool(e.tok or e.noslot), noSlot=bool(e.noslot),
        paralysed=bool(e.para), blinded=bool(e.blind), protected=bool(e.prot), negated=not fx.active(e),
        mount=ent(g, e.mount, -1) if e.mount else None,
        canAttack=g.can_attack(e))


def life_seats(g, p):
    """Where each Life Card sits on the table (4 seats). The engine keeps a plain list, so a shattered card closes the
    gap; on the table every card keeps its seat, and a new one (Emorth, Ronabeak, Restart) takes a free seat."""
    seats = g.__dict__.setdefault('_life_seats', {}).setdefault(p, [None] * 4)
    life = g.P[p].life
    for k, sl in enumerate(seats):
        if sl is not None and not any(sl is x for x in life): seats[k] = None
    for sl in life:
        if not any(sl is x for x in seats):
            k = next((k for k, x in enumerate(seats) if x is None), None)
            if k is None: seats.append(sl)
            else: seats[k] = sl
    return seats


def life_pos(g, p, sl):
    return next(k for k, x in enumerate(life_seats(g, p)) if x is sl)


def player(g, p, me):
    P = g.P[p]; own = me == p
    return dict(
        seat=p, deck=len(P.deck), handCount=len(P.hand), hand=[card(c) for c in P.hand] if own else None,
        life=[dict(index=k, pos=life_pos(g, p, sl), up=sl.up, card=card(sl.card) if sl.up else None, chip=bool(sl.chip)) for k, sl in enumerate(P.life)],
        field=[ent(g, e, i) for i, e in enumerate(P.field)],
        graveyard=[card(c) for c in P.gy],
        # a Rune that stays in play; a Krona Chip says which Life Card (by table seat) it is attached to
        runes=[dict(kind=r['kind'], card=card(r['card']),
                    lifePos=life_pos(g, p, r['slot']) if r['kind'] == 'KronaChip' and any(r.get('slot') is x for x in P.life) else None)
               for r in P.runes],
        sparr=dict(charged=P.charged, exerted=P.exerted, level=P.level, effectiveLevel=g.lvl(p), mirror=P.mirror),
        noAttack=P.no_attack)


def view(g, me=None):
    """me: 0 or 1 for a player, None for a spectator (bots-vs-bots spectators may be given me='all' for the full table)."""
    full = me == 'all'
    return dict(
        turn=g.turn_count, current=g.cur, first=g.first, winner=g.winner, reason=g.reason, you=None if full else me,
        players=[player(g, p, p if full else me) for p in (0, 1)],
        log=[printed_text(x) for x in g.log[-60:]])
