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


def ent(g, e, i):
    d = e.d; base = e.ov if e.ov else (d['hp'], d['hp_weak'], d['atk'], d['seals'])
    return dict(
        slot=i, uid=e.card.uid if e.card is not None else None, name=printed_text(e.label), rulesName=e.name, type=e.type, baseType=d['type'],
        owner=e.owner, ctrl=e.ctrl, level=d['level'], seals=base[3],
        atk=g.atk(e), hp=g.hp(e), baseAtk=base[2], baseHp=base[0], weakHp=base[1], weakened=g.weakened(e),
        exerted=e.exerted, attacked=e.attacked, summonedTurn=e.turn,
        symbiotes=[card(c) for c in e.syms], token=bool(e.tok or e.noslot), noSlot=bool(e.noslot),
        paralysed=bool(e.para), blinded=bool(e.blind), protected=bool(e.prot), negated=not fx.active(e),
        mount=ent(g, e.mount, -1) if e.mount else None,
        canAttack=g.can_attack(e))


def player(g, p, me):
    P = g.P[p]; own = me == p
    return dict(
        seat=p, deck=len(P.deck), handCount=len(P.hand), hand=[card(c) for c in P.hand] if own else None,
        life=[dict(index=k, up=sl.up, card=card(sl.card) if sl.up else None, chip=bool(sl.chip)) for k, sl in enumerate(P.life)],
        field=[ent(g, e, i) for i, e in enumerate(P.field)],
        graveyard=[card(c) for c in P.gy],
        runes=[dict(kind=r['kind'], card=card(r['card'])) for r in P.runes],
        sparr=dict(charged=P.charged, exerted=P.exerted, level=P.level, effectiveLevel=g.lvl(p), mirror=P.mirror),
        noAttack=P.no_attack)


def view(g, me=None):
    """me: 0 or 1 for a player, None for a spectator (bots-vs-bots spectators may be given me='all' for the full table)."""
    full = me == 'all'
    return dict(
        turn=g.turn_count, current=g.cur, first=g.first, winner=g.winner, reason=g.reason, you=None if full else me,
        players=[player(g, p, p if full else me) for p in (0, 1)],
        log=[printed_text(x) for x in g.log[-60:]])
