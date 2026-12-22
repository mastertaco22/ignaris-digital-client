"""The playtester as it runs inside Ignaris Card Studio.

The studio starts this program in the background and shows its page in the Playtest section. Usage:
    sidecar.py <data folder>
It prints "IGNARIS_PORT <port>" once the server is listening, and quits when the studio closes its input.
For Claude, programming card effects on this PC (see custom.py):
    sidecar.py --data <data folder> --check-effects [card ...]   check the effect files in <data folder>/effects
    sidecar.py --data <data folder> --python script.py [args]    run a script with the playtester's modules
Saved results, card edits and ratings live in the data folder, exactly as in the standalone Playtester.
"""
import json, os, sys, threading, time
if '--multiprocessing-fork' in sys.argv:                          # a card-test worker process starting: note it
    import wlog; wlog.mark('started')


def _setup(data):
    os.makedirs(data, exist_ok=True)
    os.environ['IGNARIS_DATA'] = data                              # read by server, engine, bots and sheetsync at import
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(os.path.join(data, 'ignaris.log'), 'a', buffering=1, encoding='utf-8')


def make_handler(server, sheetsync):
    class Studio(server.H):
        def do_POST(s):
            if s.path != '/api/studio/cards': return server.H.do_POST(s)
            try: o = json.loads(s.rfile.read(int(s.headers.get('Content-Length', 0))) or b'{}')
            except ValueError: return s.send({'error': 'bad request'}, code=400)
            dry = bool(o.get('dry'))
            if not dry and server.job['running']:
                return s.send({'error': 'Wait for the current test to finish (or stop it) before changing cards.'}, code=409)
            try:
                tabs = {str(k): [[('' if v is None else str(v)) for v in row] for row in rows] for k, rows in (o.get('tabs') or {}).items()}
                cards, problems, aliases = sheetsync.from_sheet(tabs)
                if not cards: raise ValueError('No cards found: the studio needs Name and Type fields (and Rarity, Level...).')
                res = dict(sheetsync.plan(cards), problems=problems, aliases=aliases)
                if not dry: sheetsync.apply(cards)
                res.update(time=time.strftime('%Y-%m-%d %H:%M'), applied=not dry, ok=True)
                return s.send(res)
            except ValueError as e: return s.send({'error': str(e)}, code=400)
    return Studio


def cli():
    """The command-line tools Claude uses while programming effects. False when started normally (by the studio)."""
    a = sys.argv[1:]
    if not ({'--check-effects', '--python'} & set(a)): return False
    data = None
    if '--data' in a:
        i = a.index('--data'); data = a[i + 1] if i + 1 < len(a) else None; del a[i:i + 2]
    data = os.path.abspath(data or os.path.join(os.path.expanduser('~'), 'IgnarisPlaytester'))
    os.makedirs(data, exist_ok=True); os.environ['IGNARIS_DATA'] = data
    for f in (sys.stdout, sys.stderr):
        try: f.reconfigure(encoding='utf-8', errors='replace')
        except Exception: pass
    if a and a[0] == '--check-effects':
        import custom; sys.exit(custom.check([x for x in a[1:] if x.strip()]))
    if len(a) < 2: print('usage: --python script.py [args]'); sys.exit(2)
    import runpy
    f = os.path.abspath(a[1]); sys.argv = [f] + a[2:]; sys.path.insert(0, os.path.dirname(f))
    runpy.run_path(f, run_name='__main__'); sys.exit(0)


def main():
    if cli(): return
    data = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser('~'), 'IgnarisPlaytester')
    _setup(data)
    from http.server import ThreadingHTTPServer
    import server, sheetsync
    srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(server, sheetsync))
    server.PORT = srv.server_address[1]
    threading.Thread(target=server.sync_on_start, daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f'IGNARIS_PORT {server.PORT}', flush=True)
    # The studio holds our input open and closes it when it quits. Read the raw pipe, not sys.stdin: a thread blocked in
    # sys.stdin.read() holds its lock, and worker processes for the card tests close sys.stdin as they start (they would hang).
    try: fd = sys.stdin.fileno() if sys.stdin else None
    except (OSError, ValueError): fd = None
    sys.stdin = open(os.devnull)
    if fd is None:
        while True: time.sleep(3600)
    if os.name == 'nt': _wait_pipe_closed(fd)
    else:
        try:
            while os.read(fd, 1024): pass
        except OSError: pass
    _stop_workers(); os._exit(0)


def _wait_pipe_closed(fd):
    """Windows: wait for the studio to close our input without a read that blocks. A pending read on the pipe also blocks
    every card-test worker process as it starts (Windows serializes access to that pipe), so the workers never answered.
    Instead look at the pipe once a second."""
    import ctypes, msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.PeekNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.GetFileType.argtypes = [wintypes.HANDLE]
    try: h = msvcrt.get_osfhandle(fd)
    except OSError: return
    if k32.GetFileType(h) != 3:                                    # not a pipe (a console, a file): nothing will close it
        while True: time.sleep(3600)
    avail = wintypes.DWORD()
    while k32.PeekNamedPipe(h, None, 0, None, ctypes.byref(avail), None):   # fails once the studio has closed its end
        if avail.value: os.read(fd, avail.value)                   # there is data, so this returns at once
        time.sleep(1)


def _stop_workers():
    """Worker processes of a running card test would keep going after we quit (and keep this program's files locked, so an
    update cannot replace them): stop them first."""
    try:
        import multiprocessing
        for c in multiprocessing.active_children():
            try: c.terminate()
            except Exception: pass
    except Exception: pass


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()                               # the card tests run on every core: lets the frozen exe start workers
    main()
