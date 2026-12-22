"""Card effects read from their wording.

A card whose effect is new, or was reworded since it was programmed (fx.py), is played from its text: the effect is split into
sentences, and each sentence is read as   [Once per turn,] [trigger,] [if condition,] [you may] [cost to] action [and action...]
with the standard Ignaris phrases (see PHRASES below and the Cards tab in the app). A sentence that cannot be read is reported,
with the reason, and the card then plays without that effect (or, for a card that was programmed, with its programmed effect).

parse(text, name, type) -> (clauses, problems); every function below that takes g plays a clause in a game."""
import re

ENTITY = ('BEAST', 'WARRIOR', 'LORD')
NUM = {'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'another': 1, 'any': 1, 'single': 1}
KIND = {'entity': None, 'entities': None, 'beast': 'BEAST', 'beasts': 'BEAST', 'warrior': 'WARRIOR', 'warriors': 'WARRIOR', 'lord': 'LORD', 'lords': 'LORD'}
PLURAL = {'entities', 'beasts', 'warriors', 'lords', 'cards', 'runes', 'symbiotes'}

PHRASES = [
    'When summoned, ...', 'When <name> is slayed, ...', 'When <name> is mutated, ...', 'When <name> attacks, ...', 'If <name> slays a Beast, ...',
    'At the start of your turn, ...', 'At the end of your turn, ...', 'Each time your opponent plays a Rune card, ...', 'Whenever a Beast is slayed, ...',
    'Once per turn, you may ...', 'Once per game, ...', 'You may exert <name> to ...', 'While you control <name>, Lords you control gain 100 ATK.',
    '<name> gains 50 ATK for each Lord you control.', 'if your opponent controls a Beast', 'if you control another Lord', 'if you control only Beasts',
    'if you have 2 Entities in your Graveyard', 'if <name> is the only Entity you control', 'if <name> is weakened',
    'draw 2 cards', 'collect a Rune card from your deck', 'collect 2 Symbiotes from your Graveyard', 'revive an Entity from your Graveyard',
    'Beasts you control gain 100 ATK/HP until the end of turn', 'an opponent\'s Entity loses 50 HP', 'slay an opponent\'s weakened Entity',
    'slay up to two level 5-8 Entities your opponent controls', 'return an opponent\'s Entity to their hand', 'negate an Entity\'s effect',
    'shatter one of your opponent\'s Life Cards', 'resurge 1 Sparr card', 'exert 2 Sparr cards to ...', 'your opponent exerts 1 Sparr card',
    'your opponent discards 1 card', 'take control of an opponent\'s Entity until the end of turn', 'exert an opponent\'s Entity',
    'weaken an opponent\'s Entity', 'an opponent\'s Entity cannot attack until your next turn', 'you cannot attack this turn',
    'look at / reveal ... (information only)']


class Unread(Exception): pass


def same_words(a, b):
    """Effect wording compared loosely: capitals, spacing, curly quotes and a final full stop do not count."""
    f = lambda t: re.sub(r'\s+', ' ', (t or '').replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"')).strip().rstrip('.').lower()
    return f(a) == f(b)


def num(w):
    w = (w or '').strip().lower()
    if w.isdigit(): return int(w)
    if w in NUM: return NUM[w]
    raise Unread(f'"{w}" is not a number')


# ================================================================ reading the text
def norm(text, name):
    t = text.replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"').replace('\u2013', '-').replace('\u2014', '-')
    t = re.sub(r'\([^)]*\)', ' ', t)                                         # reminder text
    if name:
        t = re.sub(r'\b' + re.escape(name) + r"\b", '~self', t, flags=re.I)
    t = t.lower()
    t = re.sub(r'(\d)\s*(atk|hp)\b', r'\1 \2', t)
    t = re.sub(r'\+(\d)', r'\1', t)
    t = re.sub(r'\b(slain|destroyed|killed)\b', 'slayed', t)
    t = re.sub(r'\bthis (entity|card)\b', '~self', t)
    t = re.sub(r'\b(the )?atk (and|&) hp\b', 'atk/hp', t)
    t = re.sub(r'\s+', ' ', t)
    return t


def sentences(t):
    out = []
    for s in re.split(r'(?<=[.!;])\s+|\.$', t):
        s = s.strip().rstrip('.!;').strip()
        if s: out.append(s)
    return out


TRIGGERS = [
    (r'(?:when|if|once) (?:~self is )?summoned', 'summon'), (r'(?:when|if|whenever) ~self is (?:normal )?summoned', 'summon'),
    (r'(?:when|if|whenever) ~self is revived', 'revived'),
    (r'(?:when|if|whenever) ~self is slayed', 'slain'), (r'(?:when|if|whenever) ~self is mutated', 'mutate'),
    (r'(?:when|if|whenever) ~self attacks', 'attack'), (r'(?:when|if|whenever) ~self slays (?:an? )?(entity|beast|warrior|lord)', 'slays'),
    (r'(?:when|if|whenever) ~self gains atk', 'self_gain_atk'), (r'(?:when|if|whenever) ~self gains hp', 'self_gain_hp'),
    (r'(?:when|if|whenever) (?:an?|any) (?:entity|card) gains atk', 'gain_atk'), (r'(?:when|if|whenever) (?:an?|any) (?:entity|card) gains hp', 'gain_hp'),
    (r'at the (?:start|beginning) of (?:each of )?your turns?', 'turn_start'), (r'at the end of (?:each of )?your turns?', 'turn_end'),
    (r'at the (?:start|beginning) of each turn', 'any_turn_start'),
    (r'(?:each time|whenever|when|if) (?:your |an |the )?opponent plays a rune(?: card)?', 'opp_rune'),
    (r'(?:each time|whenever|when|if) you play a rune(?: card)?', 'own_rune'),
    (r'(?:each time|whenever|when|if) (?:an?|any) (entity|beast|warrior|lord) (?:you control )?is slayed', 'ent_slain'),
    (r'(?:each time|whenever|when|if) (?:an?|any) (entity|beast|warrior|lord) your opponent controls is slayed', 'opp_slain'),
    (r'(?:each time|whenever|when|if) your opponent revives an entity', 'opp_revive'),
]


def cond(c):
    """A condition as (kind, args); raises Unread."""
    c = c.strip()
    m = re.fullmatch(r'your opponent controls (?:an?|any|at least one) (entity|beast|warrior|lord)', c)
    if m: return ('opp_has', KIND[m.group(1)], 1)
    m = re.fullmatch(r'your opponent controls (\w+) or more (entities|beasts|warriors|lords)', c)
    if m: return ('opp_has', KIND[m.group(2)], num(m.group(1)))
    m = re.fullmatch(r'your opponent controls more entities than you', c)
    if m: return ('opp_more',)
    m = re.fullmatch(r'you control (another|an?|any|at least one) (entity|beast|warrior|lord)', c)
    if m: return ('own_has', KIND[m.group(2)], 1, m.group(1) == 'another')
    m = re.fullmatch(r'you control (\w+) or more (?:other )?(entities|beasts|warriors|lords)', c)
    if m: return ('own_has', KIND[m.group(2)], num(m.group(1)), 'other' in c)
    m = re.fullmatch(r'you control only (beasts|warriors|lords)', c)
    if m: return ('only', KIND[m.group(1)])
    if re.fullmatch(r'you control all (?:3|three) entity types', c): return ('all_types',)
    m = re.fullmatch(r'you have (\w+)(?: or more)? (entities|cards|runes|rune cards|symbiotes|beasts|warriors|lords) in your graveyard', c)
    if m: return ('gy', m.group(2), num(m.group(1)))
    if re.fullmatch(r'~self is the only entity you control', c): return ('alone',)
    if re.fullmatch(r'~self is weakened', c): return ('weak',)
    if re.fullmatch(r'~self is not weakened', c): return ('not_weak',)
    m = re.fullmatch(r'your sparr level is (\d+) or (?:more|higher)', c)
    if m: return ('level', int(m.group(1)))
    m = re.fullmatch(r'you have (\w+) or (?:fewer|less) cards in your hand', c)
    if m: return ('hand_le', num(m.group(1)))
    m = re.fullmatch(r'your opponent has (\w+) or (?:fewer|less) life cards', c)
    if m: return ('life_le', num(m.group(1)))
    m = re.fullmatch(r'(\w+) is in play', c)
    if m and m.group(1) != '~self': return ('named', m.group(1))
    m = re.fullmatch(r'you (?:also )?control (\w+)', c)
    if m and m.group(1) not in ('~self', 'a', 'an', 'another', 'only', 'all'): return ('named_own', m.group(1))
    raise Unread(f'the condition "if {c}" is not one the playtester knows')


def target(s):
    """Entities an action works on: dict(self, side, kind, n, upto, filt). Raises Unread."""
    s = s.strip(' ,')
    s = re.sub(r'\s*,\s*', ' ', s)
    if s in ('~self', 'it', 'itself', '~self itself', 'that entity'): return dict(self=True)
    T = dict(self=False, side='any', kind=None, n=None, upto=False, filt=[], other=False)
    m = re.match(r"(all|each|every|both)\s+(?:of\s+)?(.*)$", s)
    if m: T['n'] = 'all'; s = m.group(2)
    else:
        m = re.match(r"up to (\w+)\s+(?:of\s+)?(.*)$", s)
        if m: T['n'] = num(m.group(1)); T['upto'] = True; s = m.group(2)
        else:
            m = re.match(r"(an|a|one|any|another|two|three|four|\d+)\s+(?:of\s+)?(.*)$", s)
            if m:
                T['n'] = num(m.group(1)); T['other'] = m.group(1) == 'another'; s = m.group(2)
    m = re.match(r"(your opponent's|your opponents'|opponent's|opponents'|opposing|opponent|enemy|the opponent's|their|your|the)\s+(.*)$", s)
    if m:
        w = m.group(1); s = m.group(2)
        if w in ('your',): T['side'] = 'own'
        elif w != 'the': T['side'] = 'opp'
    while True:
        m = re.match(r'level (\d+)\s*(?:-|to)\s*(\d+)\s+(.*)$', s) or re.match(r'level (\d+)()\s+(.*)$', s)
        if m: T['filt'].append(('lvl', int(m.group(1)), int(m.group(2) or m.group(1)))); s = m.group(3); continue
        m = re.match(r'(other|weakened|exerted|unexerted|mutated|non-weakened|defending)\s+(.*)$', s)
        if not m: break
        w = m.group(1); s = m.group(2)
        if w == 'other': T['other'] = True
        else: T['filt'].append(w)
    m = re.match(r"(entities|entity|beasts|beast|warriors|warrior|lords|lord)('s)?\b\s*(.*)$", s)
    if not m: raise Unread(f'"{s}" is not a kind of Entity the playtester knows')
    T['kind'] = KIND[m.group(1)]
    if T['n'] is None: T['n'] = 'all' if m.group(1) in PLURAL else 1
    s = m.group(3).strip()
    m = re.match(r"(you control|on your field|your opponent controls|that your opponent controls|on your opponent's field|on their field|in play|on the field)\b\s*(.*)$", s)
    if m:
        w = m.group(1); s = m.group(2)
        if w in ('you control', 'on your field'): T['side'] = 'own'
        elif 'opponent' in w or w == 'on their field': T['side'] = 'opp'
    while s:
        m = re.match(r'with (\d+) (?:atk|hp) or (?:less|lower|fewer)\b\s*(.*)$', s) or re.match(r'with (\d+) or (?:less|lower|fewer) (atk|hp)\b\s*(.*)$', s)
        if m:
            g = m.groups(); stat = 'atk' if 'atk' in s[:m.end(1) + 12] else 'hp'
            T['filt'].append(('stat_le', stat, int(g[0]))); s = g[-1]; continue
        m = re.match(r'with (\d+) or (?:more|higher|greater) (atk|hp)\b\s*(.*)$', s) or re.match(r'with (\d+) (atk|hp) or (?:more|higher)\b\s*(.*)$', s)
        if m: T['filt'].append(('stat_ge', m.group(2), int(m.group(1)))); s = m.group(3); continue
        m = re.match(r'(?:of )?level (\d+)\s*(?:-|to)\s*(\d+)\b\s*(.*)$', s)
        if m: T['filt'].append(('lvl', int(m.group(1)), int(m.group(2)))); s = m.group(3); continue
        m = re.match(r'(?:of )?level (\d+) or (lower|less|below|higher|more|above)\b\s*(.*)$', s)
        if m:
            lo = m.group(2) in ('higher', 'more', 'above'); T['filt'].append(('lvl', int(m.group(1)) if lo else 0, 99 if lo else int(m.group(1)))); s = m.group(3); continue
        m = re.match(r'(?:of )?level (\d+)\b\s*(.*)$', s)
        if m: T['filt'].append(('lvl', int(m.group(1)), int(m.group(1)))); s = m.group(2); continue
        m = re.match(r'(you control|your opponent controls|on your field|in play)\b\s*(.*)$', s)
        if m:
            if m.group(1) in ('you control', 'on your field'): T['side'] = 'own'
            elif 'opponent' in m.group(1): T['side'] = 'opp'
            s = m.group(2); continue
        raise Unread(f'"{s}" (describing which Entities) is not something the playtester can read')
    return T


def cardspec(s):
    """Cards to look for in a pile: (n, upto, kind, filt) with kind ENTITY type / 'ENTITY' / 'RUNE' / 'SYMBIOTE' / 'SPARR' / None."""
    s = s.strip(); n = 1; upto = False
    m = re.match(r'up to (\w+) (.*)$', s)
    if m: n = num(m.group(1)); upto = True; s = m.group(2)
    else:
        m = re.match(r'(an|a|one|any|two|three|four|\d+) (.*)$', s)
        if m: n = num(m.group(1)); s = m.group(2)
    s = re.sub(r'^(?:of )?(?:any |the |your )?', '', s)
    filt = []
    m = re.match(r'(?:level )?(\d+) or (lower|less|higher|more) (.*)$', s)
    if m:
        hi = m.group(2) in ('higher', 'more'); filt.append(('lvl', int(m.group(1)) if hi else 0, 99 if hi else int(m.group(1)))); s = m.group(3)
    m = re.match(r'level (\d+)\s*(?:-|to)\s*(\d+) (.*)$', s) or re.match(r'level (\d+) ()(.*)$', s)
    if m: lo = int(m.group(1)); hi = int(m.group(2) or lo); filt.append(('lvl', lo, hi)); s = m.group(3)
    m = re.match(r"(rune cards?|runes?|symbiotes?|symbiote cards?|sparr cards?|sparr|entities|entity|beasts?|warriors?|lords?|cards?|entity cards?)\b\s*(.*)$", s)
    if not m: raise Unread(f'"{s}" is not a kind of card the playtester knows')
    w = m.group(1); rest = m.group(2).strip()
    kind = ('RUNE' if 'rune' in w else 'SYMBIOTE' if 'symbiote' in w else 'SPARR' if 'sparr' in w else
            'ENTITY' if 'entit' in w else KIND.get(w.rstrip('s') if w.endswith('s') else w) if w.rstrip('s') in KIND else None)
    if w.startswith('card'): kind = None
    if rest:
        m = re.fullmatch(r'(?:except|other than) ~self', rest)
        if m: filt.append(('not_self',))
        else:
            m = re.fullmatch(r'(?:of )?level (\d+) or (lower|less)', rest)
            if m: filt.append(('lvl', 0, int(m.group(1))))
            else: raise Unread(f'"{rest}" is not something the playtester can read')
    return n, upto, kind, filt


DUR = r'(?:\s+(until (?:the )?end of (?:the |this )?turn|this turn|until slayed|until it is slayed|until your next turn|permanently|until it leaves the field))?$'


def action(s):
    """One action as a tuple; raises Unread."""
    s = s.strip().rstrip(',')
    s = re.sub(r'^(?:then|and|also)\s+', '', s)
    s = re.sub(r'^you (?:may|can) (?:also )?', '', s)
    s = re.sub(r'^you ', '', s) if re.match(r'^you (draw|collect|gain|revive|look|reveal|shatter|resurge|exert|slay|summon|add)\b', s) else s
    m = re.fullmatch(r'draw (\w+) cards?', s) or re.fullmatch(r'draw (a) card', s)
    if m: return ('draw', num(m.group(1)))
    m = re.fullmatch(r'(?:look at|reveal) (?:the )?top (\w+) cards? (?:of|from) your deck(?:,)? (?:and|then) (?:add|put|take) (\w+)(?: of them)? (?:to|in(?:to)?) your hand', s) or \
        re.fullmatch(r'(?:look at|reveal) (\w+) cards? from the top of your deck(?:,)? (?:and|then) (?:add|put|take) (\w+)(?: of them)? (?:to|in(?:to)?) your hand', s)
    if m: return ('dig', num(m.group(1)), num(m.group(2)), 'deck')
    m = re.fullmatch(r'(?:revive|return) (.+?) from your graveyard (?:and add (?:it|them) )?(?:to|in(?:to)?) your hand', s)
    if m: return ('collect', cardspec(m.group(1)), 'gy')
    m = re.fullmatch(r'(?:collect|search your (?:deck|graveyard) for|add|take|return) (.+?) from (?:your|the top of your) (deck|graveyard)(?: (?:and add (?:it|them) )?(?:to|in(?:to)?) your hand)?', s)
    if m: return ('collect', cardspec(m.group(1)), 'gy' if m.group(2) == 'graveyard' else 'deck')
    m = re.fullmatch(r'(?:special )?(?:revive|summon) (.+?) from your graveyard( for free| without paying (?:its|the) (?:graveyard|gy) cost)?' + DUR, s)
    if m: return ('revive', cardspec(m.group(1)), bool(m.group(2)))
    m = re.fullmatch(r'(?:special )?summon (.+?) from your (hand|deck)(?: for free)?', s)
    if m: return ('summon_from', cardspec(m.group(1)), m.group(2))
    m = re.fullmatch(r'(.*?)\s*(gains?|loses?|gets?|get) (\d+) (atk/hp|atk|hp)(?: (?:for each|per) (.+?))?,?' + DUR, s)
    if m:
        who = m.group(1) or '~self'; n = int(m.group(3)) * (-1 if m.group(2).startswith('lose') else 1)
        each = m.group(5); dur = m.group(6) or ''
        return ('stat', target(who), m.group(4), n, each_spec(each) if each else None, temp_of(dur))
    m = re.fullmatch(r'give (.+?) (\d+) (atk/hp|atk|hp)' + DUR, s)
    if m: return ('stat', target(m.group(1)), m.group(3), int(m.group(2)), None, temp_of(m.group(4) or ''))
    m = re.fullmatch(r'weaken the hp of (.+?)' + DUR, s)
    if m: return ('weaken', target(m.group(1)))
    m = re.fullmatch(r'(?:weaken|decrease|lower) the hp of (.+?) by (\d+)' + DUR, s) or re.fullmatch(r"(.+?)'s? hp (?:decreases|is lowered) by (\d+)(?: hp)?" + DUR, s)
    if m: return ('stat', target(m.group(1)), 'hp', -int(m.group(2)), None, temp_of(m.group(3) or ''))
    m = re.fullmatch(r'deal (\d+) damage to (.+)', s)
    if m: return ('stat', target(m.group(2)), 'hp', -int(m.group(1)), None, False)
    m = re.fullmatch(r'slay (.+)', s) or re.fullmatch(r'(.+?) (?:is|are) slayed', s) or re.fullmatch(r'destroy (.+)', s)
    if m: return ('slay', target(m.group(1)))
    m = re.fullmatch(r"return (.+?) (?:back )?(?:to|in(?:to)?) (?:their|its|your|the) (?:owner's |owners' )?hands?", s)
    if m: return ('bounce', target(m.group(1)))
    m = re.fullmatch(r"negate (?:the effects? of )?(.+?)(?:'s|') effects?" + DUR, s) or re.fullmatch(r"negate the effects? of (.+?)" + DUR, s)
    if m: return ('negate', target(m.group(1)))
    m = re.fullmatch(r"shatter (\w+)(?: of)? (?:your )?opponent'?s'? life cards?", s) or re.fullmatch(r"shatter (\w+) life cards? (?:of )?your opponent(?: controls)?", s)
    if m: return ('shatter', num(m.group(1)))
    m = re.fullmatch(r'resurge (\w+) sparr(?: cards?)?', s)
    if m: return ('resurge', num(m.group(1)))
    m = re.fullmatch(r'resurge (.+)', s)
    if m: return ('ready', target(m.group(1)))
    m = re.fullmatch(r'(?:your opponent|opponent) (?:must )?(?:also )?exerts? (\w+)(?: of their)? sparr(?: cards?)?', s)
    if m: return ('opp_exert', num(m.group(1)))
    m = re.fullmatch(r'(?:your opponent|opponent) (?:must )?discards? (\w+) cards?(?: from their hand)?( at random)?', s) or re.fullmatch(r"discard (\w+) cards? from your opponent's hand( at random)?", s)
    if m: return ('opp_discard', num(m.group(1)))
    m = re.fullmatch(r'(?:take|gain) control of (.+?)(?: until (?:the )?end of (?:the )?turn)?', s)
    if m: return ('steal', target(m.group(1)))
    m = re.fullmatch(r'weaken (.+?)' + DUR, s)
    if m: return ('weaken', target(m.group(1)))
    m = re.fullmatch(r'(.+?) (?:cannot|can not|can\'t) attack(?: until your next turn| this turn| next turn)?', s)
    if m and m.group(1) not in ('you', 'your opponent'): return ('para', target(m.group(1)))
    if re.fullmatch(r'you (?:cannot|can not|can\'t) attack this turn', s) or re.fullmatch(r'(?:cannot|can not|can\'t) attack this turn', s): return ('no_attack',)
    m = re.fullmatch(r'exert (.+)', s)
    if m and 'sparr' not in s: return ('exert', target(m.group(1)))
    m = re.fullmatch(r'ready (.+)', s) or re.fullmatch(r'unexert (.+)', s)
    if m: return ('ready', target(m.group(1)))
    if re.match(r'(?:look at|reveal|view|see|peek at)\b', s) and not re.search(r'\bto (?:slay|draw|collect|return|negate|shatter|summon|revive)\b', s) or re.match(r'your opponent reveals\b', s) or s in ('shuffle your deck', 'they shuffle their deck', 'then discard'):
        return ('info',)
    raise Unread(f'"{s}" is not an action the playtester knows')


def temp_of(dur): return bool(dur) and ('turn' in dur and 'next' not in dur or dur == 'this turn')


def each_spec(s):
    s = s.strip()
    m = re.fullmatch(r'(?:other )?(entity|beast|warrior|lord) (?:you control|on your field)', s)
    if m: return ('own', KIND[m.group(1)], 'other' in s)
    m = re.fullmatch(r'(entity|beast|warrior|lord) (?:your opponent controls|on your opponent\'s field)', s)
    if m: return ('opp', KIND[m.group(1)], False)
    m = re.fullmatch(r'(card|entity|rune|rune card|symbiote) in your graveyard', s)
    if m: return ('gy', m.group(1), False)
    m = re.fullmatch(r'symbiote (?:mutated to|on|attached to) ~self', s)
    if m: return ('syms', None, False)
    m = re.fullmatch(r'card in your hand', s)
    if m: return ('hand', None, False)
    raise Unread(f'"for each {s}" is not something the playtester can count')


ACT_START = r'(?:draw|collect|search|add|revive|summon|special summon|slay|destroy|return|negate|shatter|resurge|exert|take|gain control|weaken|look|reveal|discard|deal|ready|unexert|your opponent|you|~self|it|all|each|every|an?|one|two|up to|beasts|warriors|lords|entities|then)\b'


def split_actions(s):
    try:
        action(s); return [s]                                               # the whole thing reads as one action ("look at 2 ... and add one to your hand")
    except Unread: pass
    parts = re.split(r',?\s+(?:and then|then|and also|and)\s+(?=' + ACT_START + r')|,\s+(?=(?:then\s+)?(?:draw|collect|slay|return|negate|shatter|resurge|revive|summon|exert|weaken|discard|deal)\b)', s)
    return [p for p in parts if p and p.strip()]


def clause(s, typ):
    """One sentence as a clause dict; raises Unread."""
    C = dict(trig=None, arg=None, limit=None, cond=[], may=False, cost=[], acts=[], text=s, static=False)
    m = re.match(r'once per (turn|game),?\s*(.*)$', s)
    if m: C['limit'] = m.group(1); s = m.group(2)
    for pat, trig in TRIGGERS:
        m = re.match(pat + r'\b,?\s*(.*)$', s)
        if m:
            C['trig'] = trig; C['arg'] = KIND.get(m.group(1)) if m.lastindex and m.lastindex > 1 else None; s = m.group(m.lastindex); break
    if not C['limit']:
        m = re.match(r'once per (turn|game),?\s*(.*)$', s)
        if m: C['limit'] = m.group(1); s = m.group(2)
    while True:
        m = re.match(r'(?:if|as long as) (.+?),\s*(.*)$', s)
        if not m: break
        C['cond'].append(cond(m.group(1))); s = m.group(2)
    m = re.match(r'while (?:you control ~self|~self is (?:on your field|in play|on the field)),?\s*(.*)$', s)
    if m: C['static'] = True; s = m.group(1)
    m = re.match(r'(?:you may|you can|may)\s+(.*)$', s)
    if m: C['may'] = True; s = m.group(1)
    m = re.match(r'(?:exert|pay) (\w+) (?:of your )?sparr(?: cards?)?(?: to| and)\s+(.*)$', s)
    if m: C['cost'].append(('sparr', num(m.group(1)))); s = m.group(2)
    m = re.match(r'exert ~self(?: to| and)\s+(.*)$', s)
    if m: C['cost'].append(('self',)); s = m.group(1)
    m = re.match(r'discard (\w+) cards? (?:from your hand )?(?:to|and)\s+(.*)$', s)
    if m: C['cost'].append(('discard', num(m.group(1)))); s = m.group(2)
    m = re.match(r'(?:you may|you can|may)\s+(.*)$', s)
    if m: C['may'] = True; s = m.group(1)
    m = re.match(r'(?:reveal|look at) .+? to\s+((?:slay|draw|collect|return|negate|shatter|summon|revive|gain|exert|resurge)\b.*)$', s)
    if m: s = m.group(1)
    if C['trig'] is None:
        m = re.match(r'(.+?) (each time|whenever|every time) (.+?)(,? until (?:it is )?slayed)?$', s)
        if m:
            for pat, trig in TRIGGERS:
                mm = re.fullmatch(pat.replace(r'(?:each time|whenever|when|if)', '').replace(r'(?:when|if|whenever)', '').strip(), m.group(3))
                if mm or re.fullmatch(pat, 'whenever ' + m.group(3)):
                    mm = mm or re.fullmatch(pat, 'whenever ' + m.group(3))
                    C['trig'] = trig; C['arg'] = KIND.get(mm.group(1)) if mm.lastindex else None; s = m.group(1); break
    for part in split_actions(s): C['acts'].append(action(part))
    if not C['acts']: raise Unread('no action')
    return C


def parse(text, name='', typ=''):
    """(clauses, problems) for an effect. Sentences that only explain or say to shuffle are skipped."""
    t = norm(text or '', name); out = []; problems = []
    for s in sentences(t):
        if re.fullmatch(r'(?:then )?shuffle (?:your|their) deck|(?:then )?discard (?:~self|it)(?: then| on your next turn)?|information only', s): continue
        m = re.fullmatch(r'if you do,?\s*(.*)', s)
        if m and out and out[-1]['cost']:
            try:
                for part in split_actions(m.group(1)): out[-1]['acts'].append(action(part))
            except Unread as e: problems.append(f'{s[0].upper()}{s[1:]}: {e}')
            continue
        if re.fullmatch(r'(?:then )?(?:discard|send|put) the others?(?: cards?)?(?: (?:to|in(?:to)?) your graveyard)?', s) and out and out[-1]['acts'] and out[-1]['acts'][-1][0] == 'dig':
            a = out[-1]['acts'][-1]; out[-1]['acts'][-1] = a[:3] + ('gy',); continue
        try:
            m = re.match(r'(?:once per turn,?\s*)?you may (?:exert|pay) (\w+) (?:of your )?sparr(?: cards?)?$', s)
            if m:                                                         # "You may exert 2 Sparr cards. If you do, ..."
                out.append(dict(trig=None, arg=None, limit='turn' if s.startswith('once') else None, cond=[], may=True, cost=[('sparr', num(m.group(1)))], acts=[], text=s, static=False)); continue
            c = clause(s, typ)
            prev = out[-1] if out else None
            if prev and c['trig'] is None and not c['limit'] and not c['static'] and prev['trig'] not in (None, 'ability') and not prev['static'] and typ in ENTITY:
                prev.setdefault('then', []).append(c)               # "When summoned, ... . You may also ..." belongs to the same trigger
            elif prev and c['trig'] is None and not c['limit'] and re.match(r'if .+ also\b', s) and typ in ENTITY:
                prev.setdefault('then', []).append(c)
            else: out.append(c)
        except Unread as e: problems.append(f'"{s[0].upper()}{s[1:]}": {e}')
    out = [c for c in out if c['acts']] if not problems else out
    for c in out:
        if c['trig'] is None and not c['static'] and typ in ENTITY:
            # a plain "X gains N ATK" on an Entity is always on; anything else without a trigger is an ability you choose to use
            if all(a[0] == 'stat' and not a[5] for a in c['acts']) and not c['limit'] and not c['cost'] and not c['may']: c['static'] = True
            else: c['trig'] = 'ability'
        if c['static'] and not all(a[0] == 'stat' for a in c['acts']):
            problems.append(f'"{c["text"]}": only stat bonuses can be always-on'); c['static'] = False; c['trig'] = 'ability'
    return out, problems


def describe(clauses):
    """A short plain summary of what was read, for the Cards tab."""
    W = dict(summon='when summoned', revived='when revived', slain='when slayed', mutate='when mutated', attack='when it attacks', slays='when it slays',
             self_gain_atk='when it gains ATK', self_gain_hp='when it gains HP', gain_atk='when an Entity gains ATK', gain_hp='when an Entity gains HP',
             turn_start='at the start of your turn', turn_end='at the end of your turn', any_turn_start='at the start of each turn',
             opp_rune='when the opponent plays a Rune', own_rune='when you play a Rune', ent_slain='when an Entity is slayed',
             opp_slain="when an opponent's Entity is slayed", opp_revive='when the opponent revives', ability='an ability you use')
    out = []
    for c in clauses:
        w = 'always on' if c['static'] else W.get(c['trig'], 'when played')
        if c['limit']: w += f', once per {c["limit"]}'
        if c['cond']: w += ', if ' + ' and '.join(k[0].replace('_', ' ') for k in c['cond'])
        if c['cost']: w += ', paying ' + ' and '.join(('exert ' + str(k[1]) + ' Sparr') if k[0] == 'sparr' else 'exert itself' if k[0] == 'self' else f'discard {k[1]}' for k in c['cost'])
        acts = []
        for a in c['acts']:
            k = a[0]
            if k == 'stat': acts.append(f'{"+" if a[3] > 0 else ""}{a[3]} {a[2].upper()}{" for each" if a[4] else ""}{" this turn" if a[5] else ""}')
            elif k == 'dig': acts.append(f'look at {a[1]}, keep {a[2]}')
            elif k in ('draw', 'resurge', 'shatter', 'opp_exert', 'opp_discard'): acts.append(f'{k.replace("_", " ")} {a[1]}')
            elif k in ('collect', 'revive', 'summon_from'): acts.append(f'{k.replace("_", " ")} {a[1][0]} {(a[1][2] or "card").lower()}')
            else: acts.append(k.replace('_', ' '))
        out.append(f'{w}: {", ".join(acts)}')
    return '; '.join(out)


# ================================================================ playing it
def _fx():
    import fx
    return fx


def clauses_of(e):
    """The read effect an Entity plays (its own, or the one it copied), or None."""
    from engine import DEFS
    n = e.fxn
    if n and n.startswith('#'): return (DEFS.get(n[1:]) or {}).get('tfx')
    if n: return None
    return e.d.get('tfx')


def ents(g, p, e, T, exclude_self=False):
    """Every Entity a target description can pick from, for controller p."""
    if T.get('self'): return [e] if e is not None and e in g.P[e.ctrl].field else []
    sides = (p,) if T['side'] == 'own' else (1 - p,) if T['side'] == 'opp' else (0, 1)
    out = []
    for q in sides:
        for x in g.P[q].field:
            if x.noslot and x.fxn == 'stay': continue
            if T['kind'] and x.type != T['kind']: continue
            if (T['other'] or exclude_self) and x is e: continue
            ok = True
            for f in T['filt']:
                if f == 'weakened': ok = g.weakened(x)
                elif f == 'non-weakened': ok = not g.weakened(x)
                elif f == 'exerted': ok = x.exerted
                elif f in ('unexerted', 'defending'): ok = not x.exerted
                elif f == 'mutated': ok = bool(x.syms)
                elif f[0] == 'lvl': ok = f[1] <= (x.d['level'] or 0) <= f[2]
                elif f[0] == 'stat_le': ok = (g.atk(x) if f[1] == 'atk' else g.hp(x)) <= f[2]
                elif f[0] == 'stat_ge': ok = (g.atk(x) if f[1] == 'atk' else g.hp(x)) >= f[2]
                if not ok: break
            if ok and not (q != p and x.prot and e is None): out.append(x)        # Forcefield: protected from Runes
    return out


def harmful(a):
    k = a[0]
    return k in ('slay', 'bounce', 'negate', 'steal', 'weaken', 'para', 'exert') or (k == 'stat' and a[3] < 0)


def choose(g, p, e, a, T):
    """The Entities an action lands on: all of them, or the best ones for the player using it."""
    pool = ents(g, p, e, T)
    if T.get('self') or T['n'] == 'all': return pool
    fx = _fx(); bad = harmful(a)
    key = (lambda x: (fx.evalue(g, x) if x.ctrl != p else -fx.evalue(g, x) - 50)) if bad else (lambda x: (fx.evalue(g, x) if x.ctrl == p else -fx.evalue(g, x) - 50))
    out = []
    for _ in range(T['n']):
        c = [x for x in pool if x not in out]
        if not c: break
        if T['upto'] and bad and key(max(c, key=key)) < 0: break                   # "up to": skip your own Entities
        out.append(g.pick(p, 'tx_target', c, key=key))
    return out


def card_ok(spec, c, src_name):
    n, upto, kind, filt = spec; d = c.d; t = d['type']
    if kind == 'ENTITY' and t not in ENTITY: return False
    if kind in ENTITY and t != kind: return False
    if kind in ('RUNE', 'SYMBIOTE', 'SPARR') and t != kind: return False
    for f in filt:
        if f[0] == 'lvl' and not (t in ENTITY + ('RUNE',) and f[1] <= (d['level'] or 0) <= f[2]): return False
        if f[0] == 'not_self' and d['name'] == src_name: return False
    return True


def count(g, p, e, spec):
    side, kind, other = spec
    if side in ('own', 'opp'):
        q = p if side == 'own' else 1 - p
        return sum(1 for x in g.P[q].field if (kind is None or x.type == kind) and not (other and x is e) and not x.noslot)
    if side == 'gy':
        k = kind; P = g.P[p]
        return sum(1 for c in P.gy if k == 'card' or (k == 'entity' and c.d['type'] in ENTITY) or (k.startswith('rune') and c.d['type'] == 'RUNE') or (k == 'symbiote' and c.d['type'] == 'SYMBIOTE'))
    if side == 'syms': return len(e.syms) if e is not None else 0
    if side == 'hand': return len(g.P[p].hand)
    return 0


def check(g, p, e, C):
    P = g.P[p]; O = g.P[1 - p]
    for k in C['cond']:
        w = k[0]
        if w == 'opp_has' and sum(1 for x in O.field if (k[1] is None or x.type == k[1]) and not x.noslot) < k[2]: return False
        if w == 'own_has' and sum(1 for x in P.field if (k[1] is None or x.type == k[1]) and not x.noslot and not (k[3] and x is e)) < k[2]: return False
        if w == 'opp_more' and not len(O.field) > len(P.field): return False
        if w == 'only' and not all(x.type == k[1] for x in P.field if not x.noslot): return False
        if w == 'all_types' and not {x.type for x in P.field} >= set(ENTITY): return False
        if w == 'gy':
            kind = k[1]; n = sum(1 for c in P.gy if kind == 'cards' or (kind == 'entities' and c.d['type'] in ENTITY) or ('rune' in kind and c.d['type'] == 'RUNE')
                                 or (kind == 'symbiotes' and c.d['type'] == 'SYMBIOTE') or (kind.rstrip('s').upper() == c.d['type']))
            if n < k[2]: return False
        if w == 'alone' and not (e is not None and [x for x in P.field if not x.noslot] == [e]): return False
        if w == 'weak' and not (e is not None and g.weakened(e)): return False
        if w == 'not_weak' and (e is None or g.weakened(e)): return False
        if w == 'level' and P.level < k[1]: return False
        if w == 'hand_le' and len(P.hand) > k[1]: return False
        if w == 'life_le' and len(O.life) > k[1]: return False
        if w == 'named' and not any(x.name.lower() == k[1] or x.d['name'].lower() == k[1] for q in (0, 1) for x in g.P[q].field): return False
        if w == 'named_own' and not any(x.d['name'].lower() == k[1] for x in P.field): return False
    for c in C['cost']:
        if c[0] == 'sparr' and P.level < c[1]: return False
        if c[0] == 'self' and (e is None or e.exerted): return False
        if c[0] == 'discard' and len(P.hand) < c[1]: return False
    return True


def useful(g, p, e, a):
    """Whether an action can do anything right now."""
    k = a[0]; P = g.P[p]; O = g.P[1 - p]
    if k in ('stat', 'slay', 'bounce', 'negate', 'steal', 'weaken', 'para', 'exert', 'ready'): return bool(ents(g, p, e, a[1]))
    if k in ('draw', 'dig'): return bool(P.deck)
    if k == 'collect': return any(card_ok(a[1], c, e.d['name'] if e else '') for c in (P.gy if a[2] == 'gy' else P.deck))
    if k == 'revive': return g.slots(p) < 4 and any(card_ok(a[1], c, '') and c.d['type'] in ENTITY and (a[2] or c.d['gy_cost'] <= P.level) for c in P.gy)
    if k == 'summon_from': return g.slots(p) < 4 and any(card_ok(a[1], c, '') and c.d['type'] in ENTITY for c in (P.hand if a[2] == 'hand' else P.deck))
    if k == 'shatter': return bool(O.life)
    if k == 'resurge': return P.exerted > 0
    if k == 'opp_exert': return O.level > 0
    if k == 'opp_discard': return bool(O.hand)
    return k in ('no_attack',)


def worth(g, p, e, C):
    """How much a bot wants to use this clause now (0 = not worth it)."""
    fx = _fx(); v = 0
    for a in C['acts']:
        k = a[0]
        if not useful(g, p, e, a): continue
        if k == 'draw': v += 7 * a[1]
        elif k == 'dig': v += 7 * a[2]
        elif k == 'collect': v += 7 * a[1][0]
        elif k in ('revive', 'summon_from'): v += 14
        elif k == 'shatter': v += 25 * a[1]
        elif k == 'resurge': v += 4 * min(a[1], g.P[p].exerted)
        elif k == 'opp_exert': v += 4 * a[1]
        elif k == 'opp_discard': v += 6 * a[1]
        elif k == 'no_attack': v -= 6
        elif k in ('slay', 'bounce', 'negate', 'steal', 'weaken', 'para', 'exert', 'stat', 'ready'):
            T = a[1]; pool = ents(g, p, e, T); n = len(pool) if T.get('self') or T['n'] == 'all' else T['n']
            sign = -1 if harmful(a) else 1
            gain = sum(fx.evalue(g, x) * (1 if x.ctrl != p else -1) * -sign for x in pool) if (T.get('self') or T['n'] == 'all') else \
                max((fx.evalue(g, x) * (1 if x.ctrl != p else -1) * -sign for x in pool), default=0) * n
            scale = dict(slay=3, bounce=2, steal=1.5, negate=1, weaken=1, para=1, exert=1, ready=1).get(k, abs(a[3]) / 100 if k == 'stat' else 1)
            v += gain * scale + (4 if gain > 0 else 0)
    for c in C['cost']:
        if c[0] == 'sparr': v -= 3 * c[1]
        elif c[0] == 'self': v -= 5
        elif c[0] == 'discard': v -= 6 * c[1]
    return v


def run(g, p, e, C, card=None, forced=False):
    """Play one clause for player p (source Entity e, or a Rune card). Returns True if it did anything."""
    fx = _fx(); P = g.P[p]; O = g.P[1 - p]
    if g.winner is not None or not check(g, p, e, C): return False
    if not any(useful(g, p, e, a) for a in C['acts']) and not C['cost']: return False
    if C['may'] and not forced and not g.may(p, 'tx_may', key=lambda yes: (1 if worth(g, p, e, C) > 0 else -1) if yes else 0): return False
    for c in C['cost']:
        if c[0] == 'sparr': P.exerted += c[1]
        elif c[0] == 'self': e.exerted = True
        elif c[0] == 'discard':
            for _ in range(c[1]):
                if P.hand: P.gy.append(P.hand.pop(g.bots[p].discard(g, p)))
    src = (e.label if e is not None else card.d['name'] if card is not None else '?'); g.ev(f'  P{p} {src}: {C["text"]}')
    for a in C['acts']:
        if g.winner is not None: break
        k = a[0]
        if k == 'draw': g.draw(p, a[1])
        elif k == 'collect':
            n, upto, kind, filt = a[1]; nm = e.d['name'] if e else card.d['name'] if card else ''
            fx.collect(g, p, lambda c: card_ok(a[1], c, nm), n=n, src='gy' if a[2] == 'gy' else 'deck')
        elif k == 'revive':
            opts = [c for c in P.gy if card_ok(a[1], c, '') and c.d['type'] in ENTITY and (a[2] or c.d['gy_cost'] <= P.level)]
            for _ in range(a[1][0]):
                opts = [c for c in opts if c in P.gy]
                if not opts or g.slots(p) >= 4: break
                c = g.pick(p, 'tx_revive', opts, key=lambda c: fx.val(c.d)); g.revive(p, c, pay=not a[2])
        elif k == 'summon_from':
            pile = P.hand if a[2] == 'hand' else P.deck
            for _ in range(a[1][0]):
                opts = [c for c in pile if card_ok(a[1], c, '') and c.d['type'] in ENTITY]
                if not opts or g.slots(p) >= 4: break
                c = g.pick(p, 'tx_summon', opts, key=lambda c: fx.val(c.d)); pile.remove(c); g.summon(p, c, 'effect')
            if a[2] == 'deck': g.rng.shuffle(P.deck)
        elif k == 'shatter':
            for _ in range(a[1]):
                if O.life and g.winner is None: g.shatter(1 - p, g.pick(p, 'tx_shatter', O.life, key=lambda s: 0.5 if not s.up else (0 if s.card.d['type'] in ENTITY else 1)))
        elif k == 'resurge': P.exerted = max(0, P.exerted - a[1])
        elif k == 'opp_exert': O.exerted = min(O.charged, O.exerted + a[1])
        elif k == 'dig':
            top = [P.deck.pop() for _ in range(min(a[1], len(P.deck)))]
            for _ in range(a[2]):
                if top: c = g.pick(p, 'tx_dig', top, key=lambda c: fx.val(c.d)); top.remove(c); P.hand.append(c)
            if a[3] == 'gy': P.gy.extend(top)
            else: P.deck.extend(top); g.rng.shuffle(P.deck)
        elif k == 'opp_discard':
            for _ in range(a[1]):
                if O.hand: O.gy.append(O.hand.pop(g.rng.randrange(len(O.hand))))
        elif k == 'no_attack': P.no_attack = True
        elif k == 'info': pass
        else:
            T = a[1]
            for x in choose(g, p, e, a, T):
                if x not in g.P[x.ctrl].field: continue
                if k == 'stat':
                    n = a[3] * (count(g, p, e, a[4]) if a[4] else 1)
                    if not n: continue
                    atk = n if a[2] in ('atk', 'atk/hp') else 0; hp = n if a[2] in ('hp', 'atk/hp') else 0
                    if hp < 0 and not a[5]: x.pen += -hp; hp = 0
                    if atk or hp: g.mod(x, atk=atk, hp=hp, temp=a[5])
                    if g.hp(x) <= 0 and x in g.P[x.ctrl].field: g.slay(x, by=[e] if e is not None else ())
                elif k == 'slay': g.slay(x, by=[e] if e is not None else ())
                elif k == 'bounce': g.bounce(x)
                elif k == 'negate':
                    if x is not e: x.neg = e if e is not None else 'rune'
                elif k == 'steal':
                    if x.ctrl != p: fx.steal(g, p, x)
                elif k == 'weaken': x.fw = ('tx', p)
                elif k == 'para': x.para = ('tx', p)
                elif k == 'exert': x.exerted = True
                elif k == 'ready': x.exerted = False
    for sub in C.get('then') or []: run(g, p, e, sub, card=card)
    return True


def until_next_turn(g, p):
    """Text effects that last 'until your next turn' (weaken, cannot attack) end when p's turn starts."""
    for q in (0, 1):
        for x in g.P[q].field:
            if x.fw == ('tx', p): x.fw = None
            if x.para == ('tx', p): x.para = None
            if x.neg == 'rune': pass


def fire(g, p, e, trig, arg=None):
    """Run every clause of e with this trigger (in order). Once-per-turn and once-per-game limits apply."""
    cl = clauses_of(e)
    if not cl: return
    for i, C in enumerate(cl):
        if C['trig'] != trig or C['static']: continue
        if trig in ('slays', 'ent_slain', 'opp_slain') and C['arg'] and arg != C['arg']: continue
        if not limit_ok(g, p, e, i, C): continue
        if run(g, p, e, C): mark_used(g, p, e, i, C)


def limit_ok(g, p, e, i, C):
    if C['limit'] == 'turn': return e.used.get(('tx', i)) != g.turn_count
    if C['limit'] == 'game': return ('tx', e.d['name'], i) not in g.once[p]
    return True


def mark_used(g, p, e, i, C):
    if C['limit'] == 'turn': e.used[('tx', i)] = g.turn_count
    elif C['limit'] == 'game': g.once[p].add(('tx', e.d['name'], i))


def everyone(g, trig, arg=None, only=None):
    """Fire a trigger on every Entity with read effects (only: a player)."""
    for q in (0, 1) if only is None else (only,):
        for x in list(g.P[q].field):
            if x in g.P[q].field and _fx().active(x) and clauses_of(x): fire(g, q, x, trig, arg)


# ---------------------------------------------------------------- always-on stat bonuses
def dyn(g, e, stat):
    v = 0
    for q in (0, 1):
        for x in g.P[q].field:
            cl = clauses_of(x)
            if not cl or not _fx().active(x): continue
            for C in cl:
                if not C['static'] or not check(g, q, x, dict(C, cost=[])): continue
                for a in C['acts']:
                    if a[0] != 'stat' or a[5] or (stat not in a[2]): continue
                    T = a[1]
                    if T.get('self'):
                        if x is not e: continue
                    elif not (e in ents(g, q, x, dict(T, n='all'))): continue
                    v += a[3] * (count(g, q, x, a[4]) if a[4] else 1)
    return v


# ---------------------------------------------------------------- abilities and Runes
def abilities(g, p):
    """('ab', 'text', field index, clause index) for every read ability player p can use now."""
    out = []; fx = _fx()
    for i, e in enumerate(g.P[p].field):
        cl = clauses_of(e)
        if not cl or not fx.active(e): continue
        for j, C in enumerate(cl):
            if C['trig'] == 'ability' and limit_ok(g, p, e, j, C) and check(g, p, e, C) and any(useful(g, p, e, a) for a in C['acts']):
                out.append(('ab', 'text', i, j))
    return out


def use(g, p, a):
    e = g.P[p].field[a[2]]; C = clauses_of(e)[a[3]]
    mark_used(g, p, e, a[3], C); run(g, p, e, C, forced=True)
    if not C['limit']: mark_used(g, p, e, a[3], dict(C, limit='turn'))     # an ability with no stated limit: once per turn, so bots cannot loop it


def rune_ok(g, p, d):
    cl = d.get('tfx') or []
    return any(check(g, p, None, C) and any(useful(g, p, None, a) for a in C['acts']) for C in cl if C['trig'] in (None, 'ability'))


def cast(g, p, card):
    for C in card.d.get('tfx') or []:
        if C['trig'] in (None, 'ability'): run(g, p, None, C, card=card)
    return 'gy'


def rune_worth(g, p, d):
    return max((worth(g, p, None, C) for C in d.get('tfx') or [] if C['trig'] in (None, 'ability')), default=0)
