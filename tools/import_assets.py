"""Build the client's card catalogue and copy brand assets from the sibling Ignaris repositories.

Sources (checked out next to this repo):
  Card Studio's playtester engine                    rules data: its built-in cards.json PLUS the edits saved in Card Studio
                                                     (card_edits.json in its data folder), via server/ignaris_server/engine.py
  ../ignaristcg.com/src/data/sets.json               set names, card numbers and official card images
  ../ignaristcg.com/public/...                       logos, key art, fonts

Output:
  assets/catalog.json        every card: engine fields + set, number, image paths
  assets/cards/<set>/...     card images (full 750x1050 and 360px thumbnails)
  assets/brand/...           logos, key art, playmat art, creature art crops
  assets/fonts/chineserocks.woff2

Run:  python tools/import_assets.py [--studio PATH] [--site PATH]
New expansion: add it to the playtester's cards.json and the website's sets.json, then re-run this script.
"""
import argparse, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The website and the playtester spell a few names differently. Key: website spelling -> engine spelling.
ALIASES = {'kelegrin': 'Keligrin', 'gekune': 'Geckune', 'rotsblok': 'Rotblok'}
SET_CODES = {'FM': 'fierce-mutations', 'ES': 'echospawn'}
BRAND = ['logo.webp', 'ignaris-fiercemutations-logo.webp', 'ignaris-echospawn-logo.webp', 'ignaris-syntheticremnants-logo.webp',
         'hero-key-art.webp', 'prologue-illus-3.webp', 'prologue-illus-4.webp', 'kickstarterimage-ignaris-instagram.webp',
         'toroth-redesign.webp', 'volox.webp', 'kerugel.webp', 'arichi.webp', 'agath.webp', 'skru.webp', 'sparr.webp', 'dispell.webp']


def slug(s): return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--studio', default=os.path.join(ROOT, '..', 'affinity-card-automator'))
    ap.add_argument('--site', default=os.path.join(ROOT, '..', 'ignaristcg.com'))
    a = ap.parse_args()
    out = os.path.join(ROOT, 'assets'); os.makedirs(out, exist_ok=True)

    os.environ.setdefault('IGNARIS_ENGINE', os.path.join(a.studio, 'playtester'))
    sys.path.insert(0, os.path.join(ROOT, 'server'))
    from ignaris_server.engine import card_list, engine_dir, studio_data_dir
    print('engine:', engine_dir(), '| Card Studio data:', studio_data_dir(), '(found)' if os.path.isdir(studio_data_dir()) else '(not on this PC: built-in list only)')
    engine_cards = [{k: d[k] for k in ('name', 'set', 'type', 'rarity', 'level', 'summon', 'gy_cost', 'seals', 'hp', 'hp_weak', 'atk', 'effect')}
                    for d in card_list() if d['type'] != 'SPARR']
    by_name = {c['name'].lower(): c for c in engine_cards}
    sets = json.load(open(os.path.join(a.site, 'src', 'data', 'sets.json'), encoding='utf-8'))
    pub = os.path.join(a.site, 'public')

    catalog, seen, problems = [], set(), []
    for s in sets:
        dst = os.path.join(out, 'cards', s['slug']); os.makedirs(dst, exist_ok=True)
        for wc in s['cards']:
            key = wc['name'].lower(); key = ALIASES.get(key, wc['name']).lower()
            for k in ('image', 'thumb'):
                shutil.copy2(os.path.join(pub, wc[k].lstrip('/')), dst)
            img = f"cards/{s['slug']}/{os.path.basename(wc['image'])}"; thumb = f"cards/{s['slug']}/{os.path.basename(wc['thumb'])}"
            if key == 'sparr':
                catalog.append(dict(name='Sparr', set=s['slug'], setName=s['name'], number=wc['number'], type='SPARR', rarity='COMMON',
                                    level=None, summon=None, gy_cost=None, seals=None, hp=None, hp_weak=None, atk=None,
                                    effect=None, image=img, thumb=thumb))
                continue
            c = by_name.get(key)
            if c is None: problems.append(f"website card not in engine: {wc['name']}"); continue
            seen.add(c['name'])
            catalog.append(dict(c, set=s['slug'], setName=s['name'], number=wc['number'], image=img, thumb=thumb))
    for c in engine_cards:
        if c['name'] not in seen:
            problems.append(f"no official image yet (the client draws it from its data): {c['name']}")
            catalog.append(dict(c, set=SET_CODES.get(c['set'], slug(c['set'])), setName=c['set'], number=None, image=None, thumb=None))

    meta = dict(sets=[dict(slug=s['slug'], name=s['name'], label=s['label'], logo='brand/' + os.path.basename(s['logo'])) for s in sets],
                cards=catalog)
    json.dump(meta, open(os.path.join(out, 'catalog.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    # Same data as a script, so pages opened straight from disk (file://, where fetch() is blocked) can read it
    open(os.path.join(out, 'catalog.js'), 'w', encoding='utf-8').write('window.IGNARIS_CATALOG = ' + json.dumps(meta, ensure_ascii=False) + ';\n')

    bd = os.path.join(out, 'brand'); os.makedirs(bd, exist_ok=True)
    for f in BRAND: shutil.copy2(os.path.join(pub, 'images', 'site', f), bd)
    for f in ('sparr-core-playmat.webp', 'planet-void-playmat.webp'): shutil.copy2(os.path.join(pub, 'images', 'shop', f), bd)
    shutil.copy2(os.path.join(pub, 'images', 'torn-edge.svg'), bd)
    fd = os.path.join(out, 'fonts'); os.makedirs(fd, exist_ok=True)
    shutil.copy2(os.path.join(pub, 'fonts', 'chineserocks.woff2'), fd)

    print(f'{len(catalog)} cards in catalog.json')
    for p in problems: print('  !', p)


if __name__ == '__main__':
    main()
