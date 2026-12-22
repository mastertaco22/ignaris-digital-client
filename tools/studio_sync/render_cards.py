"""Render every card of your Ignaris Card Studio project to PNG with Card Studio's own renderer.

The renderer is Card Studio's code (src/render, src/model), bundled in studio-render.js by build-renderer.mjs. It runs in a
headless Microsoft Edge (Windows) or Chromium, reads the project, its art folders and its fonts straight from this PC, and
draws each card exactly as the Studio's Export view does: trim size, no bleed. Fonts are the ones installed on this PC,
as in the Studio, so run this on the PC where Card Studio is set up.

  python tools/studio_sync/render_cards.py [--project "...\\Ignaris TCG.ignaris"] [--out FOLDER] [--cache FILE]

Without --project it opens the project Card Studio opened last (its recent.json). With --cache, cards whose design, data
and art files are unchanged since the last run are not drawn again. Needs: pip install playwright pillow
"""
import argparse, base64, hashlib, json, os, re, sys, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ORIGIN = 'https://studio.render'


def studio_recent():
    base = os.environ.get('APPDATA') or os.path.expanduser('~/.config')
    f = os.path.join(base, 'Ignaris Card Studio', 'recent.json')
    if not os.path.exists(f): return None
    rec = sorted(json.load(open(f, encoding='utf-8')), key=lambda r: -r.get('opened', 0))
    return next((r['path'] for r in rec if os.path.exists(r['path'])), None)


def slug(s): return re.sub(r'[^a-z0-9]+', '-', str(s).lower()).strip('-')


PAGE = '''<!doctype html><meta charset="utf-8"><body><script>
const q = (op, p, extra) => fetch('%s/' + op + '?p=' + encodeURIComponent(p) + (extra || ''));
const none = () => { throw new Error('not available while rendering'); };
window.studio = {
  isDesktop: true,
  async readFile(p) { const r = await q('read', p); if (!r.ok) throw new Error('ENOENT: ' + p); return new Uint8Array(await r.arrayBuffer()); },
  async readText(p) { return new TextDecoder().decode(await this.readFile(p)); },
  async exists(p) { return (await (await q('stat', p)).json()) != null; },
  async stat(p) { return (await q('stat', p)).json(); },
  async listDir(p, recursive) { const r = await q('list', p, recursive ? '&r=1' : ''); if (!r.ok) throw new Error('ENOENT: ' + p); return r.json(); },
  openFiles: none, openFolder: none, saveFile: none, writeFile: none, writeText: none, mkdir: none, copyFile: none, rename: none,
  watchFile() { return () => {}; }, showInFolder() {}, openPath() {}, async getRecent() { return []; }, async addRecent() {},
  trashProject: none, fetchSheet: none, sheetScript: none, trashInProject: none, async clearCache() { return 0; },
  async documentsDir() { return ''; }, setTitle() {}, onMenu() { return () => {}; }, setDirty() {},
};
</script><script src="%s/studio-render.js"></script>''' % (ORIGIN, ORIGIN)


def serve(route):
    u = urllib.parse.urlparse(route.request.url)
    op, p = u.path.strip('/'), urllib.parse.parse_qs(u.query).get('p', [''])[0]
    if op == '': return route.fulfill(body=PAGE, content_type='text/html')
    if op == 'studio-render.js': return route.fulfill(path=os.path.join(HERE, 'studio-render.js'), content_type='text/javascript')
    p = os.path.normpath(p)
    if op == 'read':
        return route.fulfill(path=p) if os.path.isfile(p) else route.fulfill(status=404, body='')
    if op == 'stat':
        if not os.path.exists(p): return route.fulfill(body='null', content_type='application/json')
        st = os.stat(p)
        return route.fulfill(body=json.dumps({'mtime': st.st_mtime * 1000, 'size': st.st_size}), content_type='application/json')
    if op == 'list':
        if not os.path.isdir(p): return route.fulfill(status=404, body='')
        out = []
        if 'r' in urllib.parse.parse_qs(u.query):
            for d, dirs, files in os.walk(p):
                out += [{'name': n, 'path': os.path.join(d, n), 'isDir': True} for n in dirs]
                out += [{'name': n, 'path': os.path.join(d, n), 'isDir': False} for n in files]
        else:
            out = [{'name': n, 'path': os.path.join(p, n), 'isDir': os.path.isdir(os.path.join(p, n))} for n in os.listdir(p)]
        return route.fulfill(body=json.dumps(out), content_type='application/json')
    route.fulfill(status=404, body='')


def card_hash(project, card, art_files):
    """What a card's picture depends on: its values, its template and the art files it can use."""
    h = hashlib.sha256(json.dumps(card['values'], sort_keys=True).encode())
    tf = card['values'].get('Template', '')
    tpl = next((t for t in project.get('templates', []) if t.get('name') == tf or t.get('id') == card.get('templateId')), None)
    h.update(json.dumps(tpl, sort_keys=True).encode() if tpl else b'')
    h.update(json.dumps(project.get('assets', []), sort_keys=True).encode())
    art = slug(os.path.splitext(card['values'].get('Art', '') or '')[0])
    for f, st in art_files.get(art, []): h.update(f'{f}|{st}'.encode())
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--project', default=None)
    ap.add_argument('--out', default=os.path.join(HERE, '..', '..', 'build', 'studio-export'))
    ap.add_argument('--cache', default=None, help='JSON file remembering what each card looked like last time')
    ap.add_argument('--browser', default=None, help='path to a Chromium/Edge to use')
    a = ap.parse_args(argv)
    proj = a.project or studio_recent()
    if not proj or not os.path.exists(proj): sys.exit('Card Studio project not found. Pass --project "...\\Ignaris TCG.ignaris".')
    os.makedirs(a.out, exist_ok=True)
    raw = json.load(open(proj, encoding='utf-8'))
    art_files = {}
    for folder in raw.get('artFolders', []):
        d = folder if os.path.isabs(folder) else os.path.join(os.path.dirname(proj), folder)
        for root, _, files in os.walk(d):
            for n in files:
                st = os.stat(os.path.join(root, n))
                art_files.setdefault(slug(os.path.splitext(n)[0]), []).append((n, f'{st.st_size}:{int(st.st_mtime)}'))
    cache = json.load(open(a.cache, encoding='utf-8')) if a.cache and os.path.exists(a.cache) else {}

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        kw = {'executable_path': a.browser} if a.browser else ({'channel': 'msedge'} if sys.platform == 'win32' else {})
        b = pw.chromium.launch(**kw)
        page = b.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.route(ORIGIN + '/**', serve)
        page.goto(ORIGIN + '/')
        page.wait_for_function('window.studioRender')
        cards = page.evaluate('f => window.studioRender.open(f)', proj)
        done = skipped = 0
        drawn = []
        index = []
        for c in cards:
            v = c['values']
            name = (v.get('Name') or '').strip()
            if not name or not c['template']: continue
            fname = '_'.join(x for x in (slug(v.get('Set name', '')), str(v.get('Card number', '')).strip(), slug(name)) if x) + '.png'
            key = card_hash(raw, next(x for x in raw['cards'] if x['id'] == c['id']), art_files)
            index.append({'file': fname, 'name': name, 'set': v.get('Set name', ''), 'number': v.get('Card number', '')})
            if cache.get(fname) == key and os.path.exists(os.path.join(a.out, fname)): skipped += 1; continue
            data = page.evaluate('id => window.studioRender.render(id)', c['id'])
            if not data: continue
            open(os.path.join(a.out, fname), 'wb').write(base64.b64decode(data))
            cache[fname] = key; done += 1; drawn.append(fname)
        b.close()
    keep = {x['file'] for x in index}
    removed = [f for f in os.listdir(a.out) if f.endswith('.png') and f not in keep]      # cards removed from the project
    for f in removed: os.remove(os.path.join(a.out, f)); cache.pop(f, None)
    json.dump(index, open(os.path.join(a.out, 'cards.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    if a.cache: json.dump(cache, open(a.cache, 'w', encoding='utf-8'), indent=1)
    print(f'{done} cards drawn, {skipped} unchanged, into {a.out}' + (f' | page errors: {errors[:3]}' if errors else ''))
    return dict(drawn=drawn, removed=removed, out=a.out, errors=errors)


if __name__ == '__main__':
    main()
