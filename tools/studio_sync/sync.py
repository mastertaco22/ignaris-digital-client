"""Keep Ignaris Digital in step with Ignaris Card Studio. Runs on the PC where Card Studio is set up.

Each run:
  1. updates this copy of the client from GitHub (a copy kept only for syncing: never edit it by hand),
  2. redraws, with Card Studio's own renderer, every card whose design, data or art changed (render_cards.py),
  3. copies Card Studio's card data into the client (server/data/studio): card edits and trials (wording and stats, as synced
     from The Ultimate Ignaris Master Sheet), learned card ratings, and the effects programmed with "Program with Claude",
  4. rebuilds the client's card catalogue, and
  5. if anything changed, commits and pushes, so GitHub builds a new installer with it.
Nothing changed since the last run: it stops after a quick look at file dates, without opening a browser.

  python tools/studio_sync/sync.py [--branch BRANCH] [--no-push] [--force]

install_task.ps1 runs it every 15 minutes in the background. The log is sync.log beside this copy of the client.
"""
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
WORK = os.path.dirname(REPO)                                  # the sync folder that holds this copy of the client
GIT = shutil.which('git') or r'C:\Program Files\Git\cmd\git.exe'
LOG = os.path.join(WORK, 'sync.log')
DATA_FILES = ('card_edits.json', 'card_trials.json', 'card_power.json')


def log(*a):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} " + ' '.join(str(x) for x in a)
    print(line, flush=True)
    with open(LOG, 'a', encoding='utf-8') as f: f.write(line + '\n')


def git(*args, check=True):
    env = dict(os.environ, GCM_INTERACTIVE='never', GIT_TERMINAL_PROMPT='0')     # never pop up a sign-in from the background
    r = subprocess.run([GIT, '-C', REPO, *args], capture_output=True, text=True, encoding='utf-8', env=env,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if check and r.returncode: raise RuntimeError(f'git {" ".join(args)}: {r.stderr.strip() or r.stdout.strip()}')
    return r.stdout.strip()


def studio_data_dir():
    base = os.environ.get('APPDATA') or os.path.expanduser('~/.config')
    return os.path.join(base, 'Ignaris Card Studio', 'playtester')


def fingerprint(project, data):
    """File sizes and dates of everything the client takes from Card Studio: a cheap 'did anything change?'."""
    h = hashlib.sha256()
    raw = json.load(open(project, encoding='utf-8'))
    paths = [project]
    for folder in raw.get('artFolders', []) + [os.path.join(os.path.dirname(project), 'assets')]:
        d = folder if os.path.isabs(folder) else os.path.join(os.path.dirname(project), folder)
        for root, _, files in os.walk(d): paths += [os.path.join(root, n) for n in files]
    paths += [os.path.join(data, f) for f in DATA_FILES]
    fx = os.path.join(data, 'effects')
    if os.path.isdir(fx): paths += [os.path.join(fx, f) for f in os.listdir(fx) if f.endswith('.py') and not f.startswith('_')]
    for p in sorted(paths):
        if os.path.exists(p): st = os.stat(p); h.update(f'{p}|{st.st_size}|{int(st.st_mtime)}\n'.encode())
    return h.hexdigest()


def copy_data(data):
    """Card Studio's data folder -> server/data/studio, with a stamp of its contents. Returns True if it changed."""
    dst = os.path.join(REPO, 'server', 'data', 'studio'); os.makedirs(os.path.join(dst, 'effects'), exist_ok=True)
    h = hashlib.sha256()
    for f in DATA_FILES:
        s, d = os.path.join(data, f), os.path.join(dst, f)
        if os.path.exists(s): shutil.copyfile(s, d); h.update(f.encode() + open(s, 'rb').read())
        elif os.path.exists(d): os.remove(d)
    fx_s, fx_d = os.path.join(data, 'effects'), os.path.join(dst, 'effects')
    mine = sorted(f for f in os.listdir(fx_s) if f.endswith('.py') and not f.startswith('_')) if os.path.isdir(fx_s) else []
    for f in os.listdir(fx_d):
        if f not in mine: os.remove(os.path.join(fx_d, f))
    for f in mine: shutil.copyfile(os.path.join(fx_s, f), os.path.join(fx_d, f)); h.update(f.encode() + open(os.path.join(fx_s, f), 'rb').read())
    if not mine: open(os.path.join(fx_d, '.keep'), 'w').close()
    stamp = json.dumps({'contents': h.hexdigest()[:16], 'effects': mine}, indent=1)
    sf = os.path.join(dst, 'bundle.json'); old = open(sf, encoding='utf-8').read() if os.path.exists(sf) else ''
    if old != stamp: open(sf, 'w', encoding='utf-8').write(stamp)
    return old != stamp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--branch', default=None, help='branch to keep in step (default: the one this copy is on)')
    ap.add_argument('--project', default=None)
    ap.add_argument('--no-push', action='store_true')
    ap.add_argument('--force', action='store_true', help='run even if nothing seems to have changed')
    a = ap.parse_args()
    sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, 'tools'))
    import render_cards
    project = a.project or render_cards.studio_recent()
    data = studio_data_dir()
    if not project: return log('Card Studio project not found (open it once in Card Studio).')
    state_f = os.path.join(WORK, 'sync-state.json')
    state = json.load(open(state_f, encoding='utf-8')) if os.path.exists(state_f) else {}
    fp = fingerprint(project, data)
    branch = a.branch or state.get('branch') or git('rev-parse', '--abbrev-ref', 'HEAD')
    if fp == state.get('fingerprint') and not a.force: return

    git('fetch', '--quiet', '--no-tags', 'origin', branch)
    git('checkout', '--quiet', '-B', branch, 'FETCH_HEAD'); git('reset', '--quiet', '--hard', 'FETCH_HEAD')
    out = os.path.join(WORK, 'studio-export')
    r = render_cards.main(['--project', project, '--out', out, '--cache', os.path.join(WORK, 'render-cache.json')])
    from import_assets import import_studio_pngs, slug
    sdir = os.path.join(REPO, 'assets', 'cards', 'studio')
    # redraw what changed; also anything missing from the client (a fresh copy, or a card the client never had)
    have = set(os.listdir(sdir)) if os.path.isdir(sdir) else set()
    todo = set(r['drawn']) | {f for f in os.listdir(out) if f.endswith('.png') and slug(f[:-4]) + '.webp' not in have}
    tmp = os.path.join(WORK, 'to-convert'); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    for f in todo: shutil.copyfile(os.path.join(out, f), os.path.join(tmp, f))
    if todo: import_studio_pngs(tmp, sdir)
    for f in r['removed']:
        for suffix in ('.webp', '-sm.webp'):
            p = os.path.join(sdir, slug(f[:-4]) + suffix)
            if os.path.exists(p): os.remove(p)
    data_changed = copy_data(data) if os.path.isdir(data) else False
    subprocess.run([sys.executable, os.path.join(REPO, 'tools', 'import_assets.py')], check=True, capture_output=True,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    git('add', 'assets/cards/studio', 'assets/catalog.json', 'assets/catalog.js', 'server/data/studio')
    if not git('status', '--porcelain', 'assets/cards/studio', 'assets/catalog.json', 'assets/catalog.js', 'server/data/studio'):
        log('Card Studio changed, but nothing the client shows: no update needed.')
    else:
        what = [f'{len(todo)} card image(s) redrawn' if todo else '', f'{len(r["removed"])} removed' if r['removed'] else '',
                'card data and effects updated' if data_changed else '']
        msg = 'Card Studio sync: ' + ', '.join(x for x in what if x)
        git('-c', 'user.name=mastertaco22', '-c', 'user.email=mastertaco22@users.noreply.github.com', 'commit', '--quiet', '-m', msg)
        if not a.no_push: git('push', '--quiet', 'origin', f'HEAD:{branch}')
        log(msg + ('' if a.no_push else f' -> pushed to {branch}; GitHub builds the new installer'))
    state.update(fingerprint=fp, branch=branch); json.dump(state, open(state_f, 'w', encoding='utf-8'))


if __name__ == '__main__':
    try: main()
    except Exception as e: log('FAILED:', e); raise
