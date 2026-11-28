import json
import errno
import threading
import webbrowser
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
from server import Handler, PROJECT_INSTANCE

def start():
    # Each unpacked project gets its own origin for browser drafts and cut marks.
    # Look for a running copy before claiming a free port, even if a lower one is free.
    for port in range(8774, 8806):
        url = f'http://127.0.0.1:{port}'
        try:
            with urlopen(url + '/api/project', timeout=.4) as response:
                if json.load(response).get('instance') == PROJECT_INSTANCE:
                    webbrowser.open(url)
                    return
        except (OSError, ValueError, AttributeError):
            continue
    for port in range(8774, 8806):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
    else:
        raise RuntimeError('Все порты монтажной заняты (8774–8805)')
    url = f'http://127.0.0.1:{port}'
    print(f'Монтажная {url} · оставьте это окно открытым во время съёмки.', flush=True)
    threading.Timer(.3, webbrowser.open, args=[url]).start()
    with server:
        server.serve_forever()

if __name__ == '__main__':
    start()
