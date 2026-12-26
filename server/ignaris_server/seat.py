"""A seat played from outside the engine (a person in the client, or a remote player online).

The playtester's Game asks each seat for decisions through the bot interface (bots.py):
    mulligan(g, p) -> bool          main(g, p, acts) -> act         strike(g, p, acts) -> act
    discard(g, p) -> hand index     pick(g, p, kind, options, key)  respond(g, p, ctx, opts) / counter(...) -> option or None
RemoteSeat implements that interface by turning each call into a Decision (JSON: what is asked, the legal options and the
seat's view of the table) and waiting for the answer, an option index. The engine runs unchanged and stays the only judge
of what is legal: a client can only ever choose one of the options the engine offered.
"""
import queue, threading
from .engine import engine, printed_text
from .view import view, life_pos, base_name


class Abort(Exception):
    """Raised inside the game thread to end a match (player left, server shutting down)."""


def _name(x):
    return printed_text(x.d['name']) if hasattr(x, 'd') else str(x)


def describe(g, p, x):
    """A short, client-renderable description of one option the engine offers (card names as printed)."""
    d = _describe(g, p, x)
    if 'label' in d: d['label'] = printed_text(d['label'])
    if 'name' in d: d['name'] = printed_text(d['name'])
    return d


def _describe(g, p, x):
    P = g.P[p]; O = g.P[1 - p]
    if x is None: return dict(kind='pass', label='Pass')
    if isinstance(x, bool): return dict(kind='yesno', label='Yes' if x else 'No', value=x)
    if isinstance(x, int): return dict(kind='number', label=str(x), value=x)
    if isinstance(x, engine.Card): return dict(kind='card', label=x.d['name'], uid=x.uid, name=x.d['name'])
    if isinstance(x, engine.Ent): return dict(kind='entity', label=x.label, name=base_name(x), uid=x.card.uid if x.card is not None else None, ctrl=x.ctrl,
                                              slot=g.P[x.ctrl].field.index(x) if x in g.P[x.ctrl].field else None)
    if isinstance(x, engine.Slot):
        owner = 0 if x in g.P[0].life else 1
        return dict(kind='life', label='Life Card ' + (x.card.d['name'] if x.up else '(face down)'), owner=owner, index=g.P[owner].life.index(x), pos=life_pos(g, owner, x))
    if isinstance(x, dict) and 'kind' in x: return dict(kind='rune', label=x['kind'], name=_name(x['card']))
    if isinstance(x, tuple) and len(x) == 3 and isinstance(x[1], engine.Ent) and isinstance(x[2], str):   # Evolve: (worth, Entity, type)
        return dict(kind='evolve', label=f'Turn {x[1].label} into a {x[2].capitalize()}', uid=x[1].card.uid if x[1].card is not None else None,
                    ctrl=x[1].ctrl, type=x[2])
    if isinstance(x, tuple) and x:
        k = x[0]
        if k == 'end': return dict(kind='end', label='End phase')
        if k == 'charge': return dict(kind='charge', label='Charge a Sparr card', hand=x[1], uid=P.hand[x[1]].uid, card=P.hand[x[1]].d['name'])
        if k == 'summon': return dict(kind='summon', label=f'Summon {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid, card=P.hand[x[1]].d['name'])
        if k == 'revive': return dict(kind='revive', label=f'Revive {_name(P.gy[x[1]])}', gy=x[1], uid=P.gy[x[1]].uid, card=P.gy[x[1]].d['name'])
        if k == 'rune': return dict(kind='rune', label=f'Cast {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid, card=P.hand[x[1]].d['name'])
        if k == 'mutate': return dict(kind='mutate', label=f'Mutate {P.field[x[2]].label} with {_name(P.hand[x[1]])}', hand=x[1], slot=x[2], uid=P.hand[x[1]].uid, card=P.hand[x[1]].d['name'])
        if k == 'attack':
            who = [P.field[i].label for i in x[1]]; t = x[2]
            if t[0] == 'ent': tgt = O.field[t[1]].label
            elif t[0] == 'own': tgt = 'your ' + P.field[t[1]].label
            else: tgt = 'a face-down Life Card' if t[1] == 'down' else 'Life Card ' + O.life[t[1]].card.d['name']
            return dict(kind='attack', label=f"Attack {tgt} with {' + '.join(who)}", attackers=list(x[1]), target=list(t))
        if k in ('reflect', 'flick', 'swap', 'upgrade', 'wipeout', 'cx') and isinstance(x[1], int) and x[1] < len(P.hand):
            return dict(kind='counter', label=f'Counter Summon {_name(P.hand[x[1]])}', hand=x[1], uid=P.hand[x[1]].uid, card=P.hand[x[1]].d['name'])
        if k in ('golemite', 'wixalon'): return dict(kind='counter', label=k.capitalize())
        if k == 'ab':
            src = P.field[x[2]] if len(x) > 2 and isinstance(x[2], int) and x[2] < len(P.field) else None
            if x[1] == 'mount' and src is not None and len(x) > 3 and x[3] < len(P.field):
                return dict(kind='ability', label=f'Mount {P.field[x[3]].label} onto {src.label}', ability='mount', slot=x[2], target=x[3])
            return dict(kind='ability', label=(f"{src.label}'s effect" if src is not None else str(x[1]).capitalize()), ability=str(x[1]),
                        slot=x[2] if src is not None else None)
        return dict(kind=str(k), label=' '.join(_name(y) for y in x))
    return dict(kind='other', label=_name(x))


# What the engine is asking in a pick (Game.pick / Game.choose / Game.may), in words for the client.
PROMPTS = {
    'nyk': "Nykrone: choose an opponent's Entity to return to their hand",
    'groak': 'Groak: revive it now by paying its Graveyard cost? (double ATK until slayed)',
    'tx_target': 'Choose the target of the effect', 'tx_may': 'Use the effect?', 'tx_revive': 'Choose a card to revive',
    'tx_summon': 'Choose an Entity to summon', 'tx_shatter': 'Choose a Life Card to shatter', 'tx_dig': 'Choose a card to put in your hand',
    'life_down': 'Choose which face-down Life Card to attack', 'reflect': 'Reflect: redirect the attack',
    'flick': 'Flick: choose an attacking Entity to return to its hand', 'swap_in': 'Swap: choose an Entity from your hand',
    'vert_life': 'Vertunos: choose one of their Life Cards', 'vc': 'Vertunos: choose a card from their hand',
    'wendimort_reveal': 'Wendimort: choose a Life Card to reveal', 'wendimort': 'Wendimort: draw it?',
    'furyko_reveal': 'Furyko: choose one of your Life Cards to reveal', 'furyko': 'Furyko: reveal a Life Card to slay an Entity in their hand?',
    'fury': 'Furyko: choose the Entity to slay', 'collect': 'Choose a card to collect',
    'aguos': 'Aguos: collect a Warrior from your deck?', 'awk': 'Awaken: choose an Entity from your hand to summon',
    'bl': 'Blind: choose an opponent Entity', 'chip': 'Krona Chip: choose one of your Life Cards', 'collect_sym': 'Collect a Symbiote?',
    'copy': 'Kelegrin: choose the Beast whose effect it gains', 'deact': 'Deactivate: how many Sparr cards to exert (X)?',
    'dis': 'Dispel: choose a Rune card in play', 'dispell': 'Dispel that Rune card?', 'eat': 'Eat: choose a mutated Beast to exert',
    'emorth': 'Emorth: replace the shattered Life Card with Emorth?', 'evo': 'Evolve: choose an Entity and its new type',
    'ff': 'Forcefield: choose an Entity to protect', 'fow': "Fowlimar: choose an opponent Entity to negate",
    'gn': 'Gnock: choose a card to add to your hand', 'gnock': 'Gnock: reveal 6 cards from the top of your deck?',
    'grackle': 'Grackle: take control of 2 opponent Entities?', 'jak': 'Jak: choose the Entity to duplicate',
    'kerugel': 'Kerugel: collect a Symbiote from your deck?', 'lifecounter': 'Play this Counter Summon from your Life Card?',
    'nim': "Nimian: choose the Lord whose summoning effect to perform", 'nimian': "Nimian: perform another Lord's summoning effect?",
    'par': 'Paralysis: choose an Entity that cannot attack', 'pol': "Polymorth: choose an opponent Warrior", 'poly': 'Polymorth: gain control of a Warrior?',
    'ryaakin': 'Ryaakin: collect a Rune card from your deck?', 'stoul': 'Stoul: resurge 1 Sparr card?',
    'swx': 'Swap: choose your Entity on the field', 'swy': 'Swap: choose an Entity from your hand', 'tox': 'Toxitaloid: choose an opponent Entity to lose 50 HP',
    'tyt': 'Tythal: choose the card to add to your hand', 'upg': 'Upgrade: choose an Entity', 'vert': 'Vertunos: switch a card in their hand with a Life Card?',
    'yaag': 'Yaag: exert 2 Sparr cards to draw a card?', 'zanth': 'Zanthopolis: play a Rune card from your Graveyard for free?',
    'zen': "Zenneth: choose an opponent Life Card to shatter", 'zrune': 'Zanthopolis: choose the Rune card',
}


class RemoteSeat:
    name = 'remote'
    interactive = True          # the engine asks this seat the choices the rules give a player (Game.choose)

    def __init__(s, ask=None, manual_charge=False):
        """ask(decision) -> option index. Default: post the decision to `outbox` and block until `answer()` is called.
        manual_charge: charge Sparr cards one at a time with a 'charge' action (charging is optional) instead of automatically."""
        s.manual_charge = manual_charge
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
    def pick(s, g, p, kind, options, key=None):
        return s._decide(g, p, 'pick', list(options), dict(prompt=kind, text=PROMPTS.get(kind, str(kind).replace('_', ' ').capitalize())))

    def respond(s, g, p, ctx, opts):
        r = s._decide(g, p, 'respond', list(opts) + [None]); return r

    def counter(s, g, p, when, action, opts, incoming):
        r = s._decide(g, p, 'counter', [('rune', i) for i in opts] + [None], dict(when=when))
        return None if r is None else r[1]
