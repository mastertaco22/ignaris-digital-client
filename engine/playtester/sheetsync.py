"""Keep the card list in step with a Google Sheet (the master sheet): every tab with a NAME column is read, one card per row.

The sheet must be shared as "Anyone with the link can view". The app downloads it as an .xlsx file (all tabs at once, so a
new tab for a new set is picked up automatically) and reads it with the standard library only. The sheet then becomes the
source of the card list: stats, rarity, levels, costs and wording come from it, new rows are new cards, and a built-in
card with no row is taken out. Sync replaces the changes made in the Cards tab.

Columns are matched by their header, loosely (NAME, TYPE, RARITY, LEVEL, SUMMON, GRAVEYARD COST, SEALS, HP, HP (WEAK), ATK,
CARD EFFECT; anything else is ignored). Names are matched to the app's cards ignoring case, and a near spelling of the same
type (Kelegrin / Keligrin) is treated as the same card, so its programmed effect keeps working."""
import difflib, io, json, os, re, time, urllib.request, zipfile
import xml.etree.ElementTree as ET
import engine, cardlib

SETTINGS = 'sheet_link.json'
DEFAULT_URL = 'https://docs.google.com/spreadsheets/d/11NQUAY35fsHxx9Ttahkd6DDw1zT77v3aUIK6KhlNy9o/edit'   # The Ultimate Ignaris Master Sheet
RARITY_CODE = {'AR': 'ANCIENT', 'GR': 'GOLDEN', 'PR': 'PRIME', 'C': 'COMMON', 'CR': 'COMMON'}
BLANK = {'', 'N/A', 'NA', '-', '–', 'NONE', '[NO EFFECT]', 'NO EFFECT'}
HEAD = {'name': 'name', 'cardname': 'name', 'type': 'type', 'cardtype': 'type', 'raritycolors': 'rarity_word', 'raritycolour': 'rarity_word',
        'raritycolours': 'rarity_word', 'raritycolor': 'rarity_word', 'rarity': 'rarity', 'level': 'level', 'lvl': 'level', 'summon': 'summon',
        'summontype': 'summon', 'graveyardcost': 'gy_cost', 'gycost': 'gy_cost', 'seals': 'seals', 'seal': 'seals', 'hp': 'hp', 'hpweak': 'hp_weak',
        'weakhp': 'hp_weak', 'weakenedhp': 'hp_weak', 'atk': 'atk', 'attack': 'atk', 'cardeffect': 'effect', 'effect': 'effect', 'setname': 'set_name', 'set': 'set'}


# ------------------------------------------------------------------ settings
def _path():
    d = os.environ.get('IGNARIS_DATA')
    return os.path.join(d, SETTINGS) if d else None


def settings():
    s = dict(url=DEFAULT_URL, auto=False, last=None)
    try:
        if _path() and os.path.exists(_path()): s.update(json.load(open(_path(), encoding='utf-8')))
    except (OSError, ValueError): pass
    return s


def save_settings(**kw):
    s = settings(); s.update(kw)
    if _path(): json.dump(s, open(_path(), 'w', encoding='utf-8'), indent=1)
    return s


# ------------------------------------------------------------------ download and read
def sheet_id(url):
    m = re.search(r'/spreadsheets/d/([A-Za-z0-9_-]{20,})', url or '') or re.fullmatch(r'\s*([A-Za-z0-9_-]{30,})\s*', url or '')
    if not m: raise ValueError('That does not look like a Google Sheets link. Copy the address of the sheet from your browser.')
    return m.group(1)


def download(url, timeout=30):
    req = urllib.request.Request(f'https://docs.google.com/spreadsheets/d/{sheet_id(url)}/export?format=xlsx', headers={'User-Agent': 'IgnarisPlaytester'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: data = r.read()
    except OSError as e:
        raise ValueError(f'Could not download the sheet ({e}). Check your internet connection, and that the sheet is shared as "Anyone with the link can view".')
    if not data.startswith(b'PK'):
        raise ValueError('Google sent a sign-in page instead of the sheet. In the sheet, click Share and set General access to "Anyone with the link" (Viewer).')
    return data


def _col(ref):
    n = 0
    for ch in re.match(r'[A-Z]+', ref).group(0): n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data):
    """{tab name: [rows of text]} from an .xlsx file, using only the standard library."""
    z = zipfile.ZipFile(io.BytesIO(data)); ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', ns):
            shared.append(''.join(t.text or '' for t in si.iter('{%s}t' % ns['m'])))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    out = {}
    for sh in ET.fromstring(z.read('xl/workbook.xml')).find('m:sheets', ns):
        target = rels[sh.get(R)].lstrip('/'); target = target if target.startswith('xl/') else 'xl/' + target
        rows = []
        for row in ET.fromstring(z.read(target)).iter('{%s}row' % ns['m']):
            cells = {}
            for c in row.findall('m:c', ns):
                t = c.get('t'); v = c.find('m:v', ns)
                if t == 's' and v is not None: val = shared[int(v.text)]
                elif t == 'inlineStr': val = ''.join(x.text or '' for x in c.iter('{%s}t' % ns['m']))
                elif v is not None:
                    val = v.text or ''
                    if t != 'str' and re.fullmatch(r'-?\d+\.0+', val): val = val.split('.')[0]
                else: val = ''
                cells[_col(c.get('r'))] = val
            rows.append([cells.get(i, '') for i in range(max(cells) + 1)] if cells else [])
        out[sh.get('name')] = rows
    return out


# ------------------------------------------------------------------ rows to cards
def _key(h): return re.sub(r'[^a-z]', '', (h or '').lower())


def set_code(tab, set_name=None):
    """'Set#1: Fierce Mutations' -> FM, 'Expansion#1: EchoSpawn' -> ES."""
    name = set_name or re.sub(r'^\s*(set|expansion|exp)\s*#?\s*\d*\s*[:_\-.]?\s*', '', tab, flags=re.I) or tab   # Excel files turn ':' in tab names into '_'

    words = re.findall(r'[A-Z][a-z]+|[a-z]+|[A-Z]+(?![a-z])', name.strip())
    return ''.join(w[0] for w in words).upper()[:4] or 'NEW'


def nice_name(n):
    n = re.sub(r'\s+', ' ', n.strip())
    return n if n != n.upper() and n != n.lower() else ' '.join(w.capitalize() for w in n.split(' '))


def tab_cards(tab, rows):
    """(cards, problems) from one tab. A tab without a NAME header row is skipped."""
    hi = next((i for i, r in enumerate(rows[:10]) if any(_key(x) in ('name', 'cardname') for x in r)), None)
    if hi is None: return [], []
    cols = {}
    for j, h in enumerate(rows[hi]):
        f = HEAD.get(_key(h))
        if f and f not in cols: cols[f] = j
    cards, problems = [], []
    for i, r in enumerate(rows[hi + 1:], hi + 2):
        get = lambda f: (r[cols[f]].strip() if f in cols and cols[f] < len(r) and r[cols[f]] is not None else '')
        val = lambda f: None if get(f).upper() in BLANK else get(f)
        name = get('name')
        if not name or _key(name) == 'name': continue
        t = get('type').upper()
        if t in ('SPARR', ''): continue
        rar = (val('rarity_word') or '').upper() or RARITY_CODE.get((val('rarity') or '').upper(), (val('rarity') or '').upper())
        c = dict(name=nice_name(name), type=t, rarity=rar, set=set_code(tab, val('set_name')), level=val('level'), summon=val('summon'),
                 gy_cost=val('gy_cost'), seals=val('seals'), hp=val('hp'), hp_weak=val('hp_weak'), atk=val('atk'), effect=val('effect'))
        if c['effect']: c['effect'] = re.sub(r'\s+', ' ', c['effect']).strip()
        try: cards.append((cardlib.clean(c), f'{tab}, row {i}'))
        except ValueError as e: problems.append(f'{tab}, row {i} ({name}): {e}')
    return cards, problems


def match_names(cards):
    """Use the app's own spelling for every card it already has, so programmed effects stay attached.
    Exact match ignoring case first, then a close spelling of the same type."""
    known = {n.lower(): n for n in [c['name'] for c in engine.BUILTIN] + list(engine.read_edits()['cards'])}
    taken = set(); aliases = []
    for c, _ in cards:
        k = known.get(c['name'].lower())
        if k: c['name'] = k; taken.add(k)
    types = {c['name']: c['type'] for c in engine.BUILTIN}
    for c, where in cards:
        if c['name'] in taken: continue
        pool = [n for n in types if n not in taken and types[n] == c['type']]
        best = difflib.get_close_matches(c['name'].lower(), [n.lower() for n in pool], n=1, cutoff=0.8)
        if best:
            n = next(p for p in pool if p.lower() == best[0]); aliases.append([c['name'], n]); c['name'] = n; taken.add(n)
    return aliases


def from_sheet(tabs):
    """Cards from every tab, with problems (rows skipped) and spelling matches."""
    allc, problems, seen = [], [], {}
    for tab, rows in tabs.items():
        cs, ps = tab_cards(tab, rows); allc += cs; problems += ps
    aliases = match_names(allc); out = []
    for c, where in allc:
        if c['name'] in seen: problems.append(f'{where}: {c["name"]} appears twice; the first row ({seen[c["name"]]}) is used'); continue
        seen[c['name']] = where; out.append(c)
    return out, problems, aliases


# ------------------------------------------------------------------ compare and apply
def plan(cards):
    """What syncing would change, compared with the cards in use now."""
    now = {c['name']: {f: c.get(f) for f in cardlib.FIELDS} for c in engine.card_list(trials=False)}   # what is saved, not what is being tried
    new = {c['name']: c for c in cards}
    changed = []
    for n, c in new.items():
        if n in now and now[n] != c:
            changed.append(dict(name=n, fields=[dict(field=f, old=now[n][f], new=c[f]) for f in cardlib.FIELDS if now[n][f] != c[f]]))
    return dict(added=sorted(n for n in new if n not in now), changed=sorted(changed, key=lambda x: x['name']),
                removed=sorted(n for n in now if n not in new), total=len(new))


def check(url=None):
    url = url or settings()['url']
    cards, problems, aliases = from_sheet(read_xlsx(download(url)))
    if not cards: raise ValueError('No cards found. Each tab needs a header row with a NAME column (and TYPE, RARITY, LEVEL...).')
    return cards, dict(plan(cards), problems=problems, aliases=aliases)


def apply(cards):
    """Make the sheet the card list: everything that differs from the built-in list is saved as the edits."""
    builtin = {c['name'] for c in engine.BUILTIN}; names = {c['name'] for c in cards}
    if len(names & builtin) < .5 * len(builtin):
        raise ValueError(f'The sheet has only {len(names & builtin)} of the {len(builtin)} built-in cards, so it looks incomplete. Nothing was changed.')
    cardlib._write(dict(cards={c['name']: c for c in cards}, removed=sorted(builtin - names)))


def sync(url=None, dry=False):
    """Download, compare, and (unless dry) apply. Returns the comparison, also saved as the last sync."""
    url = url or settings()['url']; cards, res = check(url)
    if not dry: apply(cards)
    res.update(time=time.strftime('%Y-%m-%d %H:%M'), applied=not dry)
    if not dry: save_settings(url=url, last=dict(res, changed=res['changed'][:200]))
    return res
