"""Meta breaker: evolves decklists to find the strongest combinations, then checks the winners for loopholes."""
import random, time
from collections import Counter
from engine import Game, DEFS
from bots import BOTS
from decks import random_deck, legal, mutate, start_deck, ALL
from sim import wilson

EFFORT = {
    'quick': dict(islands=2, gens=15, pop=20, games=23, hall=4, final=450, rr=110, elite=6),
    'standard': dict(islands=3, gens=25, pop=24, games=30, hall=5, final=750, rr=190, elite=8),
    'deep': dict(islands=4, gens=40, pop=30, games=38, hall=6, final=1100, rr=225, elite=10),
    'test': dict(islands=1, gens=3, pop=8, games=8, hall=2, final=60, rr=20, elite=3),
}


def total_games(P):
    nc = 2 * P['islands']
    return P['islands'] * P['gens'] * P['pop'] * P['games'] + nc * P['final'] + nc * (nc - 1) // 2 * P['rr']


def play(a, b, seed, bots, max_turns=200, check=False):
    g = Game([a, b], bots, seed=seed, max_turns=max_turns, first=None); w = g.play()
    if check: g.check()
    return w, g


def deck_text(deck):
    c = Counter(deck); return '\n'.join(f'{v} {n}' for n, v in sorted(c.items(), key=lambda x: (x[0] != 'Sparr', x[0])))


def _meta_island(j):
    """One search for the strongest decks (a top-level function, so a worker process can run it)."""
    P = j['P']; rng = random.Random(j['seed']); bots = [BOTS[j['bot']](), BOTS[j['bot']]()]
    pop = [dict(deck=start_deck(rng), w=0.0, n=0) for _ in range(P['pop'])]; hall = []; hist = []
    fit = lambda m: (m['w'] + 5) / (m['n'] + 10)
    for gen in range(P['gens']):
        pool = [start_deck(rng) for _ in range(12)] + hall[-P['hall']:]
        for m in pop:
            for _ in range(P['games']):
                w, _g = play(m['deck'], rng.choice(pool), rng.randrange(1 << 30), bots)
                m['w'] += 1 if w == 0 else .5 if w is None else 0; m['n'] += 1
        pop.sort(key=fit, reverse=True); hist.append(round(fit(pop[0]), 3)); hall.append(pop[0]['deck'])
        if gen == P['gens'] - 1: break
        surv = pop[:max(2, len(pop) // 4)]
        for m in surv:
            if m['n'] > 300: m['w'] /= 2; m['n'] //= 2
        pop = surv + [dict(deck=mutate(rng.choice(surv)['deck'], rng, 1 + int(rng.random() * 3)), w=0.0, n=0) for _ in range(P['pop'] - len(surv))]
    pop.sort(key=fit, reverse=True)
    return dict(isl=j['isl'], hist=hist, elites=[m['deck'] for m in pop[:P['elite']]], cands=[pop[k]['deck'] for k in range(2)], best=fit(pop[0]))


def run_meta(effort='standard', bot='greedy', seed=1, progress=None, stop=None, note=None):
    P = EFFORT[effort]; rng = random.Random(seed); bots = [BOTS[bot](), BOTS[bot]()]; t0 = time.time(); total = total_games(P); done = [0]
    stopped = lambda: bool(stop and stop()); last = [0.0]

    def tick(k=1):
        done[0] += k; now = time.time()
        if progress and now - last[0] > 0.4: last[0] = now; progress(min(done[0], total), total)

    isl_out = []; cands = []; elites = []; found = []
    say = note or (lambda m: None)
    say(f'Breeding decks ({P["islands"]} search' + ('es)' if P['islands'] > 1 else ')'))

    def island_done(r):
        found.append(r); say(f'Search {len(found)} of {P["islands"]} finished: its best deck wins {r["best"]:.0%}')
    from balance import run_jobs
    run_jobs([dict(P=P, bot=bot, seed=seed * 1000 + i, isl=i) for i in range(P['islands'])], island_done, stopped,
             note=note, played=lambda n: progress and progress(min(n, total), total), fn=_meta_island)
    found.sort(key=lambda r: r['isl']); done[0] = P['islands'] * P['gens'] * P['pop'] * P['games']
    for r in found:
        isl_out.append(dict(hist=r['hist'])); elites += r['elites']
        cands += [(f'Search {r["isl"] + 1}{"AB"[j]}', d) for j, d in enumerate(r['cands'])]
    if not cands: return dict(error='stopped before any deck was found')

    # verify each candidate against fresh random decks, watching for anything odd
    champs = []
    for name, deck in cands:
        if stopped(): break
        if note: note(f'Checking finalist {len(champs) + 1} of {len(cands)} against random decks')
        w = l = dr = err = stalls = 0; wt = []; reasons = Counter(); errs = None; vrng = random.Random(seed + 99)
        for _ in range(P['final']):
            opp = random_deck(random.Random(vrng.randrange(1 << 30)), sparr=13, runes=6, symbiotes=5, curve=False)
            try: r, g = play(deck, opp, vrng.randrange(1 << 30), bots, check=True)
            except Exception as e: err += 1; errs = errs or repr(e); tick(); continue
            reasons[g.reason] += 1; stalls += g.reason == 'turn_limit'
            if r == 0: w += 1; wt.append(g.turn_count)
            elif r == 1: l += 1
            else: dr += 1
            tick()
        lo, hi = wilson(w, w + l)
        champs.append(dict(name=name, deck=deck_text(deck), cards=deck, rate=w / max(w + l, 1), lo=lo, hi=hi, games=w + l + dr, draws=dr, errors=err, error_sample=errs,
                           stalls=stalls, avg_win_turns=sum(wt) / max(len(wt), 1), fast_wins=sum(1 for x in wt if x <= 4) / max(w, 1), reasons=dict(reasons)))
    # head to head between the candidates
    rr = []
    for i, a in enumerate(champs):
        row = [None] * len(champs)
        rr.append(row)
    for i in range(len(champs)):
        for j in range(i + 1, len(champs)):
            if stopped(): break
            w = l = 0
            for _ in range(P['rr']):
                r, _g = play(champs[i]['cards'], champs[j]['cards'], rng.randrange(1 << 30), bots); w += r == 0; l += r == 1; tick()
            rr[i][j] = w / max(w + l, 1); rr[j][i] = 1 - rr[i][j]
    for i, c in enumerate(champs):
        v = [x for x in rr[i] if x is not None]; c['rr'] = sum(v) / len(v) if v else None
    # what the winners have in common
    base = Counter(); NB = 1500
    for k in range(NB): base.update(set(start_deck(random.Random(k))) - {'Sparr'})
    N = len(elites); pres = Counter()
    for d in elites: pres.update(set(d) - {'Sparr'})
    cards = []
    for n, k in pres.items():
        b = max(base[n] / NB, .005); cards.append(dict(card=n, share=k / N, base=base[n] / NB, lift=(k / N) / b, copies=sum(d.count(n) for d in elites) / k))
    cards.sort(key=lambda x: -x['share'] * min(x['lift'], 10)); cards = [c for c in cards if c['share'] >= .3][:30]
    pc = Counter()
    for d in elites:
        u = sorted(set(d) - {'Sparr'})
        for i in range(len(u)):
            for j in range(i + 1, len(u)): pc[(u[i], u[j])] += 1
    pairs = []
    for (a, b), k in pc.items():
        if k >= max(3, N * .3):
            exp = (pres[a] / N) * (pres[b] / N) * N; pairs.append(dict(a=a, b=b, together=k / N, lift=k / max(exp, .01)))
    pairs.sort(key=lambda x: -x['together'] * x['lift']); pairs = pairs[:20]
    comp = dict(sparr=sum(d.count('Sparr') for d in elites) / N)
    for t in ('BEAST', 'WARRIOR', 'LORD', 'RUNE', 'SYMBIOTE'): comp[t.lower()] = sum(sum(1 for n in d if DEFS[n]['type'] == t) for d in elites) / N
    anomalies = dict(errors=sum(c['errors'] for c in champs), stalls=sum(c['stalls'] for c in champs), games=sum(c['games'] for c in champs),
                     fastest=min((c['avg_win_turns'] for c in champs), default=0), reasons=dict(sum((Counter(c['reasons']) for c in champs), Counter())))
    for rank, i in enumerate(sorted(range(len(champs)), key=lambda i: -champs[i]['rate'])): champs[i]['name'] = f'Deck {rank + 1}'
    for c in champs: c.pop('cards')
    return dict(effort=effort, bot=bot, islands=isl_out, champions=champs, rr_names=[c['name'] for c in champs], rr=rr, cards=cards, pairs=pairs, comp=comp,
                anomalies=anomalies, elites=N, seconds=round(time.time() - t0, 1), stopped=stopped())


# ---------------------------------------------------------------- deck tester
COUNTER = {
    'quick': dict(islands=2, gens=12, pop=16, games=23, rand=600, vs=225),
    'standard': dict(islands=3, gens=20, pop=20, games=30, rand=1100, vs=375),
    'deep': dict(islands=4, gens=30, pop=24, games=38, rand=1900, vs=600),
    'test': dict(islands=1, gens=3, pop=6, games=8, rand=60, vs=40),
}
SPIKE_CUT = 0.12          # with Spike checking, play this share of the final games (Spike is ~150x slower)


def counter_total(P, spike=False):
    k = SPIKE_CUT if spike else 1
    return P['islands'] * P['gens'] * P['pop'] * P['games'] + int(P['rand'] * k) + 2 * P['islands'] * int(P['vs'] * k)


def counter_units(P, bot='careful'):
    """Progress units of a deck test: games, with each final game weighted by how long its bot takes (Spike is far slower)."""
    search = P['islands'] * P['gens'] * P['pop'] * P['games']; spike = bot in ('spike', 'planner')
    return search + getattr(BOTS[bot], 'WEIGHT', 1) * (counter_total(P, spike) - search)


def _counter_island(j):
    """One search for decks that beat the target deck (a top-level function, so a worker process can run it)."""
    P = j['P']; target = j['target']; rng = random.Random(j['seed']); fast = [BOTS['careful'](), BOTS['careful']()]
    pop = [dict(deck=start_deck(rng), w=0.0, n=0) for _ in range(P['pop'])]; hist = []
    fit = lambda m: (m['w'] + 5) / (m['n'] + 10)
    for gen in range(P['gens']):
        for m in pop:
            for _ in range(P['games']):
                w, _g = play(m['deck'], target, rng.randrange(1 << 30), fast)
                m['w'] += 1 if w == 0 else .5 if w is None else 0; m['n'] += 1
        pop.sort(key=fit, reverse=True); hist.append(round(fit(pop[0]), 3))
        if gen == P['gens'] - 1: break
        surv = pop[:max(2, len(pop) // 4)]
        for m in surv:
            if m['n'] > 300: m['w'] /= 2; m['n'] //= 2
        pop = surv + [dict(deck=mutate(rng.choice(surv)['deck'], rng, 1 + int(rng.random() * 3)), w=0.0, n=0) for _ in range(P['pop'] - len(surv))]
    pop.sort(key=fit, reverse=True)
    return dict(isl=j['isl'], hist=hist, cands=[m['deck'] for m in pop[:2]], best=fit(pop[0]))


def _gauntlet(j):
    """Play the target deck against a list of opponents (a worker-process job): what happened in each game."""
    final = [BOTS[j['bot']](), BOTS[j['bot']]()]; out = []
    for opp, seed in j['games']:
        try: r, g = play(j['target'], opp, seed, final, check=True)
        except Exception as e: out.append(dict(err=repr(e))); continue
        out.append(dict(r=r, stall=g.reason == 'turn_limit', turns=g.turn_count, first=g.first, plays=list(g.plays[0])))
    return dict(opp=j['opp'], label=j['label'], out=out)


def run_deck_test(target, effort='standard', bot='careful', seed=1, progress=None, stop=None, note=None, n_workers=None):
    """Test one decklist: breed decks that beat it, then play it many times against random decks and those counters.
    The search always uses the fast bot; with bot='spike' the final games are played by Spike (fewer of them).
    Both parts run on every spare CPU core (one at a time if worker processes are not available)."""
    from balance import run_jobs
    P = COUNTER[effort]; t0 = time.time(); spike = bot in ('spike', 'planner')
    total = counter_units(P, bot); search = P['islands'] * P['gens'] * P['pop'] * P['games']
    stopped = lambda: bool(stop and stop())
    say = note or (lambda m: None)

    def moved(base, w):
        return lambda n: progress and progress(min(base + w * n, total), total)

    # 1. breed counter decks: fitness = win rate against the target deck only
    say(f'Breeding decks that beat yours ({P["islands"]} search' + ('es)' if P['islands'] > 1 else ')'))
    found = []

    def island_done(r):
        found.append(r); say(f'Search {len(found)} of {P["islands"]} finished: its best counter wins {r["best"]:.0%} against your deck')
    run_jobs([dict(P=P, target=target, seed=seed * 1000 + i, isl=i) for i in range(P['islands'])], island_done, stopped,
             n_workers=n_workers, note=note, played=moved(0, 1), fn=_counter_island)
    found.sort(key=lambda r: r['isl']); hists = [r['hist'] for r in found]
    cands = [d for r in found for d in r['cands']]
    if not cands: return dict(error='Stopped before any counter deck was found.')
    if progress: progress(search, total)

    # 2. the gauntlet: target vs random decks, then vs each counter, recording what happened in every game
    k = SPIKE_CUT if spike else 1; vrng = random.Random(seed + 99)
    card = {}                                                       # card -> [games played in, wins when played]
    tot = dict(games=0, wins=0, losses=0, draws=0, errors=0, error_sample=None, stalls=0, fast=0, opp_fast=0, win_turns=0, first_g=0, first_w=0, second_g=0, second_w=0)
    per = {}                                                        # opponent (-1 = random decks, else counter i) -> [target wins, target losses]
    games = [(-1, 'vs random deck', random_deck(random.Random(vrng.randrange(1 << 30)), sparr=13, runes=6, symbiotes=5, curve=False), vrng.randrange(1 << 30))
             for _ in range(int(P['rand'] * k))]
    games += [(i, f'vs counter {i + 1}', deck, vrng.randrange(1 << 30)) for i, deck in enumerate(cands) for _ in range(int(P['vs'] * k))]
    size = 3 if spike else 40; jobs = []; cur = []                 # a few games per job, one opponent per job
    for gm in games:
        if cur and (len(cur) == size or cur[-1][0] != gm[0]): jobs.append(cur); cur = []
        cur.append(gm)
    if cur: jobs.append(cur)
    jobs = [dict(target=target, bot=bot, opp=c[0][0], label=c[0][1], games=[(d, sd) for _o, _l, d, sd in c]) for c in jobs]
    left = {}
    for j in jobs: left[j['opp']] = left.get(j['opp'], 0) + 1

    def gaunt_done(res):
        o = res['opp']; s = per.setdefault(o, [0, 0])
        for x in res['out']:
            if 'err' in x:
                tot['errors'] += 1; tot['error_sample'] = tot['error_sample'] or f"{res['label']}: {x['err']}"; continue
            r = x['r']; tot['games'] += 1; tot['stalls'] += x['stall']
            if r == 0: tot['wins'] += 1; tot['win_turns'] += x['turns']; tot['fast'] += x['turns'] <= 4; s[0] += 1
            elif r == 1: tot['losses'] += 1; tot['opp_fast'] += x['turns'] <= 4; s[1] += 1
            else: tot['draws'] += 1
            f = 'first_' if x['first'] == 0 else 'second_'; tot[f + 'g'] += 1; tot[f + 'w'] += r == 0
            for c in x['plays']:
                cs = card.setdefault(c, [0, 0]); cs[0] += 1; cs[1] += r == 0
        left[o] -= 1
        if not left[o]: say('Played your deck against random decks' if o < 0 else f'Played your deck against counter {o + 1} of {len(cands)}')
    say(f'Playing your deck against random decks and the {len(cands)} counters' + (' (Spike)' if spike else ''))
    run_jobs(jobs, gaunt_done, stopped, n_workers=n_workers, note=note, played=moved(search, 1), fn=_gauntlet)        # the game count is already weighted by bot speed
    rw, rl = per.get(-1, [0, 0])
    counters = []
    for i, deck in enumerate(cands):
        if i not in per: continue
        cl, cw = per[i]                                             # the counter's wins are the target's losses
        lo, hi = wilson(cw, cw + cl)
        counters.append(dict(deck=deck_text(deck), cards=deck, rate=cw / max(cw + cl, 1), lo=lo, hi=hi, games=cw + cl))
    counters.sort(key=lambda c: -c['rate'])
    for i, c in enumerate(counters): c['name'] = f'Counter {i + 1}'

    # 3. what the counters have in common (compared with random decks)
    base = Counter(); NB = 1500
    for j in range(NB): base.update(set(start_deck(random.Random(j))) - {'Sparr'})
    N = len(counters); pres = Counter()
    for c in counters: pres.update(set(c['cards']) - {'Sparr'})
    beats = sorted((dict(card=n, share=v / N, base=base[n] / NB, lift=(v / N) / max(base[n] / NB, .005)) for n, v in pres.items()), key=lambda x: -x['share'] * min(x['lift'], 10))
    beats = [b for b in beats if b['share'] >= .5 and b['lift'] >= 1.5][:12]
    for c in counters: c.pop('cards')

    # 4. your cards: how often each gets played, and how the deck does when it does
    G = max(tot['games'], 1); W = tot['wins'] / max(tot['wins'] + tot['losses'], 1); copies = Counter(target)
    cards = []
    for n in sorted(set(target) - {'Sparr'}):
        pg, pw = card.get(n, [0, 0]); ng = G - pg; nw = tot['wins'] - pw
        cards.append(dict(card=n, copies=copies[n], played=pg / G, win_played=pw / pg if pg else None, win_not=nw / ng if ng else None))
    rlo, rhi = wilson(rw, rw + rl)
    return dict(effort=effort, bot=bot, seconds=round(time.time() - t0, 1), stopped=stopped(), hist=hists,
                vs_random=dict(rate=rw / max(rw + rl, 1), lo=rlo, hi=rhi, games=rw + rl), counters=counters, beats=beats, cards=cards,
                totals=tot, overall=W, first=tot['first_w'] / max(tot['first_g'], 1), second=tot['second_w'] / max(tot['second_g'], 1),
                avg_win_turn=tot['win_turns'] / max(tot['wins'], 1), fast_share=tot['fast'] / max(tot['wins'], 1), opp_fast_share=tot['opp_fast'] / max(tot['losses'], 1))


def deck_verdict(R):
    """Headline and plain-English notes for a deck test."""
    vr = R['vs_random']; best = R['counters'][0] if R['counters'] else None; T = R['totals']; notes = []
    if best and best['hi'] < .5: counter = ('none', 'Even the best counter the search could build still loses to it.')
    elif best and best['lo'] >= .62: counter = ('clear', f"{best['name']} beats it {best['rate']:.0%} of the time, so it has a real answer.")
    elif best: counter = ('weak', f"The best counter only wins {best['rate']:.0%}, so it is hard to answer.")
    else: counter = ('none', 'No counter was tested.')
    if vr['lo'] >= .72 and counter[0] != 'clear': head = ('BROKEN', 'Possibly broken: it crushes a random field and nothing found counters it well.')
    elif vr['lo'] >= .62 and counter[0] == 'none': head = ('BROKEN', 'Possibly broken: it beats a random field comfortably and no counter beats it.')
    elif vr['lo'] >= .62: head = ('VERY STRONG', 'Very strong, but it has answers.')
    elif vr['rate'] >= .55: head = ('STRONG', 'Strong: it beats most decks but can be countered.')
    elif vr['hi'] >= .45: head = ('BALANCED', 'Balanced: about as strong as an average deck.')
    else: head = ('WEAK', 'Weak: it loses to a random field more often than it wins.')
    if R['beats']: notes.append(('weak', 'Counters lean on ' + ', '.join(b['card'] for b in R['beats'][:5]) + '. Those cards showed up in most counter decks far more than in random decks.'))
    gap = R['first'] - R['second']
    if abs(gap) >= .1: notes.append(('info', f"It wins {R['first']:.0%} going first but {R['second']:.0%} going second." if gap > 0 else f"It does better going second ({R['second']:.0%}) than first ({R['first']:.0%})."))
    dead = [c['card'] for c in R['cards'] if c['played'] < .1 and c['copies'] >= 2]
    if dead: notes.append(('weak', 'Rarely played (dead weight): ' + ', '.join(dead) + '.'))
    mvp = [c for c in R['cards'] if c['played'] >= .3 and c['win_played'] is not None and c['win_not'] is not None and c['win_played'] - c['win_not'] >= .1]
    if mvp: notes.append(('good', 'Carries the deck: ' + ', '.join(c['card'] for c in sorted(mvp, key=lambda c: c['win_not'] - c['win_played'])[:5]) + ' (it wins clearly more often in games where these get played).'))
    if T['errors']: notes.append(('loop', f"Crashed the engine in {T['errors']} game(s): a rules bug or loophole. {T['error_sample'] or ''}"))
    if T['stalls'] >= 5 and T['stalls'] / max(T['games'], 1) >= .02: notes.append(('loop', f"{T['stalls']} game(s) never ended: possible endless loop or lock."))
    if T['fast'] >= 10 and R['fast_share'] >= .25 and R['fast_share'] >= 2 * R['opp_fast_share']: notes.append(('loop', f"{R['fast_share']:.0%} of its wins come by turn 4. That is unusually fast: check for a combo that ends games early."))
    return dict(head=head, counter=counter, notes=notes)
