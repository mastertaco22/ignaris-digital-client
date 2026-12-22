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
        print('all server checks passed')
    finally: p.terminate()


if __name__ == '__main__':
    main()
