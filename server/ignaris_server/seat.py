"""A seat played from outside the engine (a person in the client, or a remote player online).

The playtester's Game asks each seat for decisions through the bot interface (bots.py):
    mulligan(g, p) -> bool          main(g, p, acts) -> act         strike(g, p, acts) -> act
    discard(g, p) -> hand index     pick(g, p, kind, options, key)  respond(g, p, ctx, opts) / counter(...) -> option or None
RemoteSeat implements that interface by turning each call into a Decision (JSON: what is asked, the legal options and the
seat's view of the table) and waiting for the answer, an option index. The engine runs unchanged and stays the only judge
of what is legal: a client can only ever choose one of the options the engine offered.
"""
import queue, threading
from .engine import engine
from .view import view


class Abort(Exception):
    """Raised inside the game thread to end a match (player left, server shutting down)."""


def _name(x):
    return x.d['name'] if hasattr(x, 'd') else str(x)


def describe(g, p, x):
    """A short, client-renderable description of one option the engine offers."""
    P = g.P[p]; O = g.P[1 - p]
    if x is None: return dict(kind='pass', label='Pass')
    if isinstance(x, bool): return dict(kind='yesno', label='Yes' if x else 'No', value=x)
    if isinstance(x, int): return dict(kind='number', label=str(x), value=x)
    if isinstance(x, engine.Card): return dict(kind='card', label=x.d['name'], uid=x.uid, name=x.d['name'])
    if isinstance(x, engine.Ent): return dict(kind='entity', label=x.label, uid=x.card.uid if x.card is not None else None, ctrl=x.ctrl,
                                              slot=g.P[x.ctrl].field.index(x) if x in g.P[x.ctrl].field else None)
    if isinstance(x, engine.Slot):
        owner = 0 if x in g.P[0].life else 1
        return dict(kind='life', label='Life Card ' + (x.card.d['name'] if x.up else '(face down)'), owner=owner, index=g.P[owner].life.index(x))
    if isinstance(x, dict) and 'kind' in x: return dict(kind='rune', label=x['kind'], name=_name(x['card']))
    if isinstance(x, tuple) and x:
        k = x[0]
        if k == 'end': return dict(kind='end', label='End phase')
        if k == 'summon': return dict(kind='summon', label=f'Summon {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid)
        if k == 'revive': return dict(kind='revive', label=f'Revive {_name(P.gy[x[1]])}', gy=x[1], uid=P.gy[x[1]].uid)
        if k == 'rune': return dict(kind='rune', label=f'Cast {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid)
        if k == 'mutate': return dict(kind='mutate', label=f'Mutate {P.field[x[2]].label} with {_name(P.hand[x[1]])}', hand=x[1], slot=x[2], uid=P.hand[x[1]].uid)
        if k == 'attack':
            who = [P.field[i].label for i in x[1]]; t = x[2]
            if t[0] == 'ent': tgt = O.field[t[1]].label
            elif t[0] == 'own': tgt = 'your ' + P.field[t[1]].label
            else: tgt = 'a face-down Life Card' if t[1] == 'down' else 'Life Card ' + O.life[t[1]].card.d['name']
            return dict(kind='attack', label=f"Attack {tgt} with {' + '.join(who)}", attackers=list(x[1]), target=list(t))
        if k in ('reflect', 'flick', 'swap', 'upgrade', 'wipeout', 'cx') and isinstance(x[1], int) and x[1] < len(P.hand):
            return dict(kind='counter', label=f'Counter Summon {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid)
        if k in ('golemite', 'wixalon'): return dict(kind='counter', label=k.capitalize())
        if k == 'ab':
            src = P.field[x[2]] if len(x) > 2 and isinstance(x[2], int) and x[2] < len(P.field) else None
            if x[1] == 'mount' and src is not None and len(x) > 3 and x[3] < len(P.field):
                return dict(kind='ability', label=f'Mount {P.field[x[3]].label} onto {src.label}', ability='mount', slot=x[2], target=x[3])
            return dict(kind='ability', label=(f"{src.label}'s effect" if src is not None else str(x[1]).capitalize()), ability=str(x[1]),
                        slot=x[2] if src is not None else None)
        return dict(kind=str(k), label=' '.join(_name(y) for y in x))
    return dict(kind='other', label=_name(x))


class RemoteSeat:
    name = 'remote'

    def __init__(s, ask=None, spectate_bot=None):
        """ask(decision) -> option index. Default: post the decision to `outbox` and block until `answer()` is called."""
        s.outbox = queue.Queue(); s.inbox = queue.Queue(); s._ask = ask; s.closed = threading.Event()

    # ---------- plumbing ----------
    def answer(s, index): s.inbox.put(index)

    def _decide(s, g, p, what, options, extra=None):
        dec = dict(seat=p, what=what, options=[describe(g, p, o) for o in options], view=view(g, p), **(extra or {}))
        if s._ask is not None: i = s._ask(dec)
        else:
            s.outbox.put(dec)
            while True:
                if s.closed.is_set(): raise Abort()
                try: i = s.inbox.get(timeout=0.5); break
                except queue.Empty: continue
        if not isinstance(i, int) or not 0 <= i < len(options): raise ValueError(f'invalid choice {i!r} for {what}')
        return options[i]

    # ---------- the bot interface ----------
    def mulligan(s, g, p): return s._decide(g, p, 'mulligan', [False, True])
    def main(s, g, p, acts): return s._decide(g, p, 'main', list(acts) + [('end',)])
    def strike(s, g, p, acts): return s._decide(g, p, 'strike', list(acts) + [('end',)])
    def discard(s, g, p): return g.P[p].hand.index(s._decide(g, p, 'discard', list(g.P[p].hand)))
    def pick(s, g, p, kind, options, key=None): return s._decide(g, p, 'pick', list(options), dict(prompt=kind))

    def respond(s, g, p, ctx, opts):
        r = s._decide(g, p, 'respond', list(opts) + [None]); return r

    def counter(s, g, p, when, action, opts, incoming):
        r = s._decide(g, p, 'counter', [('rune', i) for i in opts] + [None], dict(when=when))
        return None if r is None else r[1]
