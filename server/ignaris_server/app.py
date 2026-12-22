"""The Ignaris Digital match server: HTTP + Server-Sent Events, standard library only.

The desktop app starts it in the background (like Card Studio starts its playtester) and talks to it on 127.0.0.1.
It prints `IGNARIS_PORT <port>` when it is ready.

  GET  /api/info                      engine, card source, versions
  GET  /api/catalog                   every card (printed names, stats, wording, images)
  GET  /api/decks                     starter decks and your saved decks
  PUT  /api/decks                     save your decks  {decks:[{id,name,cards:{name:count}}]}
  POST /api/match                     start a match    {mode:'solo'|'watch', decks:[{cards}...], difficulty|bots, speed, first, manualCharge}
  GET  /api/match/<id>/events?after=N Server-Sent Events: the match's messages (see match.py)
  GET  /api/match/<id>/poll?after=N   the same messages as one JSON answer (waits up to 20 s for one): for connections
                                      that can't carry a live stream, such as Cloudflare's free tunnels
  POST /api/match/<id>/answer         {decision, index}   a person's choice
  POST /api/match/<id>/control        {action:'pause'|'resume'|'speed'|'concede'|'close', speed}
  GET  /assets/...                    card images, brand art and fonts

Online play (online.py; every call but register and leaderboard carries `Authorization: Bearer <token>`, or ?token= for events):
  POST /api/online/register           {name} -> {token, profile}     a guest profile (Name#1234)
  GET  /api/online/status             your profile, queue, room, current match, and who is online
  GET  /api/online/leaderboard
  POST /api/online/rename             {name}
  POST /api/online/queue              {deck:{name, cards}, manualCharge}   public matchmaking
  POST /api/online/rooms              {deck, manualCharge} -> {code}       a private room
  POST /api/online/rooms/join         {code, deck, manualCharge}
  POST /api/online/leave              leave the queue or close your room
  POST /api/online/finished           you have seen the result of your last match
In an online match, events, answer and control (concede) act for the seat the token holds, and events carry only that seat's view.

Run as a public online server with IGNARIS_PUBLIC=1 (listens on all interfaces, port from PORT; solo, bot battles and the
deck file are switched off there).
"""
import json, os, random, re, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from .engine import engine, decks as deckrules, rules_name, printed, SOURCE, refresh_cards, engine_dir, client_data_dir
from .match import Match, Registry, DIFFICULTY, SPEEDS
from .online import Online

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
ASSETS = os.environ.get('IGNARIS_ASSETS') or os.path.join(ROOT, 'assets')
UI = os.environ.get('IGNARIS_UI') or os.path.join(ROOT, 'app', 'dist')          # the desktop app's built screens
STARTERS = os.path.normpath(os.path.join(HERE, '..', 'data', 'starter_decks.json'))
TYPES = {'.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml', '.woff2': 'font/woff2',
         '.json': 'application/json', '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html; charset=utf-8', '.ico': 'image/x-icon'}

REG = Registry()
_lock = threading.Lock()
PUBLIC = os.environ.get('IGNARIS_PUBLIC', '') not in ('', '0', 'false')
MAX_BODY = 256 * 1024
PROTOCOL = 1                 # bump when the online messages change in a way older apps can't read


def start_online_match(decks, names, manual, on_over):
    lists = []
    for d in decks:
        lst, problems = check_deck(d)
        if lst is None: raise ValueError(' '.join(problems))
        lists.append(lst)
    return REG.add(Match('online', lists, names=names, manual_charge=manual, on_over=on_over))


ONLINE = Online(start_online_match)
_signups = {}                # address -> recent sign-up times (a public server limits new profiles per address)
SIGNUPS_PER_HOUR = 20


def decks_path():
    d = os.path.dirname(client_data_dir()); os.makedirs(d, exist_ok=True)
    return os.path.join(d, 'decks.json')


def catalog():
    try: return json.load(open(os.path.join(ASSETS, 'catalog.json'), encoding='utf-8'))
    except (OSError, ValueError): return dict(sets=[], cards=[])


def to_list(cards):
    """{printed or engine name: count} -> the engine's list of 50 names, and problems."""
    out, bad = [], []
    for n, k in (cards or {}).items():
        r = rules_name(n)
        if r is None: bad.append(f'Unknown card: {n}'); continue
        out += [r] * int(k)
    return out, bad


def check_deck(cards):
    lst, bad = to_list(cards)
    if bad: return None, bad
    if not deckrules.legal(lst): return None, ['This deck is not legal: 50 cards, 1 to 25 Sparr, rarity limits and one Ancient.']
    return lst, []


def starters():
    try: return json.load(open(STARTERS, encoding='utf-8'))
    except (OSError, ValueError): return []


class H(BaseHTTPRequestHandler):
    server_version = 'IgnarisDigital/0.1'
    protocol_version = 'HTTP/1.1'

    def log_message(s, *a): pass

    def _cors(s):
        s.send_header('Access-Control-Allow-Origin', '*')
        s.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        s.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS')

    def _json(s, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        s.send_response(code); s.send_header('Content-Type', 'application/json; charset=utf-8'); s.send_header('Content-Length', str(len(b)))
        s._cors(); s.end_headers(); s.wfile.write(b)

    def _body(s):
        n = int(s.headers.get('Content-Length') or 0)
        if n > MAX_BODY: s.close_connection = True; return {}
        try:
            b = json.loads(s.rfile.read(n) or b'{}')
            return b if isinstance(b, dict) else {}
        except ValueError: return {}

    def _token(s):
        a = s.headers.get('Authorization') or ''
        if a.startswith('Bearer '): return a[7:].strip()
        return (parse_qs(urlparse(s.path).query).get('token') or [''])[0]

    def _me(s):
        pid = ONLINE.auth(s._token())
        if pid is None: s._json(dict(error='Sign in again: this profile is not known to the server.', signin=True), 401)
        return pid

    def do_OPTIONS(s):
        s.send_response(204); s._cors(); s.send_header('Content-Length', '0'); s.end_headers()

    # ---------- GET ----------
    def do_GET(s):
        u = urlparse(s.path); path = u.path; q = parse_qs(u.query)
        if path == '/api/info':
            if PUBLIC: return s._json(dict(app='ignaris', public=True, protocol=PROTOCOL, cards=len(engine.DEFS)))
            return s._json(dict(app='ignaris', public=False, protocol=PROTOCOL, engine=engine_dir(), cards=SOURCE,
                                difficulties=list(DIFFICULTY), speeds=list(SPEEDS)))
        if path == '/api/online/status':
            pid = s._me()
            return None if pid is None else s._json(ONLINE.status(pid))
        if path == '/api/online/leaderboard': return s._json(dict(players=ONLINE.leaderboard()))
        if PUBLIC and path in ('/api/decks',): return s._json(dict(error='not on a public server'), 403)
        if path == '/api/catalog':
            refresh_cards(); return s._json(catalog())
        if path == '/api/decks':
            try: mine = json.load(open(decks_path(), encoding='utf-8'))
            except (OSError, ValueError): mine = []
            return s._json(dict(starters=starters(), decks=mine))
        m = re.fullmatch(r'/api/match/(\w+)/(events|poll)', path)
        if m:
            try: after = int((q.get('after') or ['0'])[0])
            except ValueError: after = 0
            return s._events(m.group(1), after) if m.group(2) == 'events' else s._poll(m.group(1), after)
        if path.startswith('/assets/'): return s._file(ASSETS, path[len('/assets/'):])
        if not path.startswith('/api/'):                      # the app's screens (index.html for every screen path)
            rel = path.lstrip('/') or 'index.html'
            if not os.path.isfile(os.path.join(UI, rel)): rel = 'index.html'
            return s._file(UI, rel, cache=not rel.endswith('.html'))
        s._json(dict(error='not found'), 404)

    def _file(s, base, rel, cache=True):
        f = os.path.normpath(os.path.join(base, rel))
        if not f.startswith(os.path.normpath(base) + os.sep) or not os.path.isfile(f): return s._json(dict(error='not found'), 404)
        b = open(f, 'rb').read()
        s.send_response(200); s.send_header('Content-Type', TYPES.get(os.path.splitext(f)[1].lower(), 'application/octet-stream'))
        s.send_header('Content-Length', str(len(b))); s.send_header('Cache-Control', 'max-age=3600' if cache else 'no-cache'); s._cors(); s.end_headers(); s.wfile.write(b)

    def _viewer(s, mid):
        """The match and the seat this request may see (None: one stream for everyone, as in solo). False: refused."""
        match = REG.get(mid)
        if match is None: s._json(dict(error='no such match'), 404); return None, False
        if match.mode != 'online': return match, None
        pid = s._me()
        if pid is None: return None, False
        seat = ONLINE.seat_of(pid, match)
        if seat is None: s._json(dict(error='not your match'), 403); return None, False
        return match, seat

    def _poll(s, mid, after):
        match, seat = s._viewer(mid)
        if seat is False: return
        msgs = match.since(after, timeout=20, seat=seat)
        s._json(dict(messages=msgs, closed=match.closed))

    def _events(s, mid, after):
        match, seat = s._viewer(mid)
        if seat is False: return
        s.send_response(200); s.send_header('Content-Type', 'text/event-stream'); s.send_header('Cache-Control', 'no-cache')
        s.send_header('Connection', 'keep-alive'); s._cors(); s.end_headers()
        seq = after
        try:
            while not match.closed:
                msgs = match.since(seq, timeout=15, seat=seat)
                if not msgs: s.wfile.write(b': ping\n\n'); s.wfile.flush(); continue
                for msg in msgs:
                    seq = max(seq, msg['seq'])
                    s.wfile.write(f"id: {msg['seq']}\ndata: {json.dumps(msg, ensure_ascii=False)}\n\n".encode('utf-8'))
                s.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): pass
        s.close_connection = True

    # ---------- POST / PUT ----------
    def do_PUT(s):
        if urlparse(s.path).path == '/api/decks' and not PUBLIC:
            body = s._body(); ds = body.get('decks')
            if not isinstance(ds, list): return s._json(dict(error='decks must be a list'), 400)
            with _lock: json.dump(ds, open(decks_path(), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            return s._json(dict(ok=True))
        s._json(dict(error='not found'), 404)

    def do_POST(s):
        path = urlparse(s.path).path; body = s._body()
        if path.startswith('/api/online/'): return s._online(path[len('/api/online/'):], body)
        if path == '/api/match':
            if PUBLIC: return s._json(dict(error='Solo and bot battles run in the app, not on the online server.'), 403)
            return s._start(body)
        if path == '/api/deck/check':
            lst, problems = check_deck(body.get('cards')); return s._json(dict(ok=lst is not None, problems=problems))
        m = re.fullmatch(r'/api/match/(\w+)/(answer|control)', path)
        if not m: return s._json(dict(error='not found'), 404)
        match = REG.get(m.group(1))
        if match is None: return s._json(dict(error='no such match'), 404)
        if match.mode == 'online':
            pid = s._me()
            if pid is None: return
            seat = ONLINE.seat_of(pid, match)
            if seat is None: return s._json(dict(error='not your match'), 403)
            if m.group(2) == 'answer':
                ok = match.answer(seat, body.get('decision'), body.get('index'))
                return s._json(dict(ok=ok), 200 if ok else 409)
            if body.get('action') == 'concede': match.concede(seat); return s._json(dict(ok=True))
            return s._json(dict(ok=True))                 # pause, speed, close: not for online matches
        if PUBLIC: return s._json(dict(error='not on a public server'), 403)
        if m.group(2) == 'answer':
            ok = match.answer(0, body.get('decision'), body.get('index'))
            return s._json(dict(ok=ok), 200 if ok else 409)
        a = body.get('action')
        if a == 'pause': match.pause()
        elif a == 'resume': match.resume()
        elif a == 'speed': match.set_speed(body.get('speed'))
        elif a in ('close', 'concede'): REG.close(match.id)
        else: return s._json(dict(error='unknown action'), 400)
        s._json(dict(ok=True))

    def _online(s, what, body):
        if what == 'register':
            ip = (s.headers.get('Fly-Client-IP') or (s.headers.get('X-Forwarded-For') or '').split(',')[0].strip() or s.client_address[0]) if PUBLIC else 'local'
            with _lock:
                now = time.time(); recent = [t for t in _signups.get(ip, []) if now - t < 3600]
                if PUBLIC and len(recent) >= SIGNUPS_PER_HOUR: return s._json(dict(error='Too many new profiles from this address. Try again later.'), 429)
                _signups[ip] = recent + [now]
            try: token, prof = ONLINE.register(body.get('name'))
            except ValueError as e: return s._json(dict(error=str(e)), 400)
            return s._json(dict(token=token, profile=prof))
        pid = s._me()
        if pid is None: return
        deck = body.get('deck') if isinstance(body.get('deck'), dict) else {}
        cards, dname = deck.get('cards'), str(deck.get('name') or 'Deck')[:40]
        manual = bool(body.get('manualCharge'))
        try:
            if what in ('queue', 'rooms', 'rooms/join'):
                lst, problems = check_deck(cards)
                if lst is None: return s._json(dict(error=' '.join(problems)), 400)
            if what == 'rename': return s._json(dict(profile=ONLINE.rename(pid, body.get('name'))))
            if what == 'queue': ONLINE.enqueue(pid, cards, dname, manual)
            elif what == 'rooms': return s._json(dict(code=ONLINE.open_room(pid, cards, dname, manual)))
            elif what == 'rooms/join': ONLINE.join_room(pid, body.get('code'), cards, dname, manual)
            elif what == 'leave': ONLINE.leave(pid)
            elif what == 'finished': ONLINE.finished(pid)
            else: return s._json(dict(error='not found'), 404)
        except LookupError as e: return s._json(dict(error=str(e)), 404)
        except (ValueError, RuntimeError) as e: return s._json(dict(error=str(e)), 409)
        return s._json(ONLINE.status(pid))

    def _start(s, body):
        mode = body.get('mode', 'solo')
        if mode not in ('solo', 'watch'): return s._json(dict(error='mode must be solo or watch'), 400)
        refresh_cards()
        given = body.get('decks') or []; lists = []
        for i in (0, 1):
            d = given[i] if i < len(given) else None
            if not d:                                       # no deck given: a random starter deck
                d = random.choice(starters())
            lst, problems = check_deck(d.get('cards'))
            if lst is None: return s._json(dict(error=f"Deck {i + 1}: " + ' '.join(problems)), 400)
            lists.append(lst)
        if mode == 'solo':
            bot = DIFFICULTY.get(body.get('difficulty', 'normal'), 'careful'); bots = ('careful', bot)
            names = (body.get('name') or 'You', {'greedy': 'Bot (Easy)', 'careful': 'Bot (Normal)', 'spike': 'Bot (Hard)'}[bot])
        else:
            levels = [b if b in DIFFICULTY else 'normal' for b in (body.get('bots') or ['normal', 'normal'])[:2]]
            bots = tuple(DIFFICULTY[b] for b in levels)
            names = tuple(body.get('names') or [f'{n} bot ({b.capitalize()})' for n, b in zip(('Left', 'Right'), levels)])
        first = body.get('first'); first = first if first in (0, 1) else None
        match = Match(mode, lists, bots=bots, names=names, seed=body.get('seed'), first=first, speed=body.get('speed', 'normal'),
                      manual_charge=bool(body.get('manualCharge')))
        REG.add(match)
        s._json(dict(id=match.id, seed=match.seed))


def serve(port=0):
    bind = os.environ.get('IGNARIS_BIND') or ('0.0.0.0' if PUBLIC else '127.0.0.1')     # a friend host stays on 127.0.0.1: the tunnel reaches it
    srv = ThreadingHTTPServer((bind, port), H); srv.daemon_threads = True
    print(f'IGNARIS_PORT {srv.server_address[1]}', flush=True)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass


def main():
    port = int(os.environ.get('IGNARIS_PORT') or (os.environ.get('PORT') if PUBLIC else None) or (sys.argv[1] if len(sys.argv) > 1 else 0))
    serve(port)


if __name__ == '__main__':
    main()
