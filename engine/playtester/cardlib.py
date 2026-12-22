"""The card editor: add, change and remove cards without rebuilding the app.

Changes are saved in card_edits.json in the app's data folder, on top of the card list built into the app. Because only
the changes are saved, a newer version of the app (with new cards built in) still loads, and edits that the new version
already contains simply stop being changes.

Stats, levels, costs, rarity and Symbiote bonuses written in the standard wording all work straight away. An Entity or
Rune effect is rules code (fx.py): a new or reworded effect is flagged here until that code is written."""
import csv, io, json, os, re
import engine
from engine import DEFS, ENTITY, parse_symbiote
import fx

FIELDS = ['name', 'set', 'type', 'rarity', 'level', 'summon', 'gy_cost', 'seals', 'hp', 'hp_weak', 'atk', 'effect']
TYPES = ('BEAST', 'WARRIOR', 'LORD', 'RUNE', 'SYMBIOTE')
RARITIES = ('COMMON', 'PRIME', 'GOLDEN', 'ANCIENT')
SUMMONS = (None, 'NORMAL SUMMON', 'COUNTER SUMMON', '1 PER TURN', '2 PER TURN')
INT_FIELDS = ('level', 'gy_cost', 'seals', 'hp', 'hp_weak', 'atk')


def _int(v, field):
    if v is None or (isinstance(v, str) and not v.strip()): return None
    try: return int(float(str(v).strip()))
    except ValueError: raise ValueError(f'{field} must be a whole number, not "{v}"')


def clean(c):
    """Check one card and put it in the stored form. Raises ValueError with a plain message if something is wrong."""
    c = {k: (v.strip() if isinstance(v, str) else v) for k, v in dict(c).items()}
    name = c.get('name') or ''
    if not name: raise ValueError('every card needs a name')
    if name in ('Sparr', 'Token'): raise ValueError(f'"{name}" is reserved')
    if not re.fullmatch(r"[A-Za-z0-9 '\-.,!&]+", name): raise ValueError(f'"{name}": use letters, numbers, spaces and simple punctuation in names')
    t = (c.get('type') or '').upper()
    if t not in TYPES: raise ValueError(f'{name}: type must be one of {", ".join(TYPES)}')
    r = (c.get('rarity') or '').upper()
    if r not in RARITIES: raise ValueError(f'{name}: rarity must be one of {", ".join(RARITIES)}')
    if r == 'ANCIENT' and t not in ENTITY: raise ValueError(f'{name}: only Entities can be Ancient')
    out = dict(name=name, set=(c.get('set') or 'NEW').upper(), type=t, rarity=r)
    for f in INT_FIELDS: out[f] = _int(c.get(f), f)
    s = (c.get('summon') or None); s = s.upper() if s else None
    out['summon'] = s
    eff = c.get('effect') or None
    out['effect'] = eff if eff and eff != '[No Effect]' else None
    if t in ENTITY:
        for f in ('level', 'hp', 'hp_weak', 'atk', 'seals'):
            if out[f] is None: raise ValueError(f'{name}: an Entity needs {f.replace("_", " ")}')
        if not 1 <= out['level'] <= 12: raise ValueError(f'{name}: level should be 1 to 12')
        if out['hp_weak'] > out['hp']: raise ValueError(f'{name}: weakened HP is more than HP')
        out['summon'] = None
    elif t == 'RUNE':
        if out['level'] is None: raise ValueError(f'{name}: a Rune needs a level')
        out['summon'] = s if s in ('NORMAL SUMMON', 'COUNTER SUMMON') else None
        for f in ('gy_cost', 'seals', 'hp', 'hp_weak', 'atk'): out[f] = None
    else:
        out['summon'] = s if s in ('1 PER TURN', '2 PER TURN') else None
        for f in ('level', 'gy_cost', 'seals', 'hp', 'hp_weak', 'atk'): out[f] = None
    return {f: out[f] for f in FIELDS}


def _builtin(): return {c['name']: c for c in engine.BUILTIN}


def _sym_text(y):
    bits = [f"+{y[k]} {k.upper()}" for k in ('atk', 'hp') if y[k]] + ([f"takes {y['armor']} less ATK when weakened"] if y['armor'] else [])
    bits += [f"{v} {k.title()} Phantom Seal{'s' if v > 1 else ''}" for k, v in y['seals'].items()] + ([f"stays with {y['stay']} HP"] if y['stay'] else [])
    return ', '.join(bits)


from textfx import same_words
import textfx, custom


def effect_status(c, builtin=None):
    """(status, plain explanation) for how the simulator plays this card's effect."""
    st, why = _status(c, builtin)
    if st in ('none', 'code', 'custom'): return st, why
    i = custom.file_of(c['name'])                             # a file on this PC that is not used: say why
    if i and i.get('error'): why += f" The effect programmed on this PC ({i['file']}) has an error, so it is not used: {i['error']}"
    elif i and i.get('wording'): why += f" The effect programmed on this PC ({i['file']}) was written for another wording, so it is not used."
    return st, why


def _status(c, builtin=None):
    b = (builtin or _builtin()).get(c['name']); eff = c.get('effect')
    if not eff: return 'none', 'No effect: plays with its stats.'
    if not fx.programmed(c['name'], eff, b) and custom.module_for(c):
        i = custom.file_of(c['name']); e = custom.ERRORS.get(c['name'])
        note = f"Programmed on this PC by Claude ({i['file'] if i else 'effects folder'})."
        if e: note += f" It hit an error {e['count']} time{'s' if e['count'] > 1 else ''} in a test ({e['hook']}): ask Claude to fix it."
        return 'custom', note
    if c['type'] == 'SYMBIOTE':
        y = parse_symbiote(eff); got = _sym_text(y)
        if c['name'] in fx.IMPLEMENTED and b and not fx.programmed(c['name'], eff, b): return 'old', 'This Symbiote has extra rules code written for its old wording. The bonuses below are read from the new wording; anything else still follows the old effect.'
        if got: return 'read', f'Read from its wording: {got}.'
        return 'missing', 'No bonus could be read from this wording. Use the standard phrases (e.g. "Mutated Entity gains 200 ATK.", "Add 2 Beast Phantom Seals to an Entity.") or ask for it to be programmed.'
    if fx.programmed(c['name'], eff, b): return 'code', 'Programmed.'
    cl, pr = textfx.parse(eff, c['name'], c['type'])
    if cl and not pr: return 'read', f'Played from its wording: {textfx.describe(cl)}.'
    why = ' '.join(pr[:3]) or 'nothing could be read.'
    if c['name'] in fx.IMPLEMENTED:
        return 'old', f'The wording was changed and could not all be read ({why}), so the simulator still plays the effect it was programmed with. Reword it with the standard phrases (see "How to word effects"), or ask for it to be programmed.'
    if c['type'] == 'RUNE': return 'missing', f'Could not be read: {why} Until it can, the bots never play this Rune. Reword it with the standard phrases (see "How to word effects"), or ask for it to be programmed.'
    return 'missing', f'Could not be read: {why} Until it can, it plays with its stats only. Reword it with the standard phrases (see "How to word effects"), or ask for it to be programmed.'


def library():
    """Every card with where it comes from and how its effect is simulated, for the editor."""
    e = engine.read_edits(); B = _builtin(); out = []
    saved = {c['name']: c for c in engine.card_list(e, trials=False)}; T = _trials_clean(saved)
    for c in engine.card_list(e):
        src = 'new' if c['name'] not in B else 'edited' if c['name'] in e['cards'] else 'built-in'
        st, why = effect_status(c, B)
        changed = [f for f in FIELDS if c['name'] in B and B[c['name']].get(f) != c.get(f)]
        x = dict(card={f: c.get(f) for f in FIELDS}, source=src, effect=st, effect_note=why, changed=changed)
        if c['name'] in T:                                               # being tried out: what is saved (and in the sheet) is kept beside it
            o = saved[c['name']]; ost, owhy = effect_status(o, B)
            x['trial'] = dict(original={f: o.get(f) for f in FIELDS}, effect=ost, effect_note=owhy,
                              fields=[f for f in FIELDS if o.get(f) != c.get(f)])
        out.append(x)
    out.sort(key=lambda x: (x['card']['set'], x['card']['type'], x['card']['name']))
    return dict(cards=out, removed=sorted(e['removed']), file=engine.edits_path(), builtin=len(B), phrases=textfx.PHRASES,
                trials=sorted(T),
                todo=[x for x in out if x['effect'] in ('missing', 'old')])


def _write(e):
    f = engine.edits_path()
    if not f: raise ValueError('no data folder to save card edits in')
    B = _builtin()
    e['cards'] = {n: c for n, c in e['cards'].items() if B.get(n) != c}            # identical to built-in: not a change
    e['removed'] = sorted(n for n in set(e['removed']) if n in B and n not in e['cards'])
    tmp = f + '.tmp'
    json.dump(e, open(tmp, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); os.replace(tmp, f)
    engine.reload_cards()


def save(card, original=None):
    """Add or change a card. original: its name before this edit (for a rename)."""
    c = clean(card); e = engine.read_edits(); names = {x['name'] for x in engine.card_list(e)}
    if c['name'] != original and c['name'] in names: raise ValueError(f'there is already a card called {c["name"]}')
    if original and original != c['name']: _drop(e, original)
    e['cards'][c['name']] = c
    if c['name'] in e['removed']: e['removed'].remove(c['name'])
    t = engine.read_trials()
    if c['name'] in t or (original and original in t):                 # saved now: nothing left to try for this card
        t.pop(c['name'], None); t.pop(original, None); _write_trials(t)
    _write(e); return c


# ------------------------------------------------------------------ trying out a new version of a card
def _write_trials(t):
    f = engine.trials_path()
    if not f: raise ValueError('no data folder to keep card trials in')
    tmp = f + '.tmp'
    json.dump(dict(cards=t), open(tmp, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); os.replace(tmp, f)
    engine.reload_cards()


def _trials_clean(saved=None):
    """The trials still worth keeping: for a card that still exists, and different from what is saved."""
    saved = saved if saved is not None else {c['name']: c for c in engine.card_list(trials=False)}
    t = engine.read_trials()
    keep = {n: c for n, c in t.items() if n in saved and any(saved[n].get(f) != c.get(f) for f in FIELDS)}
    if keep != t: _write_trials(keep)
    return keep


def trial(card):
    """Try a new version of an existing card in every test, without saving it (nor sending it to the sheet)."""
    c = clean(card); saved = {x['name']: x for x in engine.card_list(trials=False)}
    if c['name'] not in saved: raise ValueError('only an existing card can be tried out (keep its name; save new cards instead)')
    t = engine.read_trials()
    if all(saved[c['name']].get(f) == c.get(f) for f in FIELDS): t.pop(c['name'], None)   # back to what is saved: nothing to try
    else: t[c['name']] = c
    _write_trials(t); return c


def revert(name):
    """Stop trying a card out: tests use the saved version again."""
    t = engine.read_trials()
    if name == '*': t = {}
    else: t.pop(name, None)
    _write_trials(t)


def keep(name):
    """Make the version being tried out the saved one. Returns it (the studio then saves it to the project and sheet)."""
    t = engine.read_trials()
    if name not in t: raise ValueError(f'{name} is not being tried out')
    c = t.pop(name); _write_trials(t)
    return save(c, name)


def _drop(e, name):
    e['cards'].pop(name, None)
    if name in _builtin() and name not in e['removed']: e['removed'].append(name)


def delete(name):
    e = engine.read_edits(); _drop(e, name); _write(e)


def restore(name):
    """Undo every edit to a built-in card (or bring back a removed one)."""
    e = engine.read_edits(); e['cards'].pop(name, None)
    if name in e['removed']: e['removed'].remove(name)
    _write(e)


def reset_all():
    e = dict(cards={}, removed=[]); _write(e)


def parse_import(text):
    """Cards from pasted JSON (a list of cards, or a card_edits.json) or CSV/spreadsheet rows with a header row.
    Header names are matched loosely: 'Name', 'Type', 'Rarity', 'Level', 'GY Cost', 'Seals', 'HP', 'Weak HP', 'ATK', 'Effect', 'Set', 'Summon'."""
    text = text.strip()
    if not text: raise ValueError('nothing to import')
    if text[0] in '[{':
        data = json.loads(text)
        if isinstance(data, dict): data = list((data.get('cards') or {}).values()) if 'cards' in data else [data]
        return [clean(c) for c in data]
    dialect = 'excel-tab' if text.count('\t') > text.count(',') else 'excel'
    rows = list(csv.reader(io.StringIO(text), dialect=dialect))
    key = lambda h: re.sub(r'[^a-z]', '', h.lower())
    alias = {'name': 'name', 'cardname': 'name', 'set': 'set', 'type': 'type', 'cardtype': 'type', 'rarity': 'rarity', 'level': 'level', 'lvl': 'level',
             'summon': 'summon', 'summontype': 'summon', 'gycost': 'gy_cost', 'graveyardcost': 'gy_cost', 'seals': 'seals', 'seal': 'seals',
             'hp': 'hp', 'health': 'hp', 'hpweak': 'hp_weak', 'weakhp': 'hp_weak', 'weakenedhp': 'hp_weak', 'hpweakened': 'hp_weak',
             'atk': 'atk', 'attack': 'atk', 'effect': 'effect', 'text': 'effect', 'cardtext': 'effect', 'ability': 'effect'}
    head = [alias.get(key(h)) for h in rows[0]]
    if 'name' not in head: raise ValueError('the first row must be a header row with at least a Name column')
    out = []
    for i, r in enumerate(rows[1:], 2):
        if not any(x.strip() for x in r): continue
        c = {h: v for h, v in zip(head, r) if h}
        try: out.append(clean(c))
        except ValueError as ex: raise ValueError(f'row {i}: {ex}')
    return out


def import_cards(text):
    """Add or update every card in the pasted text. Returns (added, updated) names."""
    cards = parse_import(text); e = engine.read_edits(); have = {x['name'] for x in engine.card_list(e)}; added = []; updated = []
    for c in cards:
        (updated if c['name'] in have else added).append(c['name'])
        e['cards'][c['name']] = c
        if c['name'] in e['removed']: e['removed'].remove(c['name'])
    _write(e); return added, updated


def export(what='all', fmt='json'):
    """The full card list (what='all') or just the editor's changes (what='edits'), as JSON or CSV."""
    if what == 'edits':
        e = engine.read_edits(); return json.dumps(e, indent=1, ensure_ascii=False), 'application/json', 'card_edits.json'
    cards = [{f: c.get(f) for f in FIELDS} for c in engine.card_list()]
    if fmt == 'csv':
        out = io.StringIO(); w = csv.DictWriter(out, fieldnames=FIELDS); w.writeheader()
        for c in cards: w.writerow({k: '' if v is None else v for k, v in c.items()})
        return out.getvalue(), 'text/csv', 'cards.csv'
    return json.dumps(cards, indent=1, ensure_ascii=False), 'application/json', 'cards.json'
