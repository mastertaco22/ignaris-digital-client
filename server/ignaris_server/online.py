"""Online play: profiles, private rooms with invite codes, public matchmaking, and results.

The same match server runs online matches: Match(mode='online') with a person in each seat (match.py), so online, solo and
bot battles share one gameplay system. The server is the only authority: players send nothing but the index of one of the
options the engine offered them, and each receives only their own seat's view.

Profiles are guest accounts: a display name with a 4-digit tag (Name#1234) and a secret token the app keeps. Only a hash of
the token is stored. Profiles, ratings and match history are kept in one JSON file (IGNARIS_ONLINE_DATA).
"""
import hashlib, json, os, random, re, secrets, string, threading, time

from .engine import client_data_dir

NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.'-]{1,18}[A-Za-z0-9_.']$|^[A-Za-z0-9]{2}$")
CODE_CHARS = ''.join(c for c in string.ascii_uppercase + string.digits if c not in 'O0I1L')     # easy to read aloud
START_RATING = 1000
K = 32                         # Elo: how far one result moves a rating
HISTORY = 30                   # results kept per profile
ROOM_MINUTES = 30              # an unjoined room closes after this
ONLINE_SECONDS = 45            # seen within this long = online
MAX_LIVE_MATCHES = int(os.environ.get('IGNARIS_MAX_MATCHES') or 200)
FRIEND_HOST = os.environ.get('IGNARIS_FRIEND_HOST', '') not in ('', '0', 'false')   # a player's PC hosting a game for a friend


def data_path():
    d = os.environ.get('IGNARIS_ONLINE_DATA') or os.path.join(os.path.dirname(client_data_dir()), 'online')
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'profiles.json')


def _hash(token): return hashlib.sha256(token.encode('utf-8')).hexdigest()


def expected(a, b): return 1 / (1 + 10 ** ((b - a) / 400))


class Online:
    def __init__(s, start_match):
        """start_match(decks, names, manual_charge, on_over) -> Match: provided by the HTTP layer (it owns the registry)."""
        s.start_match = start_match
        s.lock = threading.RLock()
        s.path = data_path()
        try: s.profiles = json.load(open(s.path, encoding='utf-8'))
        except (OSError, ValueError): s.profiles = {}
        s.by_token = {p['token']: pid for pid, p in s.profiles.items()}
        s.seen = {}                # profile id -> last request time
        s.queue = []               # [dict(pid, deck, name, manual, since)]
        s.rooms = {}               # code -> dict(code, host, deck, name, manual, created)
        s.playing = {}             # profile id -> dict(match, seat, opponent)

    # ---------- profiles ----------
    def _save(s):
        tmp = s.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(s.profiles, f, ensure_ascii=False)
        os.replace(tmp, s.path)

    def public(s, pid):
        p = s.profiles[pid]
        return dict(id=pid, name=p['name'], tag=p['tag'], handle=f"{p['name']}#{p['tag']}", rating=round(p['rating']),
                    wins=p['wins'], losses=p['losses'], draws=p.get('draws', 0), history=p['history'], created=p['created'])

    def register(s, name):
        name = ' '.join(str(name or '').split())
        if not NAME_OK.match(name): raise ValueError('Names are 2 to 20 letters, digits, spaces or . _ \' -')
        token = secrets.token_urlsafe(32)
        with s.lock:
            pid = secrets.token_hex(8)
            taken = {p['tag'] for p in s.profiles.values() if p['name'].lower() == name.lower()}
            tag = next(t for t in (f'{random.randrange(10000):04d}' for _ in range(100000)) if t not in taken)
            s.profiles[pid] = dict(name=name, tag=tag, token=_hash(token), rating=START_RATING, wins=0, losses=0, draws=0,
                                   history=[], created=time.strftime('%Y-%m-%d'))
            s.by_token[_hash(token)] = pid; s._save()
        return token, s.public(pid)

    def auth(s, token):
        pid = s.by_token.get(_hash(token)) if token else None
        if pid: s.seen[pid] = time.time()
        return pid

    def rename(s, pid, name):
        name = ' '.join(str(name or '').split())
        if not NAME_OK.match(name): raise ValueError('Names are 2 to 20 letters, digits, spaces or . _ \' -')
        with s.lock: s.profiles[pid]['name'] = name; s._save()
        return s.public(pid)

    def handle(s, pid): p = s.profiles[pid]; return f"{p['name']}#{p['tag']}"

    # ---------- status ----------
    def status(s, pid):
        with s.lock:
            s._tidy(); s._matchmake()
            now = time.time()
            q = next((e for e in s.queue if e['pid'] == pid), None)
            room = next((r for r in s.rooms.values() if r['host'] == pid), None)
            play = s.playing.get(pid)
            return dict(
                profile=s.public(pid),
                queue=dict(since=q['since'], waited=round(now - q['since']), deck=q['name']) if q else None,
                room=dict(code=room['code'], deck=room['name'], expires=round(room['created'] + ROOM_MINUTES * 60 - now)) if room else None,
                match=dict(id=play['match'].id, seat=play['seat'], opponent=play['opponent'], over=play['match'].result is not None) if play else None,
                online=sum(1 for t in s.seen.values() if now - t < ONLINE_SECONDS),
                searching=len(s.queue), playing=len({id(v['match']) for v in s.playing.values() if v['match'].result is None}))

    def leaderboard(s, n=20):
        with s.lock:
            ranked = sorted((p for p in s.profiles.values() if p['wins'] + p['losses'] + p.get('draws', 0) > 0), key=lambda p: -p['rating'])
            return [dict(handle=f"{p['name']}#{p['tag']}", rating=round(p['rating']), wins=p['wins'], losses=p['losses']) for p in ranked[:n]]

    def _busy(s, pid):
        v = s.playing.get(pid)
        if v and v['match'].result is None: raise ValueError('You are already in a match.')
        s.playing.pop(pid, None)

    def _tidy(s):
        now = time.time()
        for code in [c for c, r in s.rooms.items() if now - r['created'] > ROOM_MINUTES * 60 or now - s.seen.get(r['host'], 0) > 120]:
            s.rooms.pop(code)
        s.queue = [e for e in s.queue if now - s.seen.get(e['pid'], 0) < 30]     # left the lobby without leaving the queue
        for pid in [p for p, v in s.playing.items() if v['match'].result is not None and now - getattr(v['match'], 'closed_at', now) > 600]:
            s.playing.pop(pid)

    # ---------- matchmaking ----------
    def enqueue(s, pid, deck, name, manual):
        with s.lock:
            s._busy(pid); s.leave(pid)
            s.queue.append(dict(pid=pid, deck=deck, name=name, manual=manual, since=time.time()))
            s._matchmake()

    def leave(s, pid):
        with s.lock:
            s.queue = [e for e in s.queue if e['pid'] != pid]
            for c in [c for c, r in s.rooms.items() if r['host'] == pid]: s.rooms.pop(c)

    def _matchmake(s):
        """Pair the longest-waiting player with the closest rating in reach; the reach widens the longer they wait."""
        now = time.time()
        while len(s.queue) >= 2:
            pairs = []
            for a in s.queue:
                reach = 150 + 25 * (now - a['since'])
                for b in s.queue:
                    if b is a: continue
                    d = abs(s.profiles[a['pid']]['rating'] - s.profiles[b['pid']]['rating'])
                    if d <= reach: pairs.append((a['since'], d, a, b))
            if not pairs: return
            _, _, a, b = min(pairs, key=lambda x: (x[0], x[1]))
            try: s._start(a, b)
            except RuntimeError: return                          # server full: they stay in the queue
            s.queue = [e for e in s.queue if e is not a and e is not b]

    # ---------- private rooms ----------
    def open_room(s, pid, deck, name, manual):
        with s.lock:
            s._busy(pid); s.leave(pid)
            code = ''.join(secrets.choice(CODE_CHARS) for _ in range(6))
            while code in s.rooms: code = ''.join(secrets.choice(CODE_CHARS) for _ in range(6))
            s.rooms[code] = dict(code=code, host=pid, deck=deck, name=name, manual=manual, created=time.time(), since=time.time())
            return code

    def join_room(s, pid, code, deck, name, manual):
        code = re.sub(r'[^A-Z0-9]', '', str(code or '').upper())
        with s.lock:
            s._busy(pid)
            if not code and FRIEND_HOST:                 # a friend's game: the share code already named this server
                open_rooms = [c for c, x in s.rooms.items() if x['host'] != pid]
                if not open_rooms: raise LookupError("Your friend isn't hosting a game right now. Ask them to click Host again.")
                code = open_rooms[0]
            r = s.rooms.get(code)
            if r is None: raise LookupError('No open room has that code. Check it, or ask your friend for a new one.')
            if r['host'] == pid: raise ValueError('That is your own room: send the code to a friend.')
            s.leave(pid); s.rooms.pop(code)
            s._start(dict(r, pid=r['host']), dict(pid=pid, deck=deck, name=name, manual=manual, since=time.time()), private=True)

    # ---------- matches ----------
    def _start(s, a, b, private=False):
        if sum(1 for v in s.playing.values() if v['match'].result is None) >= 2 * MAX_LIVE_MATCHES:
            raise RuntimeError('The server is full right now. Try again in a few minutes.')
        seats = [a, b]; random.shuffle(seats)                   # who sits where does not matter: who goes first is random
        names = [s.handle(e['pid']) for e in seats]
        m = s.start_match([e['deck'] for e in seats], names, [e['manual'] for e in seats], s._over)
        m.online = dict(pids=[e['pid'] for e in seats], decks=[e['name'] for e in seats], private=private, rated=not private)
        for i, e in enumerate(seats):
            s.playing[e['pid']] = dict(match=m, seat=i, opponent=dict(handle=names[1 - i], rating=round(s.profiles[seats[1 - i]['pid']]['rating']),
                                                                       deck=seats[1 - i]['name']))
        return m

    def seat_of(s, pid, match):
        v = s.playing.get(pid)
        return v['seat'] if v and v['match'] is match else None

    def finished(s, pid):
        """The player has seen the result: free them for another match."""
        with s.lock:
            v = s.playing.get(pid)
            if v and v['match'].result is not None: s.playing.pop(pid)

    def _over(s, m):
        """Record the result: ratings (public matches only), win/loss counts and each player's history."""
        info = m.online; w = m.result['winner']; when = time.strftime('%Y-%m-%d %H:%M')
        with s.lock:
            P = [s.profiles[pid] for pid in info['pids']]
            ra, rb = P[0]['rating'], P[1]['rating']
            score = 0.5 if w is None else (1.0 if w == 0 else 0.0)
            delta = K * (score - expected(ra, rb)) if info['rated'] else 0
            for i, p in enumerate(P):
                d = delta if i == 0 else -delta
                res = 'draw' if w is None else ('win' if w == i else 'loss')
                p['rating'] += d
                p[{'win': 'wins', 'loss': 'losses', 'draw': 'draws'}[res]] = p.get({'win': 'wins', 'loss': 'losses', 'draw': 'draws'}[res], 0) + 1
                p['history'] = ([dict(when=when, result=res, opponent=f"{P[1 - i]['name']}#{P[1 - i]['tag']}", deck=info['decks'][i],
                                      opponentDeck=info['decks'][1 - i], turns=m.result['turns'], reason=m.result['reason'],
                                      rating=round(p['rating']), change=round(d), private=info['private'])] + p['history'])[:HISTORY]
            s._save()
            m.ratings = [dict(rating=round(p['rating']), change=round(delta if i == 0 else -delta)) for i, p in enumerate(P)]
