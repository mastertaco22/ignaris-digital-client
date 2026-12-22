"""Proof that the unchanged playtester engine can be played from outside through RemoteSeat.

Plays full games where one or both seats answer every Decision with a random legal option (after a JSON round trip, as a
client would), checks the engine's own card-count invariant after each game, and checks that a seat's view never contains
the opponent's hand or any face-down Life Card.
Run: python server/tests/test_seat.py
"""
import json, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from ignaris_server.engine import Game, BOTS, decks, refresh_cards, card_list, engine   # noqa: E402
from ignaris_server.seat import RemoteSeat                                               # noqa: E402


def leaks(dec):
    v = dec['view']; me = dec['seat']; opp = v['players'][1 - me]
    assert opp['hand'] is None, 'opponent hand visible'
    for p in v['players']:
        for sl in p['life']: assert sl['up'] or sl['card'] is None, 'face-down Life Card visible'


def chooser(rng, stats):
    def ask(dec):
        json.loads(json.dumps(dec))            # everything a client receives must be plain JSON
        leaks(dec); stats[dec['what']] = stats.get(dec['what'], 0) + 1
        if dec['what'] == 'pick': stats['pick:' + dec['prompt']] = stats.get('pick:' + dec['prompt'], 0) + 1
        for o in dec['options']:
            if o['kind'] == 'life': assert '(face down)' in o['label'] or dec['view']['players'][o['owner']]['life'][o['index']]['up']
            if o['kind'] == 'charge': stats['charge'] = stats.get('charge', 0) + 1
        opts = dec['options']
        if dec['what'] in ('main', 'strike') and len(opts) > 1 and rng.random() < 0.85: return rng.randrange(len(opts) - 1)   # mostly act
        return rng.randrange(len(opts))
    return ask


def main(games=40):
    refresh_cards(); print(len(card_list()), 'cards in play (Card Studio list + edits)')
    stats = {}; done = 0
    for seed in range(games):
        rng = random.Random(seed)
        d0 = decks.random_deck(rng, sparr=14, runes=6, symbiotes=5); d1 = decks.random_deck(rng, sparr=14, runes=6, symbiotes=5)
        seat1 = RemoteSeat(ask=chooser(rng, stats)) if seed % 2 else BOTS['careful']()
        g = Game([d0, d1], [RemoteSeat(ask=chooser(rng, stats), manual_charge=seed % 3 == 0), seat1], seed=seed, max_turns=120, trace=True)
        g.play(); g.check(); done += 1
    print(f'{done} games completed through RemoteSeat; decisions answered: {stats}')


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
