"""Loads the Ignaris rules engine: Ignaris Card Studio's playtester, shipped inside the client in engine/playtester.

The playtester (engine.py, fx.py, bots.py ...) is the single source of truth for the rules; the client has no rules of its
own. Point IGNARIS_ENGINE at another copy (e.g. a Card Studio checkout) to test it.

The cards come from Card Studio too. With the Studio installed, its data folder (card edits synced from The Ultimate Ignaris
Master Sheet, trials, programmed effects) is used as is, read-only. Without it, the client uses the copy of that folder that
ships inside it (server/data/studio, kept up to date by tools/studio_sync), copied into a folder of its own; failing that, its
snapshot of the master sheet (server/data/master_sheet.json), applied with the Studio's own sheet-sync code.
Printed names (spelling) always follow the master sheet; the engine keeps its internal names so programmed effects stay attached.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT = os.path.normpath(os.path.join(HERE, '..', '..', 'engine', 'playtester'))     # the engine shipped inside the client
if getattr(sys, 'frozen', False): DEFAULT = os.path.join(sys._MEIPASS, 'playtester')    # ... and inside the installed app


def engine_dir():
    d = os.environ.get('IGNARIS_ENGINE') or DEFAULT
    if not os.path.exists(os.path.join(d, 'engine.py')):
        raise RuntimeError(f'Ignaris rules engine not found at {d}. It ships in engine/playtester; IGNARIS_ENGINE points at another copy.')
    return d


def ensure_assets(d):
    """engine.py imports assets.py, which the playtester's build_assets.py generates from cards.json and index.html."""
    out = os.path.join(d, 'assets.py')
    shipped = getattr(sys, 'frozen', False) or os.environ.get('IGNARIS_ENGINE_BUILT')                  # the PC installer and the Android app
    if shipped and os.path.exists(out): return                                                      # ship it built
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


SNAPSHOT = os.path.normpath(os.path.join(HERE, '..', 'data', 'master_sheet.json'))
BUNDLE = os.path.normpath(os.path.join(HERE, '..', 'data', 'studio'))          # Card Studio's data folder, as shipped
BUNDLE_FILES = ('card_edits.json', 'card_trials.json', 'card_power.json')


def _install_bundle(data):
    """Copy the shipped Card Studio data (card edits, trials, ratings, programmed effects) into the client's own folder,
    when it changed since the last copy. Effects programmed in the Studio are <card>.py files in effects/."""
    import shutil
    stamp_file = os.path.join(BUNDLE, 'bundle.json'); mine = os.path.join(data, 'bundle.json')
    stamp = open(stamp_file, encoding='utf-8').read() if os.path.exists(stamp_file) else ''
    if stamp and os.path.exists(mine) and open(mine, encoding='utf-8').read() == stamp: return
    for f in BUNDLE_FILES:
        src, dst = os.path.join(BUNDLE, f), os.path.join(data, f)
        if os.path.exists(src): shutil.copyfile(src, dst)
        elif os.path.exists(dst): os.remove(dst)
    fx_src, fx_dst = os.path.join(BUNDLE, 'effects'), os.path.join(data, 'effects')
    os.makedirs(fx_dst, exist_ok=True)
    shipped = {f for f in os.listdir(fx_src) if f.endswith('.py')} if os.path.isdir(fx_src) else set()
    for f in os.listdir(fx_dst):
        if f.endswith('.py') and not f.startswith('_') and f not in shipped: os.remove(os.path.join(fx_dst, f))
    for f in shipped: shutil.copyfile(os.path.join(fx_src, f), os.path.join(fx_dst, f))
    open(mine, 'w', encoding='utf-8').write(stamp)


def client_data_dir():
    """The client's own card folder, used only when Card Studio is not installed on this computer."""
    if os.environ.get('IGNARIS_CLIENT_DATA'): return os.environ['IGNARIS_CLIENT_DATA']
    if sys.platform == 'win32': base = os.environ.get('APPDATA') or os.path.expanduser('~\\AppData\\Roaming')
    elif sys.platform == 'darwin': base = os.path.expanduser('~/Library/Application Support')
    else: base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
    return os.path.join(base, 'Ignaris Digital', 'cards')        # the app's first name: kept so saved decks stay where they are


SOURCE = {}          # where the cards came from: dict(kind='studio'|'snapshot', folder=...)


def load():
    d = engine_dir(); ensure_assets(d)
    # Linked to Card Studio: the engine reads the Studio's card edits, trials, learned ratings and programmed effects from
    # IGNARIS_DATA at import, so every card added or changed in the Studio is in the client too. Read-only: we never write there.
    data = studio_data_dir()
    if os.path.isdir(data): SOURCE.update(kind='studio', folder=data)
    else:
        data = client_data_dir(); os.makedirs(data, exist_ok=True)
        if os.path.exists(os.path.join(BUNDLE, 'card_edits.json')): _install_bundle(data); SOURCE.update(kind='bundle', folder=data)
        else: SOURCE.update(kind='snapshot', folder=data)
    os.environ['IGNARIS_DATA'] = data
    if d not in sys.path: sys.path.insert(0, d)
    import engine, fx, bots, decks          # noqa: E401  (the playtester's own modules)
    if SOURCE['kind'] in ('studio', 'bundle'): bots.load_power(data)
    else: _apply_snapshot(engine)
    if not hasattr(engine.Game, 'choose'):
        raise RuntimeError('This Card Studio playtester is older than the client needs (no Game.choose: a person must make the choices '
                           'the rules give a player). Apply engine-patches/ to it, or update Card Studio.')
    return engine, fx, bots, decks


def _snapshot_tabs():
    try: return json.load(open(SNAPSHOT, encoding='utf-8'))['tabs']
    except (OSError, ValueError, KeyError): return None


def _apply_snapshot(engine):
    """No Card Studio here: make the master-sheet snapshot the card list, exactly as the Studio's Sync button would."""
    import sheetsync
    tabs = _snapshot_tabs(); edits = engine.edits_path()
    if not tabs: return
    if edits and os.path.exists(edits) and os.path.getmtime(edits) >= os.path.getmtime(SNAPSHOT): return
    cards, problems, aliases = sheetsync.from_sheet(tabs); sheetsync.apply(cards); engine.reload_cards()


engine, fx, bots, decks = load()


# ---------------------------------------------------------------- printed names (The Ultimate Ignaris Master Sheet's spelling)
def _print_names():
    """Engine name -> name as printed on the card. The Studio's sheet sync keeps the engine's spelling for a card it knows
    (Keligrin) so its programmed effect stays attached; the card itself is printed with the sheet's (Kelegrin)."""
    import sheetsync
    out = {}
    last = (sheetsync.settings().get('last') or {}) if SOURCE['kind'] == 'studio' else {}
    pairs = last.get('aliases')
    if pairs is None:
        tabs = _snapshot_tabs()
        pairs = sheetsync.from_sheet(tabs)[2] if tabs else []
    for sheet_name, engine_name in pairs: out[engine_name] = sheetsync.nice_name(sheet_name)
    return out


PRINT = _print_names()


def printed(name):
    """The card's name as printed (master sheet spelling)."""
    return PRINT.get(name, name)


def rules_name(name):
    """A card name as a player or decklist writes it (printed spelling, any case) -> the engine's name, or None."""
    k = str(name).strip().lower()
    for n in engine.DEFS:
        if n.lower() == k or printed(n).lower() == k: return n
    return None


def printed_text(text):
    """Any engine text (a label like 'Jak (Keligrin)', a log line) with the printed spelling of every card name."""
    if not PRINT or not text: return text
    return re.sub(r'\b(' + '|'.join(re.escape(n) for n in sorted(PRINT, key=len, reverse=True)) + r')\b', lambda m: PRINT[m.group(1)], text)


def _edits_stamp():
    fs = [f for f in (engine.edits_path(), engine.trials_path()) if f]
    return tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in fs)


_stamp = [_edits_stamp()]


def refresh_cards():
    """Pick up card edits saved in Card Studio since the last call (no restart). Call between matches, never during one."""
    import custom
    s = _edits_stamp()
    if s == _stamp[0] and not custom.stale(): return False       # custom: effects programmed on the PC (<data>/effects)
    _stamp[0] = s; engine.reload_cards(); PRINT.clear(); PRINT.update(_print_names())
    return True


def card_list():
    """Every card in play: Card Studio's built-in list + its edits + trials, exactly what the playtester uses."""
    return [d for n, d in engine.DEFS.items()]
Game = engine.Game
ENTITY = engine.ENTITY
BOTS = {'spike': bots.SpikeBot, 'careful': bots.CarefulBot, 'greedy': bots.GreedyBot, 'random': bots.RandomBot}
