"""The search viewer: a window of its own with the real track and kart, that replays what a search is trying.

It is a web page (viewer/index.html, from the Kinoko web player's live view), shown by Edge without its bars, or by the default
browser. This serves the page, the models (models.py) and the newest attempts, to this computer only. While the window is open the
search writes its best attempts to live.json once a second (Search.show_live in section_search.py)."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

import gamefiles
import models
from gamefiles import FILES

PAGE = Path(gamefiles.PARTS) / 'teresa' / 'viewer'
KINDS = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.glb': 'model/gltf-binary'}


def edge():
    for key in ('ProgramFiles(x86)', 'ProgramFiles', 'LocalAppData'):
        p = Path(os.environ.get(key, 'C:/')) / 'Microsoft/Edge/Application/msedge.exe'
        if p.is_file():
            return str(p)


class Viewer:
    """tick() is called by the app a few times a second. The server's threads only read `body` and `stamp`."""

    def __init__(self, child):
        self.child = child                                    # desktop.child: how to start a part of Teresa in the background
        self.stamp, self.body, self.asked = 0, b'', 0.
        self.state = self.maker = self.log = self.live = self.drawn = self.failed = self.combo = None
        self.view, self.stamped, self.touched = 'null', 0, 0.
        viewer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                viewer.answer(self)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.address = f'http://127.0.0.1:{self.server.server_port}/'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    # ----------------------------------------------------------------- server
    def answer(self, request):
        url = urlsplit(request.path)
        name = url.path.lstrip('/') or 'index.html'
        kind, data = KINDS['.json'], None
        if request.headers.get('Host') != urlsplit(self.address).netloc:                       # another site posing as this one
            return request.send_error(403)
        if name == 'state':
            self.asked = time.monotonic()
            if parse_qs(url.query).get('have') == [str(self.stamp)]:
                request.send_response(204)
                return request.end_headers()
            data = self.body
        else:
            root, inside = (models.MODELS, name[7:]) if name.startswith('models/') else (PAGE, name)
            p = (root / inside).resolve()
            if root.resolve() in p.parents and p.suffix in KINDS and p.is_file():
                kind, data = KINDS[p.suffix], p.read_bytes()
        if data is None:
            return request.send_error(404)
        request.send_response(200)
        request.send_header('Content-Type', kind)
        request.send_header('Content-Length', str(len(data)))
        request.send_header('Cache-Control', 'no-store')
        request.end_headers()
        try:
            request.wfile.write(data)
        except OSError:                                       # the window was closed
            pass

    def open(self):
        self.asked = time.monotonic() + 10                    # counts as open while the browser starts
        self.failed = None                                    # another try at the models
        browser = edge()
        if browser:
            subprocess.Popen([browser, '--app=' + self.address, '--window-size=1180,800', '--no-first-run'])
        else:
            webbrowser.open(self.address)

    @property
    def watched(self):
        return time.monotonic() - self.asked < 6

    # ------------------------------------------------------------------- app
    def tick(self, app):
        if self.maker and self.maker.poll() is not None:
            self.log.seek(0)
            text = self.log.read().decode('utf-8', 'replace').strip()
            self.failed = (self.combo, text.splitlines()[-1].removeprefix('ERROR: ') if text else 'It ended unexpectedly') if self.maker.returncode else None
            self.log.close()
            self.maker = None
        if not self.watched:
            return
        if not app.source or not app.timeline.data:
            return self.put(None, None, '', 'Load a ghost in Teresa.', 'null')
        self.models(app)
        self.attempts(app)
        course, character, vehicle = self.combo
        track, kart = models.track_ready(course), models.kart_ready(character, vehicle)
        failed = self.failed[1] if self.failed and self.failed[0] == self.combo else None
        if not track or not kart and not failed:
            return self.put(None, None, '', f'The models could not be made: {failed}' if failed else 'Making the track and kart models. This happens once for each.', 'null')
        note = ''
        if self.live is None and app.proc and not app.section():
            note = 'Whole race searches do not show their attempts here yet.'
        elif app.proc:
            note = 'Paused' if app.metrics.get('paused') else 'Searching' if self.live else 'Starting'
        elif self.live:
            note = 'The search has ended.'
        if failed:
            note = (note + ' No kart model: choose File, Kart models.').strip()
        self.put(FILES[course], models.kart_name(character, vehicle) if kart else None, note, '', self.view)

    def put(self, *state):
        if state != self.state:
            self.state = state
            track, kart, note, message, view = state
            n = self.stamp + 1
            self.body = (json.dumps(dict(stamp=n, track=track, kart=kart, note=note, message=message))[:-1] + ', "view": ' + view + '}').encode()
            self.stamp = n

    def models(self, app):
        """Make the models of the loaded ghost if they are not there yet."""
        self.combo = app.course, app.character, app.vehicle
        ready = models.track_ready(self.combo[0]) and models.kart_ready(*self.combo[1:])
        if not ready and not self.maker and (self.failed or [None])[0] != self.combo:
            cmd, opts = self.child('models')
            self.log = tempfile.TemporaryFile()
            self.maker = subprocess.Popen([*cmd, *map(str, self.combo)], stdout=self.log, stderr=subprocess.STDOUT, **opts)

    def attempts(self, app):
        """The newest attempts of the search, or the loaded ghost if there are none."""
        if app.proc:
            if time.monotonic() - self.touched > 2:
                (app.ipc / 'watch').touch()                   # tells the search that someone is looking
                self.touched = time.monotonic()
            try:
                f = app.ipc / 'live.json'
                changed = f.stat().st_mtime_ns
                if changed != self.stamped:
                    self.live = self.view = f.read_text()
                    self.stamped, self.drawn = changed, None
            except OSError:                                   # not written yet, or being replaced
                pass
        if self.live is None:
            data = app.timeline.data
            part = app.region(data['finish']) or (data['go'], data['finish'])
            if self.drawn != (id(data), part):
                self.drawn = id(data), part
                a, b = (n - data['go'] for n in part)
                path = [[round(v, 3) for v in p] + [s] for p, s in zip(data['path'][a:b + 1:2], data['speed'][a:b + 1:2])]
                self.view = json.dumps(dict(title=f'Frames {part[0]} to {part[1]}', first=part[0], step=2, ghost=path, attempts=[]))

    def forget(self):
        """Another ghost or another search: its attempts are not those of the last one."""
        self.live = self.drawn = None
        self.stamped = 0

    def close(self):
        if self.maker:
            self.maker.kill()
            self.maker.wait()
            self.log.close()
        self.server.shutdown()
        self.server.server_close()
