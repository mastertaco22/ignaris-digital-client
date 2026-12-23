"""Starts the Ignaris Digital match server inside the Android app (Chaquopy), on 127.0.0.1, for the app's WebView.

root: the game files MainActivity copied to the phone (server/, engine/playtester/, ui/, assets/); data: where the player's
decks, settings and friend-game profile are kept. Returns the port. The server is the PC app's, unchanged.
"""
import os, sys, threading

PORT = 47811                     # the same port each start, so the screens' saved settings (kept per address) stay


_port = None


def start(root, data):
    global _port
    if _port: return _port                       # the activity was recreated while the app kept running
    os.makedirs(data, exist_ok=True)
    os.environ.update(
        HOME=data, XDG_CONFIG_HOME=data,
        IGNARIS_UI=os.path.join(root, 'ui'), IGNARIS_ASSETS=os.path.join(root, 'assets'),
        IGNARIS_ENGINE=os.path.join(root, 'engine', 'playtester'), IGNARIS_ENGINE_BUILT='1',
        IGNARIS_CLIENT_DATA=os.path.join(data, 'cards'), IGNARIS_ONLINE_DATA=os.path.join(data, 'online'))
    server = os.path.join(root, 'server')
    if server not in sys.path: sys.path.insert(0, server)
    from http.server import ThreadingHTTPServer
    from ignaris_server import app
    try: srv = ThreadingHTTPServer(('127.0.0.1', PORT), app.H)
    except OSError: srv = ThreadingHTTPServer(('127.0.0.1', 0), app.H)        # taken: any free port
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name='ignaris-server', daemon=True).start()
    _port = srv.server_address[1]
    print('IGNARIS_PORT', _port, flush=True)
    return _port
