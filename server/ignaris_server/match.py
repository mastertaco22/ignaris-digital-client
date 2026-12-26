"""A match: one engine Game running in its own thread, with the people and bots in its seats, and a stream of messages out.

Every mode uses the same engine and this same class (one rules implementation for all modes):
  solo     a person (seat 0) against a bot (seat 1)
  watch    a bot against a bot, watched (pause, resume, speed, restart)
  online   two people, each through a RemoteSeat on a network connection, with a time limit on each decision

Messages (plain JSON, numbered by `seq`) go to subscribers, each of which sees the table from one seat (or 'all' when watching).
A message with `to` set goes only to that seat: online, each player gets their own view and only their own decisions, so a
client never receives the other player's hand or face-down Life Cards.
  {type:'state', view, action?, step?} the table changed (action: what a bot just chose, in words; step: the engine step that
                                       changed it, e.g. 'draw', 'charge', 'slay', so the client can show each one in turn)
  {type:'decision', decision}           a person must choose: the engine's legal options and their view
  {type:'over', view}                   the game ended
  {type:'error', message}
"""
import copy, itertools, os, random, secrets, threading, time, traceback

from .engine import Game, BOTS, engine
from .seat import RemoteSeat, Abort, describe
from .view import view

DIFFICULTY = {'easy': 'greedy', 'normal': 'careful', 'hard': 'spike'}       # the playtester's bots, weakest to strongest
SPEEDS = {'slow': 2.8, 'normal': 1.75, 'fast': 0.75, 'instant': 0.0}            # seconds a bot's choice stays on screen

DECISION_SECONDS = float(os.environ.get('IGNARIS_DECISION_SECONDS') or 90)         # online: time for each decision; when it runs out the server makes the safe choice for you
STRIKES_TO_FORFEIT = 3         # online: decisions timed out in a row before a player forfeits (they have left)


class Forfeit(Exception):
    """Raised inside the game thread when a player concedes or leaves an online match."""


class Shown(Game):
    """The engine's Game, rules unchanged, that also lets the match show the table after each step a player should see
    (cards drawn, Sparr charged, an Entity placed, slain, bounced or sent to the Graveyard, a Life Card shattered).
    The copies bots make to look ahead have no `shown` and play silently."""
    shown = None

    def __deepcopy__(s, memo):
        c = Shown.__new__(Shown); memo[id(s)] = c
        for k, v in s.__dict__.items(): setattr(c, k, None if k == 'shown' else copy.deepcopy(v, memo))
        return c

    def _step(s, what):
        if s.shown is not None: s.shown(s, what)

    def draw(s, p, n): r = super().draw(p, n); s._step('draw'); return r
    def charge(s, p): r = super().charge(p); s._step('charge'); return r
    def place(s, p, e): r = super().place(p, e); s._step('place'); return r
    def slay(s, e, by=()): r = super().slay(e, by); s._step('slay'); return r
    def bounce(s, e): r = super().bounce(e); s._step('bounce'); return r
    def to_gy(s, e): r = super().to_gy(e); s._step('to_gy'); return r
    def shatter(s, vp, slot): s._reveal(); r = super().shatter(vp, slot); s._step('shatter'); return r

    # A Life Card turned face up is revealed to both players: show the table with it face up before anything follows
    # (a fight with it, a shatter into its owner's hand, or playing it as a Counter Summon), so the app can flip it over.
    def _reveal(s):
        seen = s.__dict__.setdefault('_seen_up', {})                  # id -> slot (kept, so an id is never reused)
        new = [sl for P in s.P for sl in P.life if sl.up and id(sl) not in seen]
        for sl in new: seen[id(sl)] = sl
        if new: s._step('reveal')
    def ens_bonus(s, atts, d): s._reveal(); return super().ens_bonus(atts, d)
    def may(s, p, kind, key=None):
        if kind == 'lifecounter': s._reveal()
        return super().may(p, kind, key)

    def attack_life(s, p, atts, vp, k, chooser=None):
        """An attack on a Life Card with a Krona Chip on it needs 2 attacks in one turn; a single one changes nothing,
        so say so in the log (otherwise the attack seems to do nothing, or to be countered)."""
        before = dict(s.chip_acc)
        r = super().attack_life(p, atts, vp, k, chooser); s._reveal()
        for sl in s.P[vp].life:
            n = s.chip_acc.get(id(sl), 0)
            if sl.chip and not sl.up and 0 < n < 2 and n > before.get(id(sl), 0):
                s.ev(f'  P{vp} has a Krona Chip on that Life Card: it takes 2 attacks in one turn to reveal it'); s._step('chip')
        return r

    def main_actions(s, p):
        """A person always gets their Main Phase, even with nothing to play: the engine ends a phase with no options
        by itself, so a turn with nothing playable used to pass in a flash and looked skipped. Now they see it is their
        turn and end it themselves. Bots, and the copies bots make to look ahead, are unchanged."""
        acts = super().main_actions(p)
        if not acts and s.shown is not None and s.human(p): return _Wait()
        return acts


class _Wait(list):
    """No options, but still ask (the engine asks only when the list of options is truthy): the only choice is End."""
    def __bool__(s): return True


def action(p, label, what, info=None):
    """What the client shows for a move: who made it, in words, and the cards involved (for highlighting)."""
    a = dict(seat=p, label=label, what=what)
    for k in ('kind', 'attackers', 'target', 'slot', 'uid', 'card'):
        if info and info.get(k) is not None: a[k] = info[k]
    return a


class Paced:
    """Wraps a playtester bot: it decides exactly as it would on its own, and the match shows each choice before it happens."""

    def __init__(s, bot, match, seat):
        s.bot, s.match, s.seat = bot, match, seat
        s.name = getattr(bot, 'name', 'bot')

    def __deepcopy__(s, memo):          # lookahead bots copy the game and then replace its seats: give them a plain bot
        return copy.deepcopy(s.bot, memo)

    def _show(s, g, p, choice, what):
        if choice is None or (isinstance(choice, tuple) and choice and choice[0] == 'end'): return
        d = describe(g, p, choice); s.match.after_bot(g, p, d['label'], what, d)

    def mulligan(s, g, p): return s.bot.mulligan(g, p)
    def discard(s, g, p): return s.bot.discard(g, p)
    def pick(s, g, p, kind, options, key=None): return s.bot.pick(g, p, kind, options, key)

    def main(s, g, p, acts):
        a = s.bot.main(g, p, acts); s._show(g, p, a, 'main'); return a

    def strike(s, g, p, acts):
        a = s.bot.strike(g, p, acts); s._show(g, p, a, 'strike'); return a

    def respond(s, g, p, ctx, opts):
        a = s.bot.respond(g, p, ctx, opts); s._show(g, p, a, 'respond'); return a

    def counter(s, g, p, when, action, opts, incoming):
        a = s.bot.counter(g, p, when, action, opts, incoming)
        if a is not None: s.match.after_bot(g, p, f'Counter Summon {g.P[p].hand[a].d["name"]}', 'counter', dict(kind='counter', card=g.P[p].hand[a].d['name']))
        return a


class Person(RemoteSeat):
    def __deepcopy__(s, memo): return BOTS['careful']()       # a lookahead bot imagines the person playing as Careful


class Match:
    def __init__(s, mode, decks, bots=('careful', 'careful'), names=('Player 1', 'Player 2'), seed=None, first=None,
                 speed='normal', manual_charge=False, on_over=None, decision_seconds=DECISION_SECONDS):
        s.id = secrets.token_urlsafe(9).replace('-', 'x').replace('_', 'y'); s.mode = mode; s.decks = [list(d) for d in decks]; s.bot_names = list(bots); s.names = list(names)
        s.seed = seed if seed is not None else random.randrange(1 << 30); s.first = first; s.manual_charge = manual_charge
        s.speed = speed; s.paused = threading.Event(); s.paused.set()          # set = running
        s.cond = threading.Condition(); s.msgs = []; s.seq = 0; s.closed = False; s.last_view = {}
        s.pending = None; s.answers = {}; s.thread = None; s.g = None; s.started = time.time()
        if not isinstance(manual_charge, (list, tuple)): manual_charge = (manual_charge, manual_charge)
        s.manual_charge = list(manual_charge)
        s.on_over = on_over; s.decision_seconds = decision_seconds
        s.forfeit = None; s.strikes = [0, 0]; s.result = None          # result: dict(winner, reason) once the game ends

    # ---------- seats ----------
    def people(s): return {'solo': [0], 'online': [0, 1]}.get(s.mode, [])

    def _seats(s):
        seats = []
        for p in (0, 1):
            if p in s.people():
                seats.append(Person(ask=lambda dec, p=p: s._ask(p, dec), manual_charge=s.manual_charge[p]))
            else:
                seats.append(Paced(BOTS[s.bot_names[p]](), s, p))
        return seats

    # ---------- running ----------
    def start(s):
        s.thread = threading.Thread(target=s._run, daemon=True, name=s.id); s.thread.start(); return s

    def _run(s):
        try:
            g = s.g = Shown(s.decks, s._seats(), seed=s.seed, first=s.first, trace=True, max_turns=200); g.shown = s._step
            s._state(g)
            try:
                g.play(); winner, reason = g.winner, g.reason
            except Forfeit:
                winner, reason = 1 - s.forfeit[0], s.forfeit[1]
                g.winner, g.reason = winner, reason
                g.log.append(f'P{s.forfeit[0]} ' + ('concedes' if reason == 'concede' else 'left the match'))
            s.result = dict(winner=winner, reason=reason, turns=g.turn_count)
            if s.on_over:
                try: s.on_over(s)
                except Exception: traceback.print_exc()          # noqa: BLE001  (recording results must not break the match)
            for to in s._audience():
                s._publish('over', to=to, view=s._view(g, to), winner=winner, reason=reason, ratings=getattr(s, 'ratings', None))
        except Abort: pass
        except Exception as e:                       # noqa: BLE001  (report anything to the client rather than hang)
            traceback.print_exc(); s._publish('error', message=f'{type(e).__name__}: {e}')
        finally:
            if s.mode == 'online': s.closed_at = time.time()

    # ---------- what each seat sees ----------
    def _audience(s): return [0, 1] if s.mode == 'online' else [None]      # None: one stream for everyone (solo, watch)

    def _view(s, g, to=None):
        seat = 'all' if s.mode == 'watch' else (0 if to is None else to)
        return dict(view(g, seat), names=s.names, mode=s.mode)

    def _state(s, g, action=None, only=None, step=None):
        for to in s._audience():
            if only is not None and to != only: continue
            v = s._view(g, to); key = {k: x for k, x in v.items() if k != 'log'}
            if step and s.last_view.get(to) == key: continue                  # a step that changed nothing anyone can see
            s.last_view[to] = key
            s._publish('state', to=to, view=v, action=action, step=step)

    def _step(s, g, what):
        """The engine finished a step a player should see (Shown): publish the table as it is now. The client plays these one
        after another, so each draw, charge, slay or shatter can be followed."""
        if s.closed: raise Abort()
        s._state(g, step=what)

    def after_bot(s, g, p, label, what, info=None):
        """A bot chose something: show the table and the choice, then wait so it can be seen (and honour pause).
        info (the chosen option, described) tells the client which cards act: attackers, target, slot."""
        if s.closed: raise Abort()
        s._state(g, action=action(p, label, what, info))
        delay = SPEEDS.get(s.speed, 1.3)
        end = time.time() + delay
        while True:
            if s.closed: raise Abort()
            if not s.paused.is_set(): s.paused.wait(0.2); continue
            left = end - time.time()
            if left <= 0: break
            time.sleep(min(left, 0.1))

    def _ask(s, p, dec):
        """A person must decide: publish the decision (to them alone, online) and wait for their answer."""
        online = s.mode == 'online'
        if online:
            if s.forfeit: raise Forfeit()
            s._state(s.g, only=1 - p)                                  # the other player sees the table as it is now
        with s.cond:
            dec['view'] = dict(dec['view'], names=s.names, mode=s.mode)
            s.pending = dict(dec, id=s.seq + 1, names=s.names, mode=s.mode); s.answers.pop(p, None)
            if online: s.pending['seconds'] = s.decision_seconds
        s._publish('decision', to=p if online else None, decision=s.pending)
        deadline = time.time() + s.decision_seconds if online else None
        with s.cond:
            while p not in s.answers:
                if s.closed: raise Abort()
                if s.forfeit: raise Forfeit()
                if deadline and time.time() > deadline:               # out of time: the safe choice, and a strike
                    s.strikes[p] += 1
                    if s.strikes[p] >= STRIKES_TO_FORFEIT: s.forfeit = (p, 'timeout'); raise Forfeit()
                    s.answers[p] = s._default(dec); break
                s.cond.wait(0.5)
            else:
                s.strikes[p] = 0
            s.pending = None
            i = s.answers.pop(p)
        if online and dec['what'] in ('main', 'strike', 'respond', 'counter'):   # public plays: show the other player what happened
            o = dec['options'][i]
            if o.get('kind') not in ('end', 'pass'): s._state(s.g, action=action(p, o['label'], dec['what'], o), only=1 - p)
        return i

    @staticmethod
    def _default(dec):
        """The choice made for a player who ran out of time: keep the hand, end the phase, pass, or the first option."""
        opts = dec['options']; kinds = [o.get('kind') for o in opts]
        if 'end' in kinds: return kinds.index('end')
        if 'pass' in kinds: return kinds.index('pass')
        return 0

    def answer(s, p, decision_id, index):
        with s.cond:
            if s.pending is None or s.pending['id'] != decision_id or s.pending.get('seat') != p: return False
            if not isinstance(index, int) or not 0 <= index < len(s.pending['options']): return False
            s.answers[p] = index; s.cond.notify_all(); return True

    def concede(s, p, reason='concede'):
        """Online: player p gives up (or left). The game thread ends the match at once with the other player as the winner."""
        with s.cond:
            if s.result is None and s.forfeit is None: s.forfeit = (p, reason)
            s.cond.notify_all()

    # ---------- controls ----------
    def pause(s): s.paused.clear(); s._publish('control', paused=True, speed=s.speed)
    def resume(s): s.paused.set(); s._publish('control', paused=False, speed=s.speed)
    def set_speed(s, v):
        if v in SPEEDS: s.speed = v; s._publish('control', paused=not s.paused.is_set(), speed=v)

    def close(s):
        with s.cond: s.closed = True; s.cond.notify_all()
        s.paused.set()

    # ---------- messages ----------
    def _publish(s, kind, to=None, **body):
        with s.cond:
            s.seq += 1; s.msgs.append(dict(body, type=kind, seq=s.seq, to=to))
            if len(s.msgs) > 400: s.msgs = s.msgs[-200:]          # subscribers only ever need the latest state
            s.cond.notify_all()

    def since(s, seq, timeout=15.0, seat=None):
        """Messages for `seat` after `seq`, waiting up to `timeout` for one. A late subscriber gets the latest state first.
        Online, `seat` must be the subscriber's own seat: messages addressed to the other seat are never returned."""
        mine = lambda m: m.get('to') is None or m.get('to') == seat
        with s.cond:
            end = time.time() + timeout
            while not any(m['seq'] > seq and mine(m) for m in s.msgs) and not s.closed and time.time() < end:
                s.cond.wait(max(0.05, end - time.time()))
            out = [m for m in s.msgs if m['seq'] > seq and mine(m)]
            if seq == 0 and out:                           # joining: the newest state (and a pending decision) is enough
                last = [m for m in out if m['type'] in ('state', 'over')][-1:]
                dec = [m for m in out if m['type'] == 'decision' and s.pending is not None and m['decision']['id'] == s.pending['id']]
                out = sorted(last + dec, key=lambda m: m['seq'])
            return [{k: v for k, v in m.items() if k != 'to'} for m in out]


class Registry:
    def __init__(s): s.matches = {}; s.lock = threading.Lock()

    def add(s, m):
        with s.lock:
            now = time.time()
            for old in [x for x in s.matches.values() if x.closed or now - x.started > 6 * 3600
                        or (getattr(x, 'closed_at', None) and now - x.closed_at > 600)]:    # finished online matches stay 10 min
                s.matches.pop(old.id, None); old.close()
            s.matches[m.id] = m
        return m.start()

    def get(s, mid): return s.matches.get(mid)

    def close(s, mid):
        m = s.matches.pop(mid, None)
        if m: m.close()
