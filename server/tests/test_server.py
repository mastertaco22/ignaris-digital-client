"""End-to-end check of the match server over HTTP: a person (random legal choices) plays full games against each difficulty,
and a bot battle runs with pause and resume. Run: python server/tests/test_server.py"""
import json, os, random, subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def call(port, path, body=None, method=None):
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=None if body is None else json.dumps(body).encode(),
                                 method=method or ('POST' if body is not None else 'GET'), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read())


def events(port, mid):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/match/{mid}/events?after=0', timeout=120) as r:
        for line in r:
            line = line.decode()
            if line.startswith('data: '): yield json.loads(line[6:])


def play_solo(port, difficulty, seed):
    rng = random.Random(seed); mid = call(port, '/api/match', dict(mode='solo', difficulty=difficulty, speed='instant', seed=seed, manualCharge=seed % 2 == 0))['id']
    n = 0
    for m in events(port, mid):
        if m['type'] == 'decision':
            d = m['decision']; v = d['view']; opp = v['players'][1]
            assert opp['hand'] is None and all(sl['up'] or sl['card'] is None for p in v['players'] for sl in p['life']), 'hidden info leaked'
            k = len(d['options']); i = rng.randrange(k - 1) if d['what'] in ('main', 'strike') and k > 1 and rng.random() < .85 else rng.randrange(k)
            assert call(port, f'/api/match/{mid}/answer', dict(decision=d['id'], index=i))['ok']; n += 1
        elif m['type'] == 'state':
            assert m['view']['players'][1]['hand'] is None, 'bot hand visible in solo'
        elif m['type'] == 'error': raise AssertionError(m['message'])
        elif m['type'] == 'over': return m['winner'], m['reason'], n, m['view']['turn']


def turn_rules():
    """The first player never attacks on turn 1, and a person always gets their Main Phase, even with nothing to play."""
    sys.path.insert(0, os.path.join(HERE, '..'))
    import importlib
    from ignaris_server.match import Shown
    from ignaris_server.engine import engine as E, rules_name
    bots = importlib.import_module(E.__name__.rsplit('.', 1)[0] + '.bots') if '.' in E.__name__ else importlib.import_module('bots')
    starters = json.load(open(os.path.join(HERE, '..', 'data', 'starter_decks.json'), encoding='utf-8'))
    decks = [[rules_name(n) for n, k in d['cards'].items() for _ in range(k)] for d in starters]
    for seed in range(60):
        g = Shown([decks[seed % len(decks)], decks[(seed + 1) % len(decks)]], [bots.CarefulBot(), bots.CarefulBot()], seed=seed)
        log = []; g.ev = lambda m, log=log, g=g: log.append((g.turn_count, m)); g.play()
        assert not any(t == 1 and ' attacks ' in m for t, m in log), f'seed {seed}: the first player attacked on turn 1'
    class Person(bots.CarefulBot):
        interactive = True
        def __init__(s): super().__init__(); s.asked = []
        def main(s, g, p, acts): s.asked.append(g.turn_count); return ('end',)
        def strike(s, g, p, acts): return ('end',)
        def pick(s, g, p, kind, options, key=None): return options[0]
        def mulligan(s, g, p): return False
    high = next(n for n, d in E.DEFS.items() if d['type'] in ('BEAST', 'WARRIOR', 'LORD') and (d.get('level') or 0) >= 9)
    me = Person(); g = Shown([['Sparr'] * 20 + [high] * 30, decks[0]], [me, bots.CarefulBot()], seed=3, first=1, max_turns=8)
    g.shown = lambda g, w: None; g.play()
    assert me.asked == [2, 4, 6, 8], f'a person with nothing to play was not asked every turn: {me.asked}'
    print('turn rules: no attack on the first turn in 60 games; a person with nothing to play still gets every Main Phase')


def main():
    exe = os.environ.get('IGNARIS_SERVER_EXE')       # test the packaged server (PyInstaller build) in place of the source
    p = subprocess.Popen([exe, '0'] if exe else [sys.executable, os.path.join(HERE, '..', 'run_server.py'), '0'], stdout=subprocess.PIPE, text=True)
    port = int(p.stdout.readline().split()[1])
    try:
        print('cards:', len(call(port, '/api/catalog')['cards']), '| starters:', [d['name'] for d in call(port, '/api/decks')['starters']])
        for i, diff in enumerate(['easy', 'normal', 'hard', 'normal']):
            t = time.time(); w, r, n, turns = play_solo(port, diff, i)
            print(f'solo vs {diff}: winner seat {w} ({r}) after {turns} turns, {n} decisions answered, {time.time() - t:.1f}s')
        mid = call(port, '/api/match', dict(mode='watch', bots=['hard', 'easy'], speed='fast'))['id']
        seen = []; t0 = time.time()
        def ctl():
            time.sleep(1.0); call(port, f'/api/match/{mid}/control', dict(action='pause')); time.sleep(1.5)
            call(port, f'/api/match/{mid}/control', dict(action='speed', speed='instant')); call(port, f'/api/match/{mid}/control', dict(action='resume'))
        threading.Thread(target=ctl, daemon=True).start()
        for m in events(port, mid):
            seen.append(m['type'])
            if m['type'] == 'over': print(f"bot battle: winner seat {m['winner']} ({m['reason']}), {seen.count('state')} states, {time.time() - t0:.1f}s, controls {seen.count('control')}"); break
            if m['type'] == 'error': raise AssertionError(m['message'])
        turn_rules()
        print('all server checks passed')
    finally: p.terminate()


if __name__ == '__main__':
    main()
