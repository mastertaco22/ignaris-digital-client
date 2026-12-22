"""Build the client's card catalogue (assets/catalog.json) from Ignaris Card Studio, and copy the brand assets.

Cards (names, stats, wording) come from Card Studio, which follows The Ultimate Ignaris Master Sheet:
  - With Card Studio on this PC: the Studio's playtester and its data folder (edits synced from the master sheet, trials).
  - Without it: the client's snapshot of the master sheet (server/data/master_sheet.json), applied with the Studio's own
    sheet-sync code. Either way via server/ignaris_server/engine.py. Names are printed with the master sheet's spelling.
Card numbers and sets come from the master sheet (Card Number, Set name).

Card images come from Card Studio: the PNGs its Export view writes (or tools/render-studio-cards renders from the Studio
project), copied into assets/cards/studio/<card-slug>.png. A card without a Studio image uses the scan from the
ignaristcg.com repository as a stand-in, marked imageSource='website-standin' in the catalogue, until the Studio export is added.

Brand assets (logos, key art, fonts) come from the ignaristcg.com repository.

Run:  python tools/import_assets.py [--site PATH] [--studio-images FOLDER]
"""
import argparse, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = ['logo.webp', 'ignaris-fiercemutations-logo.webp', 'ignaris-echospawn-logo.webp', 'ignaris-syntheticremnants-logo.webp',
         'hero-key-art.webp', 'prologue-illus-3.webp', 'prologue-illus-4.webp', 'kickstarterimage-ignaris-instagram.webp',
         'toroth-redesign.webp', 'volox.webp', 'kerugel.webp', 'arichi.webp', 'agath.webp', 'skru.webp', 'sparr.webp', 'dispell.webp']
FIELDS = ('type', 'rarity', 'level', 'summon', 'gy_cost', 'seals', 'hp', 'hp_weak', 'atk', 'effect')


def slug(s): return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def studio_key(imgs, name, rules, number):
    """The exported file for a card: named exactly after it, or ending with its name (e.g. FM_073_Kelegrin)."""
    for n in (name, rules):
        k = slug(n)
        if k in imgs: return k
        ends = [x for x in imgs if x.endswith('-' + k)]
        if len(ends) > 1 and number: ends = [x for x in ends if ('-' + str(number) + '-') in ('-' + x)] or ends
        if ends: return ends[0]
    return None


def import_studio_pngs(src, dst):
    """Copy Card Studio's exported PNGs in, as WebP at the client's card size when Pillow is available."""
    try: from PIL import Image
    except ImportError: Image = None
    n = 0
    for f in sorted(os.listdir(src)):
        if not f.lower().endswith('.png'): continue
        k = slug(os.path.splitext(f)[0]); n += 1
        if Image is None: shutil.copy2(os.path.join(src, f), os.path.join(dst, k + '.png')); continue
        im = Image.open(os.path.join(src, f)).convert('RGBA')
        im.resize((750, 1050), Image.LANCZOS).save(os.path.join(dst, k + '.webp'), quality=90)
        im.resize((360, 504), Image.LANCZOS).save(os.path.join(dst, k + '-sm.webp'), quality=86)
    print(f'{n} Card Studio images imported from {src}')


def sheet_meta(tabs):
    """printed name (lower) -> dict(number, setName) from the master sheet; and the set order."""
    out, order = {}, []
    for tab, rows in tabs.items():
        head = [str(h).strip().lower() for h in rows[0]]
        col = lambda k: head.index(k) if k in head else None
        n, num, st = col('name'), col('card number'), col('set name')
        for r in rows[1:]:
            if n is None or n >= len(r) or not r[n].strip(): continue
            set_name = (r[st] if st is not None and st < len(r) else '') or tab.split(':')[-1].strip()
            if set_name not in order: order.append(set_name)
            out[r[n].strip().lower()] = dict(number=(r[num] if num is not None and num < len(r) else None) or None, setName=set_name)
    return out, order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--site', default=os.path.join(ROOT, '..', 'ignaristcg.com'))
    ap.add_argument('--studio-images', default=None, help='folder of PNGs exported from Card Studio (file names = card names)')
    a = ap.parse_args()
    out = os.path.join(ROOT, 'assets'); os.makedirs(out, exist_ok=True)

    sys.path.insert(0, os.path.join(ROOT, 'server'))
    from ignaris_server.engine import card_list, engine_dir, printed, SOURCE, SNAPSHOT
    print('engine:', engine_dir(), '| cards from:', SOURCE)
    meta, set_order = sheet_meta(json.load(open(SNAPSHOT, encoding='utf-8'))['tabs'])

    # Card Studio images: an export folder from the Studio's Export view (PNG, without bleed). Its default file names are
    # {Set}_{Number}_{Name}.png; any pattern that ends with the card name works. Converted to 750x1050 + 360px WebP if Pillow is installed.
    sdir = os.path.join(out, 'cards', 'studio'); os.makedirs(sdir, exist_ok=True)
    if a.studio_images: import_studio_pngs(a.studio_images, sdir)
    studio_imgs = {}
    for f in sorted(os.listdir(sdir)):
        stem, ext = os.path.splitext(f)
        if ext.lower() in ('.png', '.webp') and not stem.endswith('-sm'): studio_imgs[stem] = f

    # Website scans: stand-ins only, matched by printed name (the website uses the master sheet's spelling too)
    site_imgs = {}
    sets_json = os.path.join(a.site, 'src', 'data', 'sets.json'); pub = os.path.join(a.site, 'public')
    sets = json.load(open(sets_json, encoding='utf-8')) if os.path.exists(sets_json) else []
    for s in sets:
        dst = os.path.join(out, 'cards', s['slug']); os.makedirs(dst, exist_ok=True)
        for wc in s['cards']:
            for k in ('image', 'thumb'): shutil.copy2(os.path.join(pub, wc[k].lstrip('/')), dst)
            site_imgs[slug(wc['name'])] = (f"cards/{s['slug']}/{os.path.basename(wc['image'])}", f"cards/{s['slug']}/{os.path.basename(wc['thumb'])}")

    catalog, problems = [], []
    for d in card_list():
        name = printed(d['name']); m = meta.get(name.lower()) or meta.get(d['name'].lower()) or {}
        set_name = m.get('setName') or d.get('set') or ''
        c = dict(name=name, rulesName=d['name'], set=slug(set_name), setName=set_name, number=m.get('number'),
                 **{k: d.get(k) for k in FIELDS})
        k = slug(name); sk = studio_key(studio_imgs, name, d['name'], m.get('number'))
        if sk:
            f = studio_imgs[sk]; small = os.path.splitext(f)[0] + '-sm' + os.path.splitext(f)[1]
            c.update(image=f'cards/studio/{f}', thumb=f'cards/studio/{small}' if os.path.exists(os.path.join(sdir, small)) else f'cards/studio/{f}',
                     imageSource='studio')
        elif k in site_imgs or slug(d['name']) in site_imgs:
            im = site_imgs.get(k) or site_imgs[slug(d['name'])]
            c.update(image=im[0], thumb=im[1], imageSource='website-standin')
        else:
            c.update(image=None, thumb=None, imageSource=None); problems.append(f'no image: {name} (the client draws its frame from the data)')
        if not m: problems.append(f'not on the master sheet snapshot: {name}')
        catalog.append(c)
    catalog.sort(key=lambda c: (set_order.index(c['setName']) if c['setName'] in set_order else 99, str(c['number'] or '999').zfill(3)))

    site_sets = {s['name'].lower(): s for s in sets}
    # without the website repository (e.g. when tools/studio_sync runs on the PC), keep the set labels the catalogue has
    try: old_sets = {x['name'].lower(): x for x in json.load(open(os.path.join(out, 'catalog.json'), encoding='utf-8'))['sets']}
    except (OSError, ValueError, KeyError): old_sets = {}
    for k, v in old_sets.items(): site_sets.setdefault(k, {'label': v.get('label')})

    def set_logos(out, n, site_sets):
        """The official set logos (assets/brand/logos/, from the IGNARIS TCG folder) when present, else the website's."""
        own = os.path.join(out, 'brand', 'logos', slug(n) + '.webp')
        if os.path.exists(own): return dict(logo=f'brand/logos/{slug(n)}.webp', logoPlain=f'brand/logos/{slug(n)}-plain.webp')
        return dict(logo='brand/' + os.path.basename((site_sets.get(n.lower()) or {}).get('logo', 'logo.webp')))
    meta_out = dict(
        source=dict(cards=SOURCE.get('kind'), names='The Ultimate Ignaris Master Sheet'),
        sets=[dict(slug=slug(n), name=n, label=(site_sets.get(n.lower()) or {}).get('label', n), **set_logos(out, n, site_sets)) for n in set_order],
        cards=catalog)
    json.dump(meta_out, open(os.path.join(out, 'catalog.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    # Same data as a script, so pages opened straight from disk (file://, where fetch() is blocked) can read it
    open(os.path.join(out, 'catalog.js'), 'w', encoding='utf-8').write('window.IGNARIS_CATALOG = ' + json.dumps(meta_out, ensure_ascii=False) + ';\n')

    if os.path.isdir(pub):
        bd = os.path.join(out, 'brand'); os.makedirs(bd, exist_ok=True)
        for f in BRAND: shutil.copy2(os.path.join(pub, 'images', 'site', f), bd)
        for f in ('sparr-core-playmat.webp', 'planet-void-playmat.webp'): shutil.copy2(os.path.join(pub, 'images', 'shop', f), bd)
        shutil.copy2(os.path.join(pub, 'images', 'torn-edge.svg'), bd)
        fd = os.path.join(out, 'fonts'); os.makedirs(fd, exist_ok=True)
        shutil.copy2(os.path.join(pub, 'fonts', 'chineserocks.woff2'), fd)

    src = {}
    for c in catalog: src[c['imageSource']] = src.get(c['imageSource'], 0) + 1
    print(f'{len(catalog)} cards in catalog.json; images: {src}')
    for p in problems: print('  !', p)


if __name__ == '__main__':
    main()
