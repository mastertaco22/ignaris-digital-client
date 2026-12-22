"""Capture a real mid-game moment from the engine for the battlefield prototype.

Plays Careful (you, seat 0) against Spike (seat 1) and keeps seat 0's view at the busiest Main Phase it sees, together
with the legal actions the engine offers at that moment, the recent game log and a few earlier views for animation tests.
Run: python tools/demo_snapshot.py  -> prototypes/data/demo-match.json
"""
import json, os, random, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
from ignaris_server.engine import Game, BOTS, decks            # noqa: E402
from ignaris_server.view import view                             # noqa: E402
from ignaris_server.seat import describe                         # noqa: E402

best = dict(score=-1)


def busy(v):
    a, b = v['players']
    return (len(a['field']) + len(b['field'])) * 3 + sum(len(e['symbiotes']) for p in v['players'] for e in p['field']) * 2 \
        + min(len(a['hand'] or []), 6) + sum(1 for p in v['players'] for sl in p['life'] if sl['up']) + len(a['graveyard'] + b['graveyard']) / 4 \
        + (5 if 2 <= len(a['life']) <= 3 else 0) + (4 if len(a['field']) >= 3 and len(b['field']) >= 2 else 0)


class Watcher(BOTS['careful']):
    def main(s, g, p, acts):
        if 5 <= g.turn_count <= 14 and acts and len(g.P[p].hand) >= 4:
            v = view(g, p); sc = busy(v)
            if sc > best['score']:
                best.update(score=sc, view=v, actions=[describe(g, p, a) for a in acts] + [dict(kind='end', label='End phase')], seed=g._seed)
        return super().main(g, p, acts)


for seed in range(30):
    rng = random.Random(seed)
    d0 = decks.random_deck(rng, sparr=14, runes=6, symbiotes=6, mix=(2, 1, 1)); d1 = decks.random_deck(rng, sparr=14, runes=6, symbiotes=5, mix=(1, 1, 2))
    g = Game([d0, d1], [Watcher(), BOTS['greedy']()], seed=seed, first=1, trace=True); g._seed = seed; g.play()

os.makedirs(os.path.join(ROOT, 'prototypes', 'data'), exist_ok=True)
out = dict(view=best['view'], actions=best['actions'], seed=best['seed'], names=['You', 'Spike (AI)'])
json.dump(out, open(os.path.join(ROOT, 'prototypes', 'data', 'demo-match.json'), 'w'), indent=1)
open(os.path.join(ROOT, 'prototypes', 'data', 'demo-match.js'), 'w').write('window.IGNARIS_DEMO_MATCH = ' + json.dumps(out) + ';\n')
v = best['view']
print('seed', best['seed'], 'turn', v['turn'], 'score', best['score'])
for p in v['players']:
    print(' P', p['seat'], 'life', len(p['life']), 'sparr', p['sparr'], 'hand', p['handCount'], 'deck', p['deck'], 'gy', len(p['graveyard']))
    for e in p['field']: print('    ', e['name'], e['type'], e['atk'], '/', e['hp'], 'weak' if e['weakened'] else '', [s['name'] for s in e['symbiotes']])
print(' hand', [c['name'] for c in v['players'][0]['hand']])
print(' actions', [a['label'] for a in best['actions']])
print('\n'.join(v['log'][-12:]))
