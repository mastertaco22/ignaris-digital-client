"""Card effects programmed on this PC.

The Studio's "Program with Claude" button opens Claude in a terminal in the effects folder (data folder/effects). Claude writes
one Python file per card there, and this module loads those files and plays them in every test, with no new app build.
The guide Claude follows (written into the folder as CLAUDE.md) describes the hooks a file can define; see guide() below.
"""
import os, re, sys, glob, json, shutil, traceback, importlib.util, random, time, copy
# engine, fx and textfx import this module: import them inside functions

MODS = {}            # card name -> loaded module
FILES = {}           # file name -> dict(file, card, wording, error)
ERRORS = {}          # card name -> dict(count, hook, last): errors raised by a file's code during games (this process)
USES = {}            # card name -> {hook: times it ran}
PATCHES = []         # (card, object, attribute, original value) set by api.patch
SIG = [None]
LOOK = [0]           # > 0 while a bot looks ahead in a copy of the game
_GONE = object()
CX = dict(any=False, stat=False)       # any card played from a file here, and any always-on stat bonuses


def folder():
    d = os.environ.get('IGNARIS_DATA')
    return os.path.join(d, 'effects') if d else None


def signature():
    f = folder()
    if not f or not os.path.isdir(f): return ()
    out = []
    for p in sorted(glob.glob(os.path.join(f, '*.py'))):
        try: out.append((os.path.basename(p), os.path.getmtime(p), os.path.getsize(p)))
        except OSError: pass
    return tuple(out)


def stale(): return signature() != SIG[0]


# ---------------------------------------------------------------- what a file can use for new mechanics
class Api:
    """Passed to a file's setup(api). For new mechanics that the hooks do not cover: wrap a function of the engine.
    api.patch(engine.Game, 'hp', lambda original, g, e: original(g, e) + ...) replaces Game.hp with a function that gets the
    original first. Patches are undone when the files are reloaded. Only change the rules while your card is in play
    (api.in_play(g, 'Card name')), so games without it are unchanged."""

    def __init__(s, card): s.card = card

    def patch(s, obj, attr, wrapper):
        orig = getattr(obj, attr); card = s.card

        def run(*a, **k):
            try: return wrapper(orig, *a, **k)
            except Exception: _err(card, f'patch {attr}'); return orig(*a, **k)
        own = attr in vars(obj)                                                 # restore exactly: put back, or remove an inherited override
        PATCHES.append((card, obj, attr, vars(obj)[attr] if own else _GONE))
        setattr(obj, attr, run)
        return run

    @staticmethod
    def in_play(g, name):
        """Is an Entity called name on either field (and its effect on)?"""
        import fx
        return any(x.d['name'] == name and fx.active(x) for q in (0, 1) for x in g.P[q].field)

    @staticmethod
    def state(g):
        """A dict kept with the game (copied with it when the bots look ahead). Keep any memory your effect needs here."""
        if not hasattr(g, 'cx'): g.cx = {}
        return g.cx


def unpatch(card=None):
    for i in range(len(PATCHES) - 1, -1, -1):
        c, obj, attr, orig = PATCHES[i]
        if card is not None and c != card: continue
        if orig is _GONE: delattr(obj, attr)
        else: setattr(obj, attr, orig)
        PATCHES.pop(i)


# ---------------------------------------------------------------- loading
def load():
    """(Re)load every effect file. Bad files are reported, never fatal."""
    unpatch(); MODS.clear(); FILES.clear(); ERRORS.clear(); USES.clear()
    SIG[0] = signature(); f = folder(); nb = sys.dont_write_bytecode; sys.dont_write_bytecode = True     # no __pycache__ in the folder
    try: _load_files(f)
    finally: sys.dont_write_bytecode = nb


def _load_files(f):
    for name, _, _ in SIG[0]:
        if name.startswith('_'): continue
        info = dict(file=name, card=None, wording=None, error=None)
        FILES[name] = info
        try:
            spec = importlib.util.spec_from_file_location('ignaris_effect_' + re.sub(r'\W', '_', name[:-3]), os.path.join(f, name))
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            card = getattr(m, 'CARD', None); w = getattr(m, 'WORDING', None)
            if not isinstance(card, str) or not card.strip(): raise ValueError('the file needs CARD = "Card name"')
            if not isinstance(w, str) or not w.strip(): raise ValueError('the file needs WORDING = "the card\'s effect text, exactly as written"')
            info.update(card=card, wording=w)
            if card in MODS: raise ValueError(f'{card} is already programmed in {MODS[card].__file__ and os.path.basename(MODS[card].__file__)}')
            MODS[card] = m
            if hasattr(m, 'setup'):
                try: m.setup(Api(card))
                except Exception: unpatch(card); MODS.pop(card, None); raise
        except Exception as ex:
            info['error'] = ''.join(traceback.format_exception_only(type(ex), ex)).strip()
            info['trace'] = traceback.format_exc(limit=4)


def module_for(d):
    """The loaded module for this card, if it was written for the card's current wording."""
    m = MODS.get(d.get('name'))
    if m is None: return None
    import textfx
    return m if textfx.same_words(m.WORDING, d.get('effect') or '') else None


def file_of(name):
    return next((i for i in FILES.values() if i['card'] == name), None) or next((i for i in FILES.values() if i['file'][:-3].lower() == _slug(name)), None)


def _slug(name): return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_') or 'card'


def assign(defs):
    """Called while the card tables are rebuilt: mark the cards played from a file here (d['cfx'] = card name)."""
    if stale(): load()
    CX['any'] = CX['stat'] = False
    for n, d in defs.items():
        d['cfx'] = None


def apply(d):
    """True if d is now played from its file (it is marked)."""
    m = module_for(d)
    if m is None: return False
    d['cfx'] = d['name']; CX['any'] = True
    if hasattr(m, 'atk_bonus') or hasattr(m, 'hp_bonus'): CX['stat'] = True
    return True


# ---------------------------------------------------------------- calling a file's code safely
def _err(card, hook):
    e = ERRORS.setdefault(card, dict(count=0, hook=hook, last=''))
    e['count'] += 1; e['hook'] = hook; e['last'] = traceback.format_exc(limit=6)


def call(card, hook, *a, default=None):
    m = MODS.get(card); f = getattr(m, hook, None) if m is not None else None
    if f is None: return default
    if not LOOK[0]: u = USES.setdefault(card, {}); u[hook] = u.get(hook, 0) + 1     # not counted while a bot tries a move in a copy
    try: return f(*a)
    except Exception: _err(card, hook); return default


def has(card, hook): m = MODS.get(card); return m is not None and hasattr(m, hook)


def _fx():
    import fx
    return fx


def fire(g, p, e, hook, *a):
    """A self event on Entity e (summoned, slain, slays, attacks, mutated, revived)."""
    c = e.d.get('cfx')
    if c: call(c, hook, g, p, e, *a)


def everyone(g, hook, *a, only=None):
    """A watching event: every active Entity played from a file here, on both fields (only: one player)."""
    fx = _fx()
    if getattr(g, '_cxdepth', 0) >= 4: return              # an effect that triggers itself: stop runaway chains
    g._cxdepth = getattr(g, '_cxdepth', 0) + 1
    try:
        for q in (0, 1) if only is None else (only,):
            for x in list(g.P[q].field):
                c = x.d.get('cfx')
                if c and has(c, hook) and x in g.P[q].field and fx.active(x): call(c, hook, g, q, x, *a)
    finally: g._cxdepth -= 1


def dyn(g, e, stat):
    """Always-on ATK / HP bonuses (atk_bonus / hp_bonus) from cards on the field, and from Symbiotes attached to them."""
    hook = stat + '_bonus'; fx = _fx(); v = 0
    for q in (0, 1):
        for x in g.P[q].field:
            if not fx.active(x): continue
            c = x.d.get('cfx')
            if c and has(c, hook): v += call(c, hook, g, q, x, e, default=0) or 0
            for sc in x.syms:
                c = sc.d.get('cfx')
                if c and has(c, hook): v += call(c, hook, g, q, x, e, default=0) or 0
    return v


def _plain(v):
    if v is None or isinstance(v, (bool, int, float, str)): return True
    if isinstance(v, tuple): return all(_plain(x) for x in v)
    return False


# ---------------------------------------------------------------- abilities
def abilities(g, p, phase):
    fx = _fx(); P = g.P[p]; out = []
    for i, e in enumerate(P.field):
        c = e.d.get('cfx')
        if not c or not has(c, 'abilities') or not fx.active(e): continue
        if e.used.get('cx#') == (g.turn_count, 12): continue                     # safety: 12 uses a turn at most
        for ch in call(c, 'abilities', g, p, e, phase, default=[]) or []:
            if not _plain(ch):
                ERRORS.setdefault(c, dict(count=0, hook='abilities', last=''))
                ERRORS[c].update(count=ERRORS[c]['count'] + 1, hook='abilities', last=f'abilities() returned {ch!r}: a choice must be plain values (numbers, text, tuples of them), e.g. field positions, never Entity objects')
                continue
            out.append(('ab', 'custom', i, ch))
    for zone, cards in (('hand', P.hand), ('gy', P.gy)):
        seen = set()
        for k, card in enumerate(cards):
            c = card.d.get('cfx')
            if not c or c in seen or not has(c, 'card_abilities'): continue
            seen.add(c)                                                          # one copy offers the abilities
            for ch in call(c, 'card_abilities', g, p, card, zone, phase, default=[]) or []:
                if _plain(ch): out.append(('ab', 'cardx', zone, k, ch))
    return out


def _uses(g, e):
    t, n = e.used.get('cx#', (None, 0))
    e.used['cx#'] = (g.turn_count, (n if t == g.turn_count else 0) + 1)


def use(g, p, a):
    P = g.P[p]
    if a[1] == 'custom':
        e = P.field[a[2]]; c = e.d.get('cfx'); _uses(g, e)
        g.ev(f'  P{p} uses {e.label}\'s ability'); call(c, 'use', g, p, e, a[3])
    else:
        zone, k, ch = a[2], a[3], a[4]; card = (P.hand if zone == 'hand' else P.gy)[k]
        g.ev(f'  P{p} uses {card.d["name"]}\'s ability ({"hand" if zone == "hand" else "Graveyard"})')
        call(card.d['cfx'], 'use_card', g, p, card, zone, ch)


def _copy(g):
    from engine import DEFS
    c = copy.deepcopy(g, {id(d): d for d in DEFS.values()}); c.trace = False; c.log = []; return c


def _gain(g, p, act):
    """How much better player p's position is after act(copy of the game) than before (looked at in a copy)."""
    import bots
    LOOK[0] += 1
    try:
        c = _copy(g); before = bots.position(c, p); act(c)
        return bots.position(c, p) - before
    except Exception: return 0
    finally: LOOK[0] -= 1


def _score(d): return 10 + 3 * d if d > 0.3 else 0


def worth(g, p, a):
    """How much a bot wants to use a custom ability: the file's worth(), or what it does to the position in a copy of the game."""
    P = g.P[p]
    if a[1] == 'custom':
        e = P.field[a[2]]; c = e.d.get('cfx')
        if has(c, 'worth'): return call(c, 'worth', g, p, e, a[3], default=0) or 0
    else:
        card = (P.hand if a[2] == 'hand' else P.gy)[a[3]]; c = card.d['cfx']
        if has(c, 'card_worth'): return call(c, 'card_worth', g, p, card, a[2], a[4], default=0) or 0
    return _score(_gain(g, p, lambda w: use(w, p, a)))


# ---------------------------------------------------------------- Runes and Counter Summons
def can_cast(g, p, d):
    c = d.get('cfx')
    if not has(c, 'cast'): return False
    if not has(c, 'can_cast'): return True
    from engine import Card
    card = next((x for x in g.P[p].hand if x.d is d), None) or Card(d, 0, p)
    return bool(call(c, 'can_cast', g, p, card, default=True))


def cast(g, p, card):
    """Returns 'gy' when the Rune goes to the Graveyard (the default); anything else: the file put it somewhere itself."""
    r = call(card.d['cfx'], 'cast', g, p, card)
    return 'gy' if r in (None, 'gy') else r


def cast_worth(g, p, card):
    c = card.d['cfx']
    if has(c, 'cast_worth'): return call(c, 'cast_worth', g, p, card, default=0) or 0
    i = g.P[p].hand.index(card) if card in g.P[p].hand else None
    if i is None: return 0
    return _score(_gain(g, p, lambda w: _fx().cast_rune(w, p, w.P[p].hand[i])))


def responses(g, vp, atts, tgt):
    """Counter Summon Runes from files here that answer this attack: ('cx', hand index)."""
    V = g.P[vp]; out = []
    for i, c in enumerate(V.hand):
        d = c.d; k = d.get('cfx')
        if not k or d['type'] != 'RUNE' or (d['level'] or 0) > g.lvl(vp) or not has(k, 'respond'): continue
        if has(k, 'respond_ok') and not call(k, 'respond_ok', g, vp, c, list(atts), tgt, default=False): continue
        out.append(('cx', i))
    return out


def respond(g, vp, card, atts, tgt):
    return call(card.d['cfx'], 'respond', g, vp, card, list(atts), tgt)


def respond_worth(g, vp, card, atts, tgt):
    c = card.d['cfx']
    if has(c, 'respond_worth'): return call(c, 'respond_worth', g, vp, card, list(atts), tgt, default=0) or 0
    return 20


def counter_ok(g, o, card):
    c = card.d.get('cfx')
    return bool(c) and has(c, 'counter_ok') and bool(call(c, 'counter_ok', g, o, card, default=False))


# ================================================================ the folder Claude works in
INSTRUCTION = 'Program the card effects listed in TODO.md. Follow CLAUDE.md, and run the check it describes until every card passes.'


def exe_command():
    """How to start this playtester from a terminal, for the check."""
    if getattr(sys, 'frozen', False): return [sys.executable]
    return [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sidecar.py')]


def find_claude():
    p = shutil.which('claude')
    if p: return p
    home = os.environ.get('USERPROFILE') or os.path.expanduser('~')
    for c in (os.path.join(home, '.local', 'bin', 'claude.exe'), os.path.join(home, '.local', 'bin', 'claude')):
        if os.path.exists(c): return c
    return None


def _env_path(p):
    """Write a Windows path in a .cmd file with %USERPROFILE% / %LOCALAPPDATA% in place of the user's folder (names with accents survive)."""
    for v in ('LOCALAPPDATA', 'USERPROFILE'):
        b = os.environ.get(v)
        if b and p.lower().startswith(b.lower().rstrip('\\') + '\\'): return f'%{v}%' + p[len(b.rstrip('\\')):]
    return p


def _write(path, text, cmd=False):
    if cmd and os.name == 'nt':
        data = text.replace('\n', '\r\n').encode('mbcs', errors='replace')
        open(path, 'wb').write(data)
    else: open(path, 'w', encoding='utf-8', newline='\n').write(text)


def todo_cards(names=None):
    """The cards to program: the given names, or every card whose effect is not played yet (can't read / old)."""
    import cardlib
    lib = cardlib.library()
    pick = [x for x in lib['cards'] if (x['card']['name'] in names if names else x['effect'] in ('missing', 'old'))]
    return pick


def prepare(names=None):
    """Write CLAUDE.md, TODO.md, the engine source and the check scripts into the effects folder. Returns what was written."""
    f = folder()
    if not f: raise ValueError('no data folder')
    os.makedirs(f, exist_ok=True)
    cards = todo_cards(names)
    if not cards: raise ValueError('Every card effect is already played. Nothing to program.')
    src = os.path.join(f, '_source'); os.makedirs(src, exist_ok=True)
    import assets
    for n, t in (getattr(assets, 'SOURCES', None) or _sources_here()).items(): _write(os.path.join(src, n), t)
    import cardlib
    allc = [x['card'] for x in cardlib.library()['cards']]
    _write(os.path.join(f, '_cards.json'), json.dumps(allc, indent=1, ensure_ascii=False))
    _write(os.path.join(f, 'TODO.md'), _todo_md(cards))
    _write(os.path.join(f, 'CLAUDE.md'), guide())
    exe = exe_command()
    if os.name == 'nt':
        line = ' '.join(f'"{_env_path(x)}"' for x in exe)
        _write(os.path.join(f, 'check.cmd'), f'@echo off\nset PYTHONIOENCODING=utf-8\n{line} --data "%~dp0.." --check-effects %*\n', cmd=True)
        _write(os.path.join(f, 'run.cmd'), f'@echo off\nset PYTHONIOENCODING=utf-8\n{line} --data "%~dp0.." --python %*\n', cmd=True)
    else:
        line = ' '.join(f'"{x}"' for x in exe)
        for n, flag in (('check.sh', '--check-effects'), ('run.sh', '--python')):
            p = os.path.join(f, n); _write(p, f'#!/bin/sh\ncd "$(dirname "$0")"\nexec {line} --data "$(pwd)/.." {flag} "$@"\n'); os.chmod(p, 0o755)
    cl = find_claude(); launcher = None
    if cl:
        if os.name == 'nt':
            launcher = os.path.join(f, 'program-effects.cmd')
            _write(launcher, '@echo off\ncd /d "%~dp0"\ntitle Ignaris Card Studio - programming card effects\n'
                   'set ANTHROPIC_API_KEY=\n'                                           # use the Claude subscription you sign in with
                   f'"{_env_path(cl)}" --permission-mode acceptEdits "{INSTRUCTION}"\n', cmd=True)
        else:
            launcher = os.path.join(f, 'program-effects.sh')
            _write(launcher, f'#!/bin/sh\ncd "$(dirname "$0")"\nunset ANTHROPIC_API_KEY\nexec "{cl}" --permission-mode acceptEdits "{INSTRUCTION}"\n')
            os.chmod(launcher, 0o755)
    return dict(folder=f, cards=[x['card']['name'] for x in cards], claude=cl, launcher=launcher)


def launch(names=None):
    """Prepare the folder and open Claude in a new terminal window there (Windows). Elsewhere, say what to run."""
    r = prepare(names)
    if not r['claude']: return dict(r, started=False, need_install=True)
    if os.name == 'nt':
        os.startfile(r['launcher']); return dict(r, started=True)
    return dict(r, started=False, run=r['launcher'])


def _sources_here():
    here = os.path.dirname(os.path.abspath(__file__)); out = {}
    for n in SOURCE_FILES:
        try: out[n] = open(os.path.join(here, n), encoding='utf-8').read()
        except OSError: pass
    return out


SOURCE_FILES = ('engine.py', 'fx.py', 'textfx.py', 'bots.py', 'custom.py', 'decks.py', 'cardlib.py')


def _todo_md(cards):
    L = ['# Card effects to program', '',
         'Each card below plays wrongly in the playtester: its wording could not be read, or it was reworded after it was programmed.',
         'Write one file per card in this folder (see CLAUDE.md), then run the check until it passes.', '']
    for x in cards:
        c = x['card']; i = file_of(c['name'])
        L.append(f"## {c['name']}")
        L.append(f"- {c['type'].title()}, {str(c.get('rarity') or '').title()}" + (f", level {c['level']}" if c.get('level') is not None else '')
                 + (f", summon cost {c['summon']}" if c.get('summon') else '') + (f", graveyard cost {c['gy_cost']}" if c.get('gy_cost') is not None else '')
                 + (f", {c['atk']} ATK / {c['hp']} HP (weakened {c['hp_weak']})" if c.get('atk') is not None else '')
                 + (f", {c['seals']} seals" if c.get('seals') else ''))
        L.append(f"- Effect: {c['effect']}")
        L.append(f"- Now: {x['effect_note']}")
        if i: L.append(f"- An earlier file exists: {i['file']}" + (f" (error: {i['error']})" if i.get('error') else f" (written for: {i['wording']})"))
        L.append('')
    return '\n'.join(L)


def guide():
    """CLAUDE.md for the effects folder."""
    win = os.name == 'nt'
    chk = 'check.cmd' if win else './check.sh'; run = 'run.cmd' if win else './run.sh'
    return f'''# Programming Ignaris card effects

You are in the effects folder of the Ignaris playtester (part of Ignaris Card Studio), a simulator for the trading card game
Ignaris TCG. Bots play thousands of games with the user's cards to test their balance. Some cards' effects could not be
played: they are listed in TODO.md. Your job: write one Python file per card in THIS folder that plays its effect exactly as
worded, then run the check until it passes. The playtester loads the files straight away (no app rebuild).

Rules for you:
- Only create or edit `<card>.py` files in this folder (lowercase card name, e.g. `vorlakk.py`). Never edit `_source/`,
  `_cards.json`, TODO.md, CLAUDE.md or anything outside this folder: they are rewritten, or they are the app itself.
- Read the reference source before writing: `_source/engine.py` (rules, combat, Life Cards), `_source/fx.py` (every
  programmed card effect: copy its patterns), `_source/textfx.py`, `_source/bots.py`, `_source/custom.py` (the loader
  that calls your file). `_cards.json` lists every card with its stats and wording.
- Play the effect as the wording says. If the wording is ambiguous, pick the most natural reading, say which you chose in
  a comment at the top of the file, and tell the user in your final message.
- New mechanics are allowed: use the hooks below, and setup(api) with api.patch for anything they do not cover.
- Finish by running the check for every card you wrote and fixing everything it reports. End with a short plain-English
  summary for the user (they are not a programmer): what each card now does in the playtester, and anything you were unsure of.

## How to check

From this folder:
- `{chk} <Card name> [<Card name> ...]` loads your files, confirms each card is played from its file, then plays a few
  hundred games with bots and reports how often each hook ran, any errors (with tracebacks), and log lines from a game
  where the effect was used. It ends with PASS or FAIL per card. Quote card names that have spaces.
  {'(In PowerShell: `.\\check.cmd Vorlakk`. In bash: `./check.cmd Vorlakk` or `cmd //c check.cmd Vorlakk`.)' if win else ''}
- `{run} script.py` runs a Python script with the playtester's modules importable (engine, fx, custom, bots...), for
  testing a specific board position. Example script:
  ```python
  import engine, fx, bots
  from engine import Game, DEFS
  deck = ['Sparr'] * 20 + ['Vorlakk'] * 30
  g = Game([deck, deck], [bots.CarefulBot(), bots.CarefulBot()], seed=1, trace=True)
  g.setup()
  # ... put cards on the field with g.summon(0, card), call your hooks, print(g.log)
  ```
  Put such scripts in a `_tests` folder (files starting with `_` are not loaded as effects).

## The game, in brief (see _source/engine.py for the exact rules)

- Two players, 50-card decks, 4 Life Cards each (face down, `g.P[p].life`, a list of `Slot`: `.card`, `.up`, `.chip`).
  A player loses when they have no Life Cards left (or cannot draw).
- Card types: Entities (BEAST, WARRIOR, LORD: level, ATK, HP, weakened HP, Phantom Seals), RUNE (spells), SYMBIOTE
  (attached to an Entity: "mutate"), SPARR (resource). Level comes from Sparr: `P.charged` and `P.exerted`;
  `P.level` = charged - exerted. Weakness cycle: BEAST is weak to WARRIOR, WARRIOR to LORD, LORD to BEAST
  (a weakened Entity uses its weakened HP: `g.weakened(e)`, `g.hp(e)`, `g.atk(e)`).
- A turn: turn start, Main Phase (summon, mutate, play Runes, use abilities), Strike Phase (attacks, abilities), turn end.
  Attacking exerts (taps) the attackers. Attacks target an Entity or a Life Card (only when no defender is open).
- Up to 4 Entities per field (`MAX_FIELD`), hand limit 9.

## The objects

- `g` (engine.Game): `g.P[0]`, `g.P[1]` players; `g.cur` whose turn; `g.turn_count`; `g.rng` (use it for randomness);
  `g.ev("  text")` adds a line to the game log (log what your effect does, starting with two spaces);
  `g.pick(p, 'kind', options, key=...)` lets player p's bot choose (key = how good each option is for p);
  `g.may(p, 'kind', key=...)` a yes/no choice; `g.hp(e)`, `g.atk(e)`, `g.mod(e, atk=, hp=, temp=)` (gain/lose stats;
  temp=True until end of turn), `g.slay(e, by=[...])`, `g.bounce(e)` (to hand), `g.to_gy(e)`, `g.summon(p, card, how)`,
  `g.revive(p, card)`, `g.draw(p, n)`, `g.shatter(vp, slot)`, `g.slots(p)`, `g.lvl(p)`, `g.open_defenders(p)`,
  `g.can_attack(e)`, `g.exert_attackers(p, [e])`, `g.resolve_attack(p, attackers, target)`. `g.once[p]` a set for
  once-per-game keys (e.g. `('MyCard', g.turn_count)` for once per turn per player).
- Player `P = g.P[p]`: `deck` (top = last), `hand`, `gy` (graveyard), `field` (Entities), `life`, `runes` (Runes that stay),
  `charged`, `exerted`, `level`.
- `Card`: `.d` (its definition dict: name, type, rarity, level, atk, hp, hp_weak, seals, effect, summon, gy_cost), `.owner`.
- Entity `e` (engine.Ent): `.d`, `.card`, `.owner`, `.ctrl` (controller), `.label` (card name), `.type`, `.exerted`,
  `.syms` (attached Symbiote cards), `.atk_b`/`.hp_b` (permanent bonuses), `.t_atk`/`.t_hp` (this turn), `.pen`,
  `.used` (a dict: use `e.used[key] = g.turn_count` for once-per-turn), `.turn` (turn it arrived), `.attacked`,
  `.para`, `.blind`, `.prot`, `.fw` (forced weakened). Note: for a card played from your file, `e.name` is `'#Name'`
  (so the built-in code skips it): compare `e.d['name']` or `e.label` instead.
- Helpers in `fx`: `fx.active(e)` (effect not negated), `fx.collect(g, p, pred, n, src='deck'|'gy')` (search cards into
  hand), `fx.val(card.d)` / `fx.evalue(g, e)` (how valuable), `fx.unprot(entities)`, `fx.stay(g, p, card, 'Name')`.

## Your file

```python
CARD = "Vorlakk"                       # the card's exact name
WORDING = "Once per turn, you may ..." # the card's effect text exactly as in TODO.md (the file only plays while it matches)

def summoned(g, p, e, how): ...        # define only the hooks the effect needs
```

`p` is the player who controls the card. Every hook is optional. A hook's errors are caught and reported by the check
(the game goes on), so always run the check.

Self events (the card's own Entity `e`, while its effect is on):
- `summoned(g, p, e, how)` when it is summoned (how: 'hand', 'revive', 'switch', ...). Not while Chamber stops summoning effects.
- `slain(g, p, e, by)` it was slain (already off the field; `by`: the attackers). `slays(g, p, e, victim)` it slew an Entity.
- `attacks(g, p, e, attackers)` it attacks. `mutated(g, p, e)` a Symbiote was attached to it. `revived(g, p, e)`.

Watching events (every one of your cards on either field, `p` = its controller, `e` = it):
- `turn_start(g, p, e, whose)`, `turn_end(g, p, e, whose)` (whose turn it is).
- `any_summoned(g, p, e, x, how)`, `any_slain(g, p, e, x, by)`, `any_changed(g, p, e, x, old_atk, atk_gain, hp_gain)`
  (an Entity x gained or lost stats), `rune_played(g, p, e, who, card)`, `life_shattered(g, p, e, owner, slot)`.

Always-on stats (while it is on the field; also from a Symbiote attached to an Entity on the field, `e` = that Entity):
- `atk_bonus(g, p, e, x)` / `hp_bonus(g, p, e, x)`: extra ATK / HP it gives Entity x right now (x may be e itself). Keep it fast.

Abilities (things the player chooses to do):
- `abilities(g, p, e, phase)` returns the choices available now (phase 'main' or 'strike'), e.g. `[(j, k), ...]`.
  A choice must be plain values (numbers, text, tuples): field/hand positions, never Entity or Card objects.
  Return [] when the ability cannot be used (already used this turn, no target, cost not payable...).
- `use(g, p, e, choice)` does it (pay costs, mark once-per-turn: `e.used['a'] = g.turn_count`, then check it in abilities()).
- `worth(g, p, e, choice)` optional: how much the bot wants it (0 = never; ~20 good; ~40 great). Without it the bot tries
  the choice in a copy of the game and compares the positions, which is usually fine but slower.
- From the hand or Graveyard: `card_abilities(g, p, card, zone, phase)` (zone 'hand' or 'gy'), `use_card(g, p, card, zone, choice)`,
  `card_worth(...)`. Remove the card from its zone yourself when the effect moves it.

Runes (type RUNE):
- `cast(g, p, card)` does the effect; return nothing to send it to the Graveyard, or 'stay' after `fx.stay(g, p, card, 'Name')`
  (an ongoing Rune; undo it in a hook when it ends), or 'gone' if you moved the card yourself.
- `can_cast(g, p, card)` when it may be played (default: always). `cast_worth(g, p, card)` optional bot value.
- Counter Summon answers to an attack: `respond_ok(g, vp, card, attackers, target)`, `respond(g, vp, card, attackers, target)`
  returning None (attack goes on), 'cancel' (attack stopped) or (attackers, new_target); `respond_worth(...)` optional.
  The card has already left the hand and gone to the Graveyard when respond runs.
- Counter Summon on the opponent's turn: `counter_ok(g, o, card)`; when chosen, `cast` runs.

Symbiotes: `attached(g, p, host, card)` when it is attached; `atk_bonus`/`hp_bonus` as above.

New mechanics: `setup(api)` runs once when the file loads. `api.patch(engine.Game, 'can_attack', lambda original, g, e: ...)`
wraps an engine function (the wrapper gets the original first and must call it for every other case). Only change the
rules while your card is in play: `api.in_play(g, CARD)`. `api.state(g)` is a dict saved with the game for any memory the
effect needs (never keep game state in module globals: bots copy games to look ahead).

Look at how similar effects are written in `_source/fx.py` (e.g. Wendimort, Vorlakk, Arantiko, Watunga in abilities() /
do_ability(), summon effects `s_*`, Runes `r_*`) and reuse the same calls, so the bots and rules treat your card the same way.
'''


# ================================================================ the check (run by Claude)
def check(names, games=240):
    """Print a report on the given cards (default: every file here and every card still to program). Returns 0 if all pass."""
    import fx, bots, decks, engine
    from engine import Game, DEFS
    engine.reload_cards()
    out = print
    out('Effect files:')
    if not FILES: out('  (none yet)')
    for i in sorted(FILES.values(), key=lambda i: i['file']):
        out(f"  {i['file']}: " + (f"ERROR {i['error']}\n" + _indent(i.get('trace', '')) if i['error'] else f"card {i['card']}"))
    if not names:
        names = sorted({i['card'] for i in FILES.values() if i['card']} | {x['card']['name'] for x in todo_cards()})
    ok_all = True
    for n in names:
        out(''); out(f'=== {n} ===')
        d = DEFS.get(n)
        if d is None:
            out(f'FAIL: there is no card called {n!r}. Cards: see _cards.json.'); ok_all = False; continue
        i = file_of(n)
        if not i: out('FAIL: no file programs this card yet.'); ok_all = False; continue
        if i['error']: out(f"FAIL: {i['file']} does not load: {i['error']}"); ok_all = False; continue
        if not d.get('cfx'):
            import cardlib
            st, why = cardlib.effect_status(d)
            if st == 'code': out('Note: this card is programmed in the app itself for this wording, so the file is not used.'); continue
            out(f"FAIL: the file's WORDING does not match the card's effect, so it is not used.\n  WORDING: {i['wording']}\n  card:    {d['effect']}")
            ok_all = False; continue
        ERRORS.pop(n, None); USES.pop(n, None)
        crashes = []; t0 = time.time(); sample = None; played = 0
        kinds = [('careful', 'careful'), ('greedy', 'random'), ('random', 'careful'), ('random', 'random')]
        for k in range(games):
            rng = random.Random(1000 + k)
            base = decks.random_deck(rng, runes=6)
            deck = decks.force_card(base, n, rng)
            other = decks.force_card(decks.random_deck(rng, runes=6), n, rng) if k % 3 == 0 else base
            b0, b1 = kinds[k % len(kinds)]
            trace = sample is None
            g = Game([deck, other], [bots.BOTS[b0](), bots.BOTS[b1]()], seed=k, trace=trace, max_turns=120)
            before = _acted(n)
            try: g.play(); played += 1
            except Exception: crashes.append(traceback.format_exc(limit=8))
            if trace and _acted(n) > before: sample = g.log
            if time.time() - t0 > 90: out(f'(stopped after {k + 1} games: 90 s)'); break
        # one look-ahead bot game, so worth() and copies of the game are exercised too
        try:
            rng = random.Random(7); deck = decks.force_card(decks.random_deck(rng, runes=6), n, rng)
            Game([deck, deck], [bots.BOTS['planner'](), bots.BOTS['careful']()], seed=7, max_turns=60).play()
        except Exception: crashes.append('With the look-ahead bot:\n' + traceback.format_exc(limit=8))
        u = USES.get(n, {}); e = ERRORS.get(n)
        out(f'{played} games played ({time.time() - t0:.0f} s). Hooks run: ' + (', '.join(f'{h} x{c}' for h, c in sorted(u.items())) or 'none'))
        bad = False
        if e:
            bad = True; out(f"ERRORS: {e['count']} in {e['hook']}. Last one:\n{_indent(e['last'])}")
        if crashes:
            bad = True; out(f'GAME CRASHES: {len(crashes)}. First one:\n{_indent(crashes[0])}')
        if not _acted(n) and not any(u.get(h) for h in ('atk_bonus', 'hp_bonus')):
            out('WARNING: the effect never did anything in these games. Check its conditions, or that abilities() offers choices and worth() is above 0.')
        if sample:
            lines = [l for l in sample if n in l or l.startswith('---')]
            idx = [j for j, l in enumerate(lines) if n in l]
            keep = []
            for j in idx[:12]:
                keep += [l for l in lines[max(0, j - 1):j + 2] if l not in keep[-3:]]
            out('Log lines from a game where it was used:'); out(_indent('\n'.join(keep[:40])))
        out('FAIL' if bad else 'PASS'); ok_all = ok_all and not bad
    out(''); out('ALL PASS' if ok_all else 'SOME CARDS FAILED: fix them and run the check again.')
    return 0 if ok_all else 1


ASKS = ('abilities', 'card_abilities', 'can_cast', 'worth', 'card_worth', 'cast_worth', 'respond_ok', 'respond_worth', 'counter_ok',
        'atk_bonus', 'hp_bonus')


def _acted(n): return sum(c for h, c in USES.get(n, {}).items() if h not in ASKS)


def _indent(t): return '\n'.join('    ' + l for l in (t or '').rstrip().splitlines())
