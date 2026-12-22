"""Playtest home screen. Run: python server.py  (opens http://localhost:8765). Stdlib only."""
import csv, io, json, os, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
HERE = os.environ.get('IGNARIS_DATA') or os.path.dirname(os.path.abspath(sys.argv[0] or __file__)); DB = os.path.join(HERE, 'runs.json'); PORT = 8765
os.environ.setdefault('IGNARIS_DATA', HERE)               # card edits and ratings are read from here (also by worker processes)
import sim, assets, evolve, math, zlib, balance, bots, cardlib, sheetsync, results, decklib, custom
runs = json.load(open(DB)) if os.path.exists(DB) else []
job = {'running': False, 'done': 0, 'total': 0, 'error': None, 'kind': 'run', 'run_id': 0, 'stop': False, 'note': ''}
LABDB = os.path.join(HERE, 'lab.json')
lab = json.load(open(LABDB)) if os.path.exists(LABDB) else {}
try: results.adopt(lab)                                 # keep every earlier Meta Lab result in the results log
except Exception as e: print('could not log earlier results:', repr(e))
bots.load_power(HERE)                                   # card ratings learned by the last card balance report
STOP = lambda: job['stop']
MIX = {'Balanced': [1, 1, 1], 'Beast-heavy': [3, 1, 1], 'Warrior-heavy': [1, 3, 1], 'Lord-heavy': [1, 1, 3]}


def save(): json.dump(runs, open(DB, 'w'))


def save_lab(): json.dump(lab, open(LABDB, 'w'))


def work(cfg):
    try:
        R = sim.run(cfg, progress=lambda d, t: job.update(done=d), stop=STOP)
        t = R.pop('turns'); R['avg_turns'] = sum(t) / max(len(t), 1); h = {}
        for x in t: b = min(x // 5 * 5, 60); h[b] = h.get(b, 0) + 1
        R['turn_hist'] = sorted(h.items()); R['id'] = runs[-1]['id'] + 1 if runs else 1
        R['time'] = time.strftime('%Y-%m-%d %H:%M'); runs.append(R); save()
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False


WARN = []


def verdict(lo, hi):
    if lo >= .58: return 'BROKEN', 'Wins 58%+ even in the worst case. Almost certainly needs changing.'
    if lo >= .54: return 'VERY STRONG', 'Clearly above the rest. Likely needs a nerf.'
    if lo >= .515: return 'STRONG', 'Reliably good, but not out of control. Worth watching.'
    if hi < .485: return 'WEAK', 'Reliably worse than the deck without it.'
    return 'BALANCED', 'No clear advantage or disadvantage.'


def flags(R):
    """Loophole checks for one card test: crashes, games that never end, and wins that come suspiciously early."""
    out = []; n = max(R['games'], 1); w0, w1 = R['wins']
    if R['errors']: out.append(dict(kind='crash', text=f"Crashed the engine in {R['errors']} game(s): a rules bug or loophole", sample=(R['error_sample'] or '')[:1500]))
    st = R['reasons'].get('turn_limit', 0)
    if st >= 5 and st / n >= .02: out.append(dict(kind='stall', text=f'{st} of {n} games never ended: possible endless loop or lock'))
    f0 = R['fast'][0] / max(w0, 1); f1 = R['fast'][1] / max(w1, 1)
    pp = (R['fast'][0] + R['fast'][1]) / max(w0 + w1, 1); se = math.sqrt(max(pp * (1 - pp) * (1 / max(w0, 1) + 1 / max(w1, 1)), 1e-9))
    if R['fast'][0] >= 8 and f0 >= .15 and f0 >= 1.5 * f1 and (f0 - f1) / se >= 3:                   # clearly more early wins than the same deck without it
        out.append(dict(kind='fast', text=f'{f0:.0%} of its wins come by turn 4, against {f1:.0%} for the same deck without it'))
    speed = R['win_turns'][1] / max(w1, 1) - R['win_turns'][0] / max(w0, 1)
    return out, round(speed, 1)


def test_card(base, nm, games, seed, off):
    """Add card(s) to a deck and play it against the identical deck without them."""
    cfg = dict(games=games, seed=seed, bot0=base['bot0'], bot1=base['bot0'], first='random', max_turns=base['max_turns'], check=True,
               deck0=base['deck0'], deck1=base['deck0'], force_card=nm, sick=base.get('sick', False), para2=base.get('para2', False))
    R = sim.run(cfg, progress=lambda d, t: job.update(done=off + d), stop=STOP)
    if R['games'] < games * .9 and job['stop']: return None
    w, l = R['wins']; lo, hi = sim.wilson(w, w + l); v, why = verdict(lo, hi); fl, speed = flags(R)
    return dict(games=R['games'], wins=w, losses=l, draws=R['draws'], rate=w / max(w + l, 1), lo=lo, hi=hi, verdict=v, why=why,
                plays=R['force_plays'] / max(R['games'], 1), errors=R['errors'], flags=fl, speed=speed, avg_turns=sum(R['turns']) / max(len(R['turns']), 1),
                bot=base['bot0'], decks=base.get('decks', 'random'), time=time.strftime('%Y-%m-%d %H:%M'))


def work_dom(run_id, names, games):
    try:
        r = next(x for x in runs if x['id'] == run_id); out = r.setdefault('dom', {})
        for i, nm in enumerate(names):
            if job['stop']: break
            job['note'] = f'Testing {nm} ({i + 1} of {len(names)})'
            t = test_card(r['cfg'], nm, games, r['cfg']['seed'] + 1000 + i, i * games)
            if t: out[nm] = t
            job.update(done=(i + 1) * games); save()
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False




def lab_result(r, bot):
    """One card test (a deck built around the card, with and without it) in the form the Card tester shows."""
    t = r['ab']; tr = r.get('ab_random'); lo, hi = t['lo'], t['hi']; v, why = verdict(lo, hi); fl = []
    if tr and tr['games']:
        v2, why2 = verdict(tr['lo'], tr['hi']); order = ['WEAK', 'BALANCED', 'STRONG', 'VERY STRONG', 'BROKEN']
        if order.index(v2) > order.index(v) and v2 not in ('WEAK', 'BALANCED'): v, why = v2, why2 + ' (in random decks)'
    if t['errors']: fl.append(dict(kind='crash', text=f"Crashed the engine in {t['errors']} game(s): a rules bug or loophole", sample=''))
    if t['draws'] >= 5 and t['draws'] / max(t['games'], 1) >= .02: fl.append(dict(kind='stall', text=f"{t['draws']} of {t['games']} games never ended: possible endless loop or lock"))
    if t['wins'] >= 8 and t['fast'] >= .15 and t['fast'] >= 1.5 * max(t['fast_base'], .01):
        fl.append(dict(kind='fast', text=f"{t['fast']:.0%} of its wins come by turn {balance.FAST[0]}, against {t['fast_base']:.0%} for the same deck without it"))
    out = dict(games=t['games'], wins=t['wins'], losses=t['losses'], draws=t['draws'], rate=t['rate'], lo=lo, hi=hi, verdict=v, why=why,
               plays=t['plays'], errors=t['errors'], flags=fl, speed=round(t['loss_turn'] - t['win_turn'], 1) if t['wins'] and t['losses'] else 0,
               avg_turns=t.get('avg_turns', 0), bot=bot, decks='built', random=dict(rate=tr['rate'], lo=tr['lo'], hi=tr['hi'], games=tr['games']) if tr else None, deck=r['deck'], partners=r['partners'], fitness=r['fitness'], time=time.strftime('%Y-%m-%d %H:%M'))
    p = r.get('pair')
    if p: out['pair'] = dict(card=next(x for x in p['cards'] if x not in r['cards']), rate=p['rate'], lo=p['lo'], hi=p['hi'], z=p['z'], singles=p['singles'], combo=p['combo'])
    return out


def work_cards(names, effort, bot, together):
    try:
        groups = [list(names)] if together else [[n] for n in names]; mine = {}
        res = balance.test_cards(groups, effort, bot, seed=int(time.time()) % 100000, progress=lambda d, t: job.update(done=d, total=t),
                                 stop=STOP, note=lambda m: job.update(note=m))
        for r in res:
            t = lab_result(r, bot)
            if together:
                key = ' + '.join(names); solo = lab.get('solo', {})
                same = lambda a: a and a.get('bot') == bot and a.get('decks') == 'built'
                alone = [solo.get(n) if same(solo.get(n)) else None for n in names]
                t.update(cards=list(names), alone=[a['rate'] if a else None for a in alone])
                if all(alone):
                    se = lambda q, m: 1 / math.sqrt(max(m * min(max(q, .01), .99) * (1 - min(max(q, .01), .99)), 1))
                    n = t['wins'] + t['losses']; p = t['rate']
                    z = (balance.logit(p) - sum(balance.logit(a["rate"]) for a in alone)) / math.sqrt(se(p, n) ** 2 + sum(se(a['rate'], a['wins'] + a['losses']) ** 2 for a in alone))
                    t.update(z=z, combo=bool(z >= 2.5 and p >= max(a['rate'] for a in alone) + .02))
                lab.setdefault('combos', {})[key] = t; mine.setdefault('combos', {})[key] = t
            else: lab.setdefault('solo', {})[r['cards'][0]] = t; mine.setdefault('solo', {})[r['cards'][0]] = t
        save_lab()
        if mine: results.add('cards', mine)
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False


def work_meta(effort, bot):
    try:
        job['total'] = evolve.total_games(evolve.EFFORT[effort])
        R = evolve.run_meta(effort, bot, seed=int(time.time()) % 100000, progress=lambda d, t: job.update(done=d), stop=STOP, note=lambda m: job.update(note=m))
        R['time'] = time.strftime('%Y-%m-%d %H:%M'); lab['meta'] = R; save_lab()
        results.add('meta', {'meta': R, 'solo': dict(lab.get('solo') or {})}, when=R['time'])
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False


def work_deck(deck, text, name, warnings, effort, bot):
    try:
        R = evolve.run_deck_test(deck, effort, bot, seed=int(time.time()) % 100000, progress=lambda d, t: job.update(done=d), stop=STOP, note=lambda m: job.update(note=m))
        if not R.get('error'): R['verdict'] = evolve.deck_verdict(R)
        tests = lab.setdefault('decktests', [])
        R.update(id=max([t.get('id', 0) for t in tests], default=0) + 1, name=name, deck=text, warnings=warnings, time=time.strftime('%Y-%m-%d %H:%M'))
        tests.insert(0, R); del tests[8:]; save_lab()
        results.add('deck', {'decktests': [R]}, when=R['time'])
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False


def work_balance(effort, bot):
    try:
        R = balance.run_balance(effort, bot, seed=int(time.time()) % 100000, progress=lambda d, t: job.update(done=d), stop=STOP,
                                note=lambda m: job.update(note=m), data_dir=HERE)
        R['time'] = time.strftime('%Y-%m-%d %H:%M'); lab['balance'] = R; save_lab()
        results.add('balance', {'balance': R}, when=R['time'])
    except Exception as e: job['error'] = repr(e)
    finally: job['running'] = False


def fresh_effects():
    """Pick up effect files Claude wrote or changed (never in the middle of a test)."""
    if job['running']: return
    try:
        if custom.stale(): cardlib.engine.reload_cards()
    except Exception as e: print('effect files not reloaded:', repr(e))


def effects_info():
    return dict(folder=custom.folder(), claude=bool(custom.find_claude()), windows=os.name == 'nt',
                files=[dict(file=i['file'], card=i['card'], error=i['error'],
                            used=bool(i['card'] and cardlib.engine.DEFS.get(i['card'], {}).get('cfx')),
                            problems=(custom.ERRORS.get(i['card']) or {}).get('count', 0)) for i in sorted(custom.FILES.values(), key=lambda i: i['file'])])


TRACE = []          # (time, games done) of the running job, for the time-left estimate


def status():
    """The job, with elapsed seconds and, once its pace is known, an estimate of the seconds left (from the recent pace:
    the phases of a test run at different speeds)."""
    out = dict(job)
    if job['running'] and job.get('t0'):
        now = time.time(); el = now - job['t0']; d = job['done']; T = job['total']; out['elapsed'] = round(el)
        if not TRACE or TRACE[-1][1] != d: TRACE.append((now, d))
        while len(TRACE) > 2 and now - TRACE[1][0] > 150: TRACE.pop(0)
        if d > 0 and T > d and el > 6:
            rate = d / el; t1, d1 = TRACE[0]
            if now - t1 >= 40 and d > d1: rate = 0.7 * (d - d1) / (now - t1) + 0.3 * rate
            out['eta'] = round((T - d) / rate)
    return out


def start(kind, fn, args, total, run_id=0, key=None, est=None):
    job.update(kind=kind, run_id=run_id, running=True, done=0, total=total, error=None, stop=False, note='', t0=time.time()); TRACE.clear()
    t0 = job['t0']

    def run():
        fn(*args)
        learn(key, est, time.time() - t0)
    threading.Thread(target=run, daemon=True).start()


def learn(key, est, took):
    """How long a test really took against what the page estimated: the page scales its next estimates by this (per kind of test)."""
    try:
        est = float(est or 0)
        if not key or est <= 0 or took < 15 or job['error'] or job['stop']: return
        P = lab.setdefault('pace', {}); f = max(0.1, min(10.0, took / est)); old = P.get(key)
        P[key] = round(f if old is None else 0.5 * old + 0.5 * f, 3); save_lab()
    except Exception as e: print('pace not saved:', repr(e))


def parse(o):
    def deck(k):
        t = (o[k].get('text') or '').strip(); p = int(k[-1]) + 1
        if not t: raise ValueError(f'Player {p} needs a 50-card decklist.')
        import decks
        try: lst, w = decks.parse_decklist(t)
        except ValueError as e: raise ValueError(f'Player {p} decklist: {e}')
        name = (o[k].get('dname') or '').strip()[:30] or f'Player {p} deck'
        WARN.extend(f'Player {p} ({name}): {x}' for x in w)
        return dict(list=lst, name=name, mix=[1, 1, 1])
    return dict(games=max(1, min(50000, int(o['games']))), seed=int(o['seed']), bot0=o['bot0'], bot1=o['bot1'],
                first=o['first'] if o['first'] == 'random' else int(o['first']), max_turns=int(o['max_turns']), sick=bool(o.get('sick')),
                deck0=deck('deck0'), deck1=deck('deck1'))


class H(BaseHTTPRequestHandler):
    def send(s, body, ctype='application/json', code=200, extra=None):
        b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        s.send_response(code); s.send_header('Content-Type', ctype + '; charset=utf-8'); s.send_header('Content-Length', str(len(b)))
        for k, v in (extra or {}).items(): s.send_header(k, v)
        s.end_headers(); s.wfile.write(b)

    def do_GET(s):
        fresh_effects()
        u = urlparse(s.path); q = parse_qs(u.query)
        if u.path == '/': return s.send(assets.INDEX_HTML, 'text/html')
        if u.path == '/api/watch':
            try:
                raw = {**json.loads(q['cfg'][0]), 'games': 1}; log = sim.sample_game(parse(raw))
                e = results.add('watch', {'log': log}, extra={'cfg': raw}); return s.send({'log': log, 'result_id': e['id']})
            except ValueError as e: return s.send({'error': str(e)}, code=400)
            except Exception as e: return s.send({'error': repr(e)}, code=400)
        if u.path == '/api/effects': return s.send(effects_info())
        if u.path == '/api/ping': LAST_PING[0] = time.time(); return s.send({'app': 'ignaris', 'build': getattr(assets, 'BUILD', 'dev')})
        if u.path == '/api/cardlib': return s.send(dict(cardlib.library(), sheet=dict(sheetsync.settings(), busy=SHEET['busy'], startup=SHEET['startup'])))
        if u.path == '/api/cardlib/export':
            body, ctype, fname = cardlib.export(q.get('what', ['all'])[0], q.get('fmt', ['json'])[0])
            return s.send(body, ctype, extra={'Content-Disposition': f'attachment; filename={fname}'})
        if u.path == '/api/lab': return s.send(dict(lab, trials=sorted(cardlib.engine.read_trials()), ratings=len(bots.POWER), est=dict(effort=balance.EFFORT, workers=balance.workers(), cards=len(balance.POOL), pace=lab.get('pace') or {},
                 meta={k: dict(search=v['islands'] * v['gens'] * v['pop'] * v['games'], rest=evolve.total_games(v) - v['islands'] * v['gens'] * v['pop'] * v['games'],
                               islands=v['islands']) for k, v in evolve.EFFORT.items()},
                 deck={k: dict(search=v['islands'] * v['gens'] * v['pop'] * v['games'], final=evolve.counter_total(v) - v['islands'] * v['gens'] * v['pop'] * v['games'],
                               final_spike=evolve.counter_total(v, True) - v['islands'] * v['gens'] * v['pop'] * v['games'], islands=v['islands']) for k, v in evolve.COUNTER.items()})))
        if u.path == '/api/cards': return s.send([dict(name=n, type=d['type'], rarity=d['rarity'], level=d['level']) for n, d in sorted(sim.DEFS.items()) if n != 'Sparr'])
        if u.path == '/api/status': return s.send(status())
        if u.path == '/api/decks': return s.send(decklib.listing())
        if u.path == '/api/setup':
            try: return s.send(json.load(open(os.path.join(HERE, 'setup.json'), encoding='utf-8')))
            except (OSError, ValueError): return s.send({})
        if u.path == '/api/results': return s.send(results.index())
        if u.path == '/api/result':
            e = results.get(q.get('id', [0])[0]); return s.send(e) if e else s.send({'error': 'not found'}, code=404)
        if u.path == '/api/runs': return s.send([{k: v for k, v in r.items() if k not in ('cards', 'error_sample', 'cons', 'seat')} for r in runs])
        r = next((r for r in runs if r['id'] == int(q.get('id', [0])[0])), None)
        if u.path == '/api/run' and r: return s.send(r)
        if u.path == '/api/export' and r:
            out = io.StringIO(); w = csv.writer(out); w.writerow(['card', 'decks_containing', 'win_rate', 'plays_per_deck'])
            for n, (d, wn, pl) in sorted(r['cards'].items()): w.writerow([n, d, round(wn / d, 4), round(pl / d, 3)])
            return s.send(out.getvalue(), 'text/csv', extra={'Content-Disposition': f'attachment; filename=run{r["id"]}_cards.csv'})
        s.send({'error': 'not found'}, code=404)

    def do_POST(s):
        o = json.loads(s.rfile.read(int(s.headers.get('Content-Length', 0))) or b'{}')
        fresh_effects()
        if s.path.startswith('/api/effects/'):
            act = s.path.split('/')[-1]
            try:
                if act == 'program': return s.send(dict(custom.launch([n for n in o.get('cards') or [] if isinstance(n, str)] or None), ok=True))
                if act == 'open':
                    f = custom.folder(); os.makedirs(f, exist_ok=True)
                    if os.name == 'nt': os.startfile(f)
                    return s.send({'ok': True, 'folder': f})
                if act == 'remove':                       # take a programmed effect out (kept in _removed, so it can be put back by hand)
                    if job['running']: return s.send({'error': 'Wait for the current test to finish (or stop it) first.'}, code=409)
                    i = next((i for i in custom.FILES.values() if i['file'] == o.get('file')), None)
                    if not i: raise ValueError('no such effect file')
                    f = custom.folder(); os.makedirs(os.path.join(f, '_removed'), exist_ok=True)
                    os.replace(os.path.join(f, i['file']), os.path.join(f, '_removed', time.strftime('%Y%m%d-%H%M%S-') + i['file']))
                    fresh_effects(); return s.send({'ok': True})
            except (ValueError, OSError) as e: return s.send({'error': str(e)}, code=400)
            return s.send({'error': 'not found'}, code=404)
        if s.path.startswith('/api/sheet/'):
            act = s.path.split('/')[-1]
            try:
                if act == 'settings': return s.send(sheetsync.save_settings(**{k: o[k] for k in ('url', 'auto') if k in o}))
                if act in ('check', 'apply'):
                    if act == 'apply' and job['running']: return s.send({'error': 'Wait for the current test to finish (or stop it) before syncing.'}, code=409)
                    url = (o.get('url') or '').strip() or None
                    if url: sheetsync.sheet_id(url); sheetsync.save_settings(url=url)
                    SHEET['busy'] = True
                    try: res = sheetsync.sync(url, dry=act == 'check')
                    finally: SHEET['busy'] = False
                    return s.send(dict(res, ok=True))
            except ValueError as e: return s.send({'error': str(e)}, code=400)
            return s.send({'error': 'not found'}, code=404)
        if s.path == '/api/cardlib/check':                 # how an effect would be played, while it is being typed
            try:
                c = dict(o.get('card') or {}); c['type'] = (c.get('type') or '').upper(); c['effect'] = (c.get('effect') or '').strip() or None
                st, why = cardlib.effect_status(c); return s.send({'effect': st, 'effect_note': why})
            except Exception as e: return s.send({'error': str(e)}, code=400)
        if s.path.startswith('/api/cardlib/'):
            if job['running']: return s.send({'error': 'Wait for the current test to finish (or stop it) before changing cards.'}, code=409)
            act = s.path.split('/')[-1]
            try:
                if act == 'save': return s.send({'ok': True, 'card': cardlib.save(o['card'], o.get('original'))})
                if act == 'delete': cardlib.delete(o['name']); return s.send({'ok': True})
                if act == 'trial': return s.send({'ok': True, 'card': cardlib.trial(o['card'])})
                if act == 'revert': cardlib.revert(o['name']); return s.send({'ok': True})
                if act == 'keep': return s.send({'ok': True, 'card': cardlib.keep(o['name'])})
                if act == 'restore': cardlib.restore(o['name']); return s.send({'ok': True})
                if act == 'reset': cardlib.reset_all(); return s.send({'ok': True})
                if act == 'import':
                    a, u = cardlib.import_cards(o.get('text') or ''); return s.send({'ok': True, 'added': a, 'updated': u})
            except (ValueError, KeyError) as e: return s.send({'error': str(e).strip("'")}, code=400)
            return s.send({'error': 'not found'}, code=404)
        if s.path == '/api/run':
            if job['running']: return s.send({'error': 'a run is already in progress'}, code=409)
            WARN.clear()
            try: cfg = parse(o)
            except ValueError as e: return s.send({'error': str(e)}, code=400)
            except Exception as e: return s.send({'error': f'bad options: {e}'}, code=400)
            cfg['warnings'] = list(WARN); job.update(kind='run', running=True, done=0, total=cfg['games'], error=None, stop=False, note='', t0=time.time()); TRACE.clear()
            threading.Thread(target=work, args=(cfg,), daemon=True).start(); return s.send({'ok': True})
        if s.path == '/api/dominance':
            if job['running']: return s.send({'error': 'something is already running'}, code=409)
            try:
                import engine
                names = [x for x in engine.DEFS if x != 'Sparr'] if o.get('all') else [x for x in o['cards'] if x in engine.DEFS and x != 'Sparr'][:12]
                rid = int(o['run_id']); games = max(100, min(10000, int(o['games'])))
                if not names or not any(x['id'] == rid for x in runs): raise ValueError('pick a run and at least one card')
            except Exception as e: return s.send({'error': f'bad options: {e}'}, code=400)
            start('dom', work_dom, (rid, names, games), games * len(names), rid, key='dom', est=o.get('est')); return s.send({'ok': True})
        if s.path.startswith('/api/lab/'):
            kind = s.path.split('/')[-1]
            if kind == 'clear':
                if o.get('what') == 'ratings': bots.set_power({}, HERE); return s.send({'ok': True})
                if o.get('what') == 'balance': lab.pop('balance', None)
                if o.get('what') == 'decktest': lab['decktests'] = [t for t in lab.get('decktests', []) if t.get('id') != o.get('id')]
                for k in {'cards': ('solo', 'combos'), 'deck': ('meta',)}.get(o.get('what'), ()): lab.pop(k, None)
                save_lab(); return s.send({'ok': True})
            if job['running']: return s.send({'error': 'something is already running'}, code=409)
            bot = o.get('bot', 'careful')
            if bot not in ('spike', 'planner', 'careful', 'greedy'): bot = 'careful'
            try:
                if kind == 'cards':
                    eff = o.get('effort') if o.get('effort') in balance.EFFORT else 'quick'
                    if o.get('cards') == 'all':                    # every card: built-around tests for all of them, then the full balance report
                        b = bot if bot in ('careful', 'greedy') else 'careful'
                        start('balance', work_balance, (eff, b), balance.total_games(balance.EFFORT[eff]), key=f'all:{b}:{eff}', est=o.get('est'))
                    else:
                        names = list(dict.fromkeys(x for x in o.get('cards', []) if x in sim.DEFS and x != 'Sparr'))[:40]; together = bool(o.get('together')) and len(names) > 1
                        if not names: raise ValueError('choose at least one card')
                        if together and sum(sim.DEFS[n]['rarity'] == 'ANCIENT' for n in names) > 1: raise ValueError('a deck can only hold 1 Ancient card')
                        P = balance.EFFORT[eff]; groups = 1 if together else len(names)
                        start('cards', work_cards, (names, eff, bot, together), balance.card_units(eff, bot, groups, not together),
                              key=f'cards:{bot}:{eff}', est=o.get('est'))
                elif kind == 'deck':
                    import decks as D
                    if o.get('effort') not in evolve.COUNTER: raise ValueError('bad effort')
                    deck, warns = D.parse_decklist(o.get('text') or '')
                    name = (o.get('name') or '').strip()[:30] or 'My deck'; b = bot if bot in ('careful', 'greedy', 'spike') else 'careful'
                    from collections import Counter as _C
                    text = '\n'.join(f'{v} {n}' for n, v in sorted(_C(deck).items(), key=lambda x: (x[0] != 'Sparr', x[0])))
                    start('deck', work_deck, (deck, text, name, warns, o['effort'], b), evolve.counter_units(evolve.COUNTER[o['effort']], b),
                          key=f'deck:{b}:{o["effort"]}', est=o.get('est'))
                elif kind == 'balance':
                    if o.get('effort') not in balance.EFFORT: raise ValueError('bad effort')
                    b = bot if bot in ('careful', 'greedy') else 'careful'
                    start('balance', work_balance, (o['effort'], b), balance.total_games(balance.EFFORT[o['effort']]), key=f'balance:{b}:{o["effort"]}', est=o.get('est'))
                elif kind == 'meta':
                    if o.get('effort') not in evolve.EFFORT: raise ValueError('bad effort')
                    if bot in ('spike', 'planner'): bot = 'careful'
                    start('meta', work_meta, (o['effort'], bot), evolve.total_games(evolve.EFFORT[o['effort']]), key=f'meta:{bot}:{o["effort"]}', est=o.get('est'))
                else: return s.send({'error': 'not found'}, code=404)
            except Exception as e: return s.send({'error': f'{e}'}, code=400)
            return s.send({'ok': True})
        if s.path.startswith('/api/decks/'):
            act = s.path.split('/')[-1]
            try:
                if act == 'save':
                    try: d = decklib.save(o.get('name'), o.get('text'), bool(o.get('overwrite')))
                    except FileExistsError: return s.send({'exists': True})
                    return s.send({'ok': True, 'deck': d})
                if act == 'rename': decklib.rename(o['id'], o.get('name')); return s.send({'ok': True})
                if act == 'delete': decklib.delete(o['id']); return s.send({'ok': True})
            except (ValueError, KeyError) as e: return s.send({'error': str(e).strip("'")}, code=400)
            return s.send({'error': 'not found'}, code=404)
        if s.path == '/api/setup':
            json.dump({k: v for k, v in o.items() if isinstance(v, (str, bool, int, float))}, open(os.path.join(HERE, 'setup.json'), 'w', encoding='utf-8')); return s.send({'ok': True})
        if s.path == '/api/stop': job['stop'] = True; return s.send({'ok': True})
        if s.path == '/api/clear': runs.clear(); save(); return s.send({'ok': True})
        if s.path == '/api/results/delete':
            if o.get('kind') == 'run':
                if job['running'] and job.get('run_id') == int(o['id']): return s.send({'error': 'That run is being tested right now.'}, code=409)
                runs[:] = [r for r in runs if r['id'] != int(o['id'])]; save()
            else: results.delete(o['id'])
            return s.send({'ok': True})
        if s.path == '/api/results/clear':
            if job['running']: return s.send({'error': 'Wait for the current test to finish (or stop it) first.'}, code=409)
            runs.clear(); save(); results.clear(); return s.send({'ok': True})
        s.send({'error': 'not found'}, code=404)

    def log_message(s, *a): pass


LAST_PING = [time.time()]


def find_browser():
    """Edge or Chrome, which can open a page as a standalone app window."""
    import shutil
    if os.environ.get('IGNARIS_BROWSER'): return os.environ['IGNARIS_BROWSER']
    pf = [os.environ.get(k, '') for k in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')]
    cands = [os.path.join(p, *x) for p in pf if p for x in (('Microsoft', 'Edge', 'Application', 'msedge.exe'), ('Google', 'Chrome', 'Application', 'chrome.exe'))]
    cands += ['/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    for c in cands:
        if os.path.isfile(c): return c
    for n in ('msedge', 'microsoft-edge', 'google-chrome', 'chrome', 'chromium', 'chromium-browser'):
        p = shutil.which(n)
        if p: return p
    return None


def open_window(url):
    """Open the app in its own window. Returns the window process, or None if we fell back to a normal browser tab."""
    import subprocess
    exe = find_browser()
    if exe:
        prof = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'IgnarisPlaytester', 'window')
        try:
            return subprocess.Popen([exe, f'--app={url}', f'--user-data-dir={prof}', '--window-size=1300,900', '--no-first-run', '--no-default-browser-check'])
        except OSError: pass
    webbrowser.open(url); return None


def existing(port):
    """Is another copy of this app already running on this port?"""
    import urllib.request
    try: return json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/ping', timeout=1)).get('app') == 'ignaris'
    except Exception: return False


SHEET = dict(busy=False, startup=None)


def sync_on_start():
    """If the user ticked "sync when the app starts", bring the cards up to date with the sheet (quietly; any problem is shown in the Cards tab)."""
    if not sheetsync.settings().get('auto'): return
    SHEET['busy'] = True
    try: r = sheetsync.sync(); SHEET['startup'] = dict(ok=True, added=len(r['added']), changed=len(r['changed']), removed=len(r['removed']), time=r['time'])
    except Exception as e: SHEET['startup'] = dict(ok=False, error=str(e), time=time.strftime('%Y-%m-%d %H:%M'))
    finally: SHEET['busy'] = False


def main():
    global PORT
    if sys.stdout is None:                                   # started without a console (pyw / pythonw): keep a log beside the app
        sys.stdout = sys.stderr = open(os.path.join(HERE, 'ignaris.log'), 'a', buffering=1)
    srv = None
    for port in range(8765, 8776):
        if existing(port): open_window(f'http://localhost:{port}'); return          # already running: just show it
        try: srv = ThreadingHTTPServer(('127.0.0.1', port), H); PORT = port; break
        except OSError: continue
    if srv is None: print('No free port between 8765 and 8775'); return
    print(f'Ignaris Playtester running at http://localhost:{PORT}')
    threading.Thread(target=sync_on_start, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    t0 = time.time(); win = open_window(f'http://localhost:{PORT}')
    if win is not None:
        win.wait()
        if time.time() - t0 > 4: return                     # the app window was closed: quit
    # no app window we can watch: quit once the page has stopped checking in for a while and nothing is running
    while True:
        time.sleep(5)
        if time.time() - LAST_PING[0] > float(os.environ.get('IGNARIS_IDLE', 150)) and not job['running']: return


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
