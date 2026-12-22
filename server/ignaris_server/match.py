"""A match: one engine Game running in its own thread, with the people and bots in its seats, and a stream of messages out.

Every mode uses the same engine and this same class (one rules implementation for all modes):
  solo     a person (seat 0) against a bot (seat 1)
  watch    a bot against a bot, watched (pause, resume, speed, restart)
  online   (Phase 7) two people, each through a RemoteSeat on a network connection

Messages (plain JSON, numbered by `seq`) go to subscribers, each of which sees the table from one seat (or 'all' when watching):
  {type:'state', view, action?}        the table changed (action: what a bot just chose, in words)
  {type:'decision', decision}           a person must choose: the engine's legal options and their view
  {type:'over', view}                   the game ended
  {type:'error', message}
"""
import copy, itertools, random, threading, time, traceback

from .engine import Game, BOTS, engine
from .seat import RemoteSeat, Abort, describe
from .view import view

DIFFICULTY = {'easy': 'greedy', 'normal': 'careful', 'hard': 'spike'}       # the playtester's bots, weakest to strongest
SPEEDS = {'slow': 1.6, 'normal': 0.9, 'fast': 0.35, 'instant': 0.0}           # seconds a bot's choice stays on screen

_ids = itertools.count(1)


class Paced:
    """Wraps a playtester bot: it decides exactly as it would on its own, and the match shows each choice before it happens."""

    def __init__(s, bot, match, seat):
        s.bot, s.match, s.seat = bot, match, seat
        s.name = getattr(bot, 'name', 'bot')

    def __deepcopy__(s, memo):          # lookahead bots copy the game and then replace its seats: give them a plain bot
        return copy.deepcopy(s.bot, memo)

    def _show(s, g, p, choice, what):
        if choice is None or (isinstance(choice, tuple) and choice and choice[0] == 'end'): return
        s.match.after_bot(g, p, describe(g, p, choice)['label'], what)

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
        if a is not None: s.match.after_bot(g, p, f'Counter Summon {g.P[p].hand[a].d["name"]}', 'counter')
        return a


class Person(RemoteSeat):
    def __deepcopy__(s, memo): return BOTS['careful']()       # a lookahead bot imagines the person playing as Careful


class Match:
    def __init__(s, mode, decks, bots=('careful', 'careful'), names=('Player 1', 'Player 2'), seed=None, first=None,
                 speed='normal', manual_charge=False):
        s.id = f'm{next(_ids)}'; s.mode = mode; s.decks = [list(d) for d in decks]; s.bot_names = list(bots); s.names = list(names)
        s.seed = seed if seed is not None else random.randrange(1 << 30); s.first = first; s.manual_charge = manual_charge
        s.speed = speed; s.paused = threading.Event(); s.paused.set()          # set = running
        s.cond = threading.Condition(); s.msgs = []; s.seq = 0; s.closed = False
        s.pending = None; s.answers = {}; s.thread = None; s.g = None; s.started = time.time()

    # ---------- seats ----------
    def people(s): return [0] if s.mode == 'solo' else []

    def _seats(s):
        seats = []
        for p in (0, 1):
            if p in s.people():
                seats.append(Person(ask=lambda dec, p=p: s._ask(p, dec), manual_charge=s.manual_charge))
            else:
                seats.append(Paced(BOTS[s.bot_names[p]](), s, p))
        return seats

    # ---------- running ----------
    def start(s):
        s.thread = threading.Thread(target=s._run, daemon=True, name=s.id); s.thread.start(); return s

    def _run(s):
        try:
            g = s.g = Game(s.decks, s._seats(), seed=s.seed, first=s.first, trace=True, max_turns=200)
            s._publish('state', view=s._view(g), action=None)
            g.play()
            s._publish('over', view=s._view(g), winner=g.winner, reason=g.reason)
        except Abort: pass
        except Exception as e:                       # noqa: BLE001  (report anything to the client rather than hang)
            traceback.print_exc(); s._publish('error', message=f'{type(e).__name__}: {e}')

    def _view(s, g): return dict(view(g, 'all' if s.mode == 'watch' else 0), names=s.names, mode=s.mode)

    def after_bot(s, g, p, label, what):
        """A bot chose something: show the table and the choice, then wait so it can be seen (and honour pause)."""
        if s.closed: raise Abort()
        s._publish('state', view=s._view(g), action=dict(seat=p, label=label, what=what))
        delay = SPEEDS.get(s.speed, 0.9) * (1.0 if s.mode == 'watch' else 0.8)
        end = time.time() + delay
        while True:
            if s.closed: raise Abort()
            if not s.paused.is_set(): s.paused.wait(0.2); continue
            left = end - time.time()
            if left <= 0: break
            time.sleep(min(left, 0.1))

    def _ask(s, p, dec):
        """A person must decide: publish the decision and wait for their answer."""
        with s.cond:
            dec['view'] = dict(dec['view'], names=s.names, mode=s.mode)
            s.pending = dict(dec, id=s.seq + 1, names=s.names, mode=s.mode); s.answers.pop(p, None)
        s._publish('decision', decision=s.pending)
        with s.cond:
            while p not in s.answers:
                if s.closed: raise Abort()
                s.cond.wait(0.5)
            s.pending = None
            return s.answers.pop(p)

    def answer(s, p, decision_id, index):
        with s.cond:
            if s.pending is None or s.pending['id'] != decision_id: return False
            if not isinstance(index, int) or not 0 <= index < len(s.pending['options']): return False
            s.answers[p] = index; s.cond.notify_all(); return True

    # ---------- controls ----------
    def pause(s): s.paused.clear(); s._publish('control', paused=True, speed=s.speed)
    def resume(s): s.paused.set(); s._publish('control', paused=False, speed=s.speed)
    def set_speed(s, v):
        if v in SPEEDS: s.speed = v; s._publish('control', paused=not s.paused.is_set(), speed=v)

    def close(s):
        with s.cond: s.closed = True; s.cond.notify_all()
        s.paused.set()

    # ---------- messages ----------
    def _publish(s, kind, **body):
        with s.cond:
            s.seq += 1; s.msgs.append(dict(body, type=kind, seq=s.seq))
            if len(s.msgs) > 400: s.msgs = s.msgs[-200:]          # subscribers only ever need the latest state
            s.cond.notify_all()

    def since(s, seq, timeout=15.0):
        """Messages after `seq`, waiting up to `timeout` for one. A late subscriber gets the latest state first."""
        with s.cond:
            if not any(m['seq'] > seq for m in s.msgs) and not s.closed: s.cond.wait(timeout)
            out = [m for m in s.msgs if m['seq'] > seq]
            if seq == 0 and out:                           # joining: the newest state (and a pending decision) is enough
                last = [m for m in out if m['type'] in ('state', 'over')][-1:]
                dec = [m for m in out if m['type'] == 'decision' and s.pending is not None and m['decision']['id'] == s.pending['id']]
                out = sorted(last + dec, key=lambda m: m['seq'])
            return out


class Registry:
    def __init__(s): s.matches = {}; s.lock = threading.Lock()

    def add(s, m):
        with s.lock:
            for old in [x for x in s.matches.values() if x.closed or time.time() - x.started > 6 * 3600]: s.matches.pop(old.id, None)
            s.matches[m.id] = m
        return m.start()

    def get(s, mid): return s.matches.get(mid)

    def close(s, mid):
        m = s.matches.pop(mid, None)
        if m: m.close()
