# PyInstaller recipe for the match server: one folder with ignaris-server(.exe), the Python runtime, the rules engine
# (Card Studio's playtester, kept as plain files so it is loaded exactly as in the Studio) and the server's data.
# Build from app/:  pyinstaller build/ignaris-server.spec --distpath build/server-dist --workpath build/pyi-work --noconfirm
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, '..', '..'))
ENGINE = os.path.join(ROOT, 'engine', 'playtester')
engine_files = [(os.path.join(ENGINE, f), 'playtester') for f in os.listdir(ENGINE)
                if f.endswith(('.py', '.json', '.html', '.ico')) and f not in ('tests.py',)]
# the standard-library modules the playtester imports (it is loaded at run time, so PyInstaller can't see them)
stdlib = ['argparse', 'collections', 'concurrent.futures', 'copy', 'csv', 'ctypes', 'difflib', 'http.server', 'itertools', 'json',
          'math', 'multiprocessing', 'random', 're', 'runpy', 'shutil', 'subprocess', 'tempfile', 'time', 'urllib.parse',
          'urllib.request', 'xml.etree.ElementTree', 'xml.sax.saxutils', 'html', 'statistics', 'functools', 'heapq', 'bisect']

a = Analysis([os.path.join(ROOT, 'server', 'run_server.py')], pathex=[os.path.join(ROOT, 'server')],
             datas=engine_files + [(os.path.join(ROOT, 'server', 'data'), 'data')],
             hiddenimports=stdlib + ['ignaris_server', 'ignaris_server.app'], excludes=['tkinter'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ignaris-server', console=True, icon=os.path.join(ENGINE, 'ignaris.ico'))
coll = COLLECT(exe, a.binaries, a.datas, name='ignaris-server')
