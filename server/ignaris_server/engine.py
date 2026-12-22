"""Loads the Ignaris rules engine from Ignaris Card Studio's playtester, unchanged.

The playtester (engine.py, fx.py, bots.py ...) is the single source of truth for the rules. This client never copies or
edits it: it puts the playtester folder on sys.path and imports it. Point IGNARIS_ENGINE at another checkout to test it.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'affinity-card-automator', 'playtester'))


def engine_dir():
    d = os.environ.get('IGNARIS_ENGINE') or DEFAULT
    if not os.path.exists(os.path.join(d, 'engine.py')):
        raise RuntimeError(f'Ignaris playtester not found at {d}. Check out affinity-card-automator next to this repo or set IGNARIS_ENGINE.')
    return d


def ensure_assets(d):
    """engine.py imports assets.py, which the playtester's build_assets.py generates from cards.json and index.html."""
    out = os.path.join(d, 'assets.py')
    srcs = [os.path.join(d, f) for f in ('cards.json', 'index.html', 'engine.py', 'fx.py', 'bots.py')]
    if os.path.exists(out) and os.path.getmtime(out) >= max(os.path.getmtime(f) for f in srcs): return
    cwd = os.getcwd()
    try:
        os.chdir(d)
        exec(compile(open('build_assets.py', encoding='utf-8').read(), 'build_assets.py', 'exec'), {'__name__': '__main__'})
    finally: os.chdir(cwd)


def studio_data_dir():
    """The Card Studio playtester's data folder: card_edits.json, card_trials.json, card_power.json and effects/ live here.
    Electron keeps it at <userData>/playtester, with userData named after the product 'Ignaris Card Studio'."""
    if os.environ.get('IGNARIS_DATA'): return os.environ['IGNARIS_DATA']
    if sys.platform == 'win32': base = os.environ.get('APPDATA') or os.path.expanduser('~\\AppData\\Roaming')
    elif sys.platform == 'darwin': base = os.path.expanduser('~/Library/Application Support')
    else: base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
    return os.path.join(base, 'Ignaris Card Studio', 'playtester')


def load():
    d = engine_dir(); ensure_assets(d)
    # Linked to Card Studio: the engine reads the Studio's card edits, trials, learned ratings and programmed effects from
    # IGNARIS_DATA at import, so every card added or changed in the Studio is in the client too. Read-only: we never write there.
    data = studio_data_dir()
    if os.path.isdir(data): os.environ['IGNARIS_DATA'] = data
    if d not in sys.path: sys.path.insert(0, d)
    import engine, fx, bots, decks          # noqa: E401  (the playtester's own modules)
    if os.path.isdir(data): bots.load_power(data)
    return engine, fx, bots, decks


engine, fx, bots, decks = load()


def _edits_stamp():
    fs = [f for f in (engine.edits_path(), engine.trials_path()) if f]
    return tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in fs)


_stamp = [_edits_stamp()]


def refresh_cards():
    """Pick up card edits saved in Card Studio since the last call (no restart). Call between matches, never during one."""
    import custom
    s = _edits_stamp()
    if s == _stamp[0] and not custom.stale(): return False       # custom: effects programmed on the PC (<data>/effects)
    _stamp[0] = s; engine.reload_cards()
    return True


def card_list():
    """Every card in play: Card Studio's built-in list + its edits + trials, exactly what the playtester uses."""
    return [d for n, d in engine.DEFS.items()]
Game = engine.Game
ENTITY = engine.ENTITY
BOTS = {'spike': bots.SpikeBot, 'careful': bots.CarefulBot, 'greedy': bots.GreedyBot, 'random': bots.RandomBot}
