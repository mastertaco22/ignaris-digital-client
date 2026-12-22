"""End-to-end check of online play over HTTP, with two players on two connections:
matchmaking, a private room, a concession, a player who walks away (timeouts), results and ratings, and that neither player
ever receives the other's hidden cards. Also checks a public server refuses the local-only features.
Run: python server/tests/test_online.py"""
import json, os, random, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STARTERS = json.load(open(os.path.join(HERE, '..', 'data', 'starter_decks.json'), encoding='utf-8'))


def call(port, path, body=None, token=None, method=None):
    h = {'Content-Type': 'application/json'}
    if token: h['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=None if body is None else json.dumps(body).encode(),
                                 method=method or ('POST' if body is not None else 'GET'), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')


def events(port, mid, token):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/match/{mid}/events?after=0&token={token}', timeout=120) as r:
        for line in r:
            line = line.decode()
            if line.startswith('data: '): yield json.loads(line[6:])


def polled(port, mid, token):
    """The same messages through the polling endpoint (what a player behind Cloudflare's free tunnel uses)."""
    seq = 0
    while True:
        code, r = call(port, f'/api/match/{mid}/poll?after={seq}&token={token}')
        assert code == 200, (code, r)
        for m in r['messages']:
            seq = max(seq, m['seq']); yield m


def start_server(extra_env):
    env = dict(os.environ, **extra_env)
    p = subprocess.Popen([sys.executable, os.path.join(HERE, '..', 'run_server.py'), '0'], stdout=subprocess.PIPE, text=True, env=env)
    return p, int(p.stdout.readline().split()[1])


class Player:
    """One person at their own computer: plays random legal choices, and checks everything they receive."""

    def __init__(s, port, name, deck, behaviour='play', seed=0, poll=False):
        s.poll = poll; s.port = port; s.deck = deck; s.behaviour = behaviour; s.rng = random.Random(seed)
        code, r = call(port, '/api/online/register', dict(name=name)); assert code == 200, r
        s.token = r['token']; s.profile = r['profile']; s.result = None; s.decisions = 0; s.states = 0; s.err = None

    def status(s): return call(s.port, '/api/online/status', token=s.token)[1]

    def play(s, mid, seat):
        try:
            for m in (polled if s.poll else events)(s.port, mid, s.token):
                v = m.get('view') or (m.get('decision') or {}).get('view')
                if v:
                    assert v['you'] == seat, 'a view for the wrong seat'
                    assert v['players'][1 - seat]['hand'] is None, "the opponent's hand was sent"
                    assert v['players'][seat]['hand'] is not None, 'own hand missing'
                    assert all(sl['up'] or sl['card'] is None for P in v['players'] for sl in P['life']), 'a face-down Life Card was sent'
                if m['type'] == 'state': s.states += 1
                elif m['type'] == 'decision':
                    d = m['decision']; assert d['seat'] == seat, "received the other player's decision"
                    assert d.get('seconds'), 'online decisions carry a time limit'
                    s.decisions += 1
                    if s.behaviour == 'walk-away': continue
                    if s.behaviour == 'concede' and s.decisions >= 4:
                        call(s.port, f'/api/match/{mid}/control', dict(action='concede'), s.token); continue
                    k = len(d['options'])
                    i = s.rng.randrange(k - 1) if d['what'] in ('main', 'strike') and k > 1 and s.rng.random() < .85 else s.rng.randrange(k)
                    code, r = call(s.port, f'/api/match/{mid}/answer', dict(decision=d['id'], index=i), s.token)
                    assert code == 200, (code, r)
                elif m['type'] == 'error': raise AssertionError(m['message'])
                elif m['type'] == 'over': s.result = m; return
        except Exception as e:  # noqa: BLE001
            s.err = e


def wait_match(players, t=10):
    end = time.time() + t
    while time.time() < end:
        st = [p.status() for p in players]
        if all(x['match'] for x in st): return st
        time.sleep(0.2)
    raise AssertionError('no match was made')


def run_match(players, st, label):
    ids = {x['match']['id'] for x in st}; assert len(ids) == 1, 'players were put in different matches'
    seats = sorted(x['match']['seat'] for x in st); assert seats == [0, 1], seats
    mid = ids.pop()
    # someone else cannot read or act in this match
    code, _ = call(players[0].port, f'/api/match/{mid}/answer', dict(decision=1, index=0), OUTSIDER.token); assert code == 403, code
    th = [threading.Thread(target=p.play, args=(mid, x['match']['seat'])) for p, x in zip(players, st)]
    t0 = time.time(); [t.start() for t in th]; [t.join(600) for t in th]
    for p in players:
        if p.err: raise p.err
        assert p.result, 'the match did not end for a player'
    r = players[0].result
    print(f"{label}: winner seat {r['winner']} ({r['reason']}) after {r['view']['turn']} turns, "
          f"{players[0].decisions}+{players[1].decisions} decisions, {time.time() - t0:.1f}s, ratings {r['ratings']}")
    for p in players: call(p.port, '/api/online/finished', {}, p.token)
    return r


def main():
    global OUTSIDER
    tmp = tempfile.mkdtemp(prefix='ignaris-online-')
    proc, port = start_server(dict(IGNARIS_ONLINE_DATA=tmp, IGNARIS_DECISION_SECONDS='2'))
    try:
        OUTSIDER = Player(port, 'Outsider', None)
        assert call(port, '/api/online/register', dict(name='x'))[0] == 400, 'a one-letter name was accepted'
        assert call(port, '/api/online/status', token='nope')[0] == 401, 'an unknown token was accepted'
        a = Player(port, 'Arichi Fan', STARTERS[0], seed=1); b = Player(port, 'Kerugel Main', STARTERS[1], seed=2)
        assert a.profile['handle'].startswith('Arichi Fan#') and a.profile['rating'] == 1000

        # 1. public matchmaking
        bad = dict(STARTERS[0], cards=dict(STARTERS[0]['cards'], Sparr=40))
        assert call(port, '/api/online/queue', dict(deck=bad), a.token)[0] == 400, 'an illegal deck was queued'
        call(port, '/api/online/queue', dict(deck=a.deck, manualCharge=True), a.token)
        assert a.status()['queue'] is not None and a.status()['searching'] == 1
        call(port, '/api/online/queue', dict(deck=b.deck), b.token)
        st = wait_match([a, b])
        assert call(port, '/api/online/queue', dict(deck=a.deck), a.token)[0] == 409, 'queued while in a match'
        r = run_match([a, b], st, 'matchmaking')
        pa, pb = a.status()['profile'], b.status()['profile']
        assert pa['wins'] + pa['losses'] + pa.get('draws', 0) == 1 and pb['wins'] + pb['losses'] + pb.get('draws', 0) == 1
        assert pa['rating'] + pb['rating'] == 2000 and (r['winner'] is None or pa['rating'] != 1000), 'ratings did not move'
        assert pa['history'][0]['opponent'] == pb['handle'] and not pa['history'][0]['private']

        # 2. a private room, and a concession
        c = Player(port, 'Room Host', STARTERS[2], seed=3); d = Player(port, 'Friend', STARTERS[0], behaviour='concede', seed=4)
        code, r = call(port, '/api/online/rooms', dict(deck=c.deck), c.token); room = r['code']
        assert len(room) == 6 and c.status()['room']['code'] == room
        assert call(port, '/api/online/rooms/join', dict(code='ZZZZZZ', deck=d.deck), d.token)[0] == 404
        assert call(port, '/api/online/rooms/join', dict(code=room, deck=c.deck), c.token)[0] == 409, 'joined own room'
        assert call(port, '/api/online/rooms/join', dict(code=room.lower(), deck=d.deck), d.token)[0] == 200
        r = run_match([c, d], wait_match([c, d]), 'private room, one concedes')
        assert r['reason'] == 'concede', r['reason']
        pc = c.status()['profile']; assert pc['wins'] == 1 and pc['rating'] == 1000 and pc['history'][0]['private'], 'private matches are unrated'

        # 3. a player walks away: their decisions time out, and after 3 in a row they forfeit
        e = Player(port, 'Stayer', STARTERS[1], seed=5); f = Player(port, 'Leaver', STARTERS[2], behaviour='walk-away', seed=6)
        call(port, '/api/online/queue', dict(deck=e.deck), e.token); call(port, '/api/online/queue', dict(deck=f.deck), f.token)
        r = run_match([e, f], wait_match([e, f]), 'one walks away')
        assert r['reason'] in ('timeout', 'life_cards'), r['reason']
        assert e.status()['profile']['wins'] == 1, 'the player who stayed did not win'

        board = call(port, '/api/online/leaderboard')[1]['players']
        assert board and all(board[i]['rating'] >= board[i + 1]['rating'] for i in range(len(board) - 1))
        print('leaderboard:', [(x['handle'], x['rating']) for x in board])
        assert call(port, '/api/match', dict(mode='solo'))[0] == 200, 'solo must still work on the local server'
    finally:
        proc.terminate()

    # a public server: online only
    proc, port = start_server(dict(IGNARIS_ONLINE_DATA=tmp, IGNARIS_PUBLIC='1', PORT='0'))
    try:
        assert call(port, '/api/match', dict(mode='solo'))[0] == 403, 'solo matches on a public server'
        assert call(port, '/api/decks')[0] == 403 and call(port, '/api/decks', dict(decks=[]), method='PUT')[0] == 404
        info = call(port, '/api/info')[1]; assert info['public'] and 'engine' not in info
        assert call(port, '/api/online/status', token=a.token)[1]['profile']['handle'] == pa['handle'], 'profiles did not persist'
    finally:
        proc.terminate()
    # a player's PC hosting a game for a friend (the share-code mode): online-only, on 127.0.0.1, joined without a room code
    tmp2 = tempfile.mkdtemp(prefix='ignaris-friend-')
    proc, port = start_server(dict(IGNARIS_ONLINE_DATA=tmp2, IGNARIS_PUBLIC='1', IGNARIS_BIND='127.0.0.1', IGNARIS_FRIEND_HOST='1', PORT='0'))
    try:
        OUTSIDER = Player(port, 'Outsider', None)
        h = Player(port, 'Host', STARTERS[0], seed=7, poll=True); g = Player(port, 'Guest', STARTERS[1], seed=8, poll=True)
        assert call(port, '/api/online/rooms/join', dict(deck=g.deck), g.token)[0] == 404, 'joined before the host opened a room'
        call(port, '/api/online/rooms', dict(deck=h.deck), h.token)
        assert call(port, '/api/online/rooms/join', dict(deck=g.deck), g.token)[0] == 200
        run_match([h, g], wait_match([h, g]), 'friend host, polled')
        assert call(port, '/api/match', dict(mode='solo'))[0] == 403, 'a hosted game exposed solo play'
        # the host plays again on the same server (the share code stays the same while hosting)
        call(port, '/api/online/rooms', dict(deck=h.deck), h.token); assert call(port, '/api/online/rooms/join', dict(deck=g.deck), g.token)[0] == 200
        run_match([h, g], wait_match([h, g]), 'friend host, second game')
    finally:
        proc.terminate()
    print('all online checks passed')


if __name__ == '__main__':
    main()
