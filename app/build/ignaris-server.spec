# PyInstaller recipe for the match server: one folder with ignaris-server(.exe), the Python runtime, the rules engine
# (Card Studio's playtester, kept as plain files so it is loaded exactly as in the Studio) and the server's data.
# Build from app/:  pyinstaller build/ignaris-server.spec --distpath build/server-dist --workpath build/pyi-work --noconfirm
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, '..', '..'))
ENGINE = os.path.join(ROOT, 'engine', 'playtester')
engine_files = [(os.path.join(ENGINE, f), 'playtester') for f in os.listdir(ENGINE)
                if f.endswith(('.py', '.json', '.html', '.ico')) and f not in ('tests.py',)]
# Every module the playtester imports (it is loaded at run time, so PyInstaller can't follow its imports): read from its source.
import ast
own = {f[:-3] for f in os.listdir(ENGINE) if f.endswith('.py')}
stdlib = set()
for f in os.listdir(ENGINE):
    if not f.endswith('.py'): continue
    for node in ast.walk(ast.parse(open(os.path.join(ENGINE, f), encoding='utf-8').read())):
        if isinstance(node, ast.Import): names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module: names = [node.module]
        else: continue
        stdlib.update(n for n in names if n.split('.')[0] not in own)
stdlib = sorted(stdlib)
print('playtester imports:', ', '.join(stdlib))

a = Analysis([os.path.join(ROOT, 'server', 'run_server.py')], pathex=[os.path.join(ROOT, 'server')],
             datas=engine_files + [(os.path.join(ROOT, 'server', 'data'), 'data')],
             hiddenimports=stdlib + ['ignaris_server', 'ignaris_server.app'], excludes=['tkinter'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ignaris-server', console=True, icon=os.path.join(ENGINE, 'ignaris.ico'))
coll = COLLECT(exe, a.binaries, a.datas, name='ignaris-server')
