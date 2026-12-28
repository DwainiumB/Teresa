"""The search viewer: models, its web server, and the attempts of a real search. No browser is opened.  (about 30 s)"""
import paths  # finds the app
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
import tkinter as tk
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

import desktop as ui
import gamefiles
import models
import watch
from brres import Picture


def get(address, name, **headers):
    try:
        with urlopen(Request(address + name, headers=headers), timeout=10) as r:
            return r.status, r.read()
    except HTTPError as e:
        return e.code, b''


def main(source):
    # the PNG writer, read back by Tk
    root = tk.Tk()
    pixels = np.random.default_rng(1).integers(0, 256, (7, 5, 3), np.uint8)
    with tempfile.TemporaryDirectory(dir=ui.RUNS) as tmp:
        tmp = Path(tmp)
        Picture(pixels).save(str(tmp / 'x.png'))
        image = tk.PhotoImage(file=str(tmp / 'x.png'), master=root)
        assert all(image.get(x, y) == tuple(pixels[y, x]) for x in range(5) for y in range(7))

        # models, in a folder of their own, with and without kart files
        models.MODELS = tmp / 'models'
        ui.RUNS = tmp / 'runs'
        ui.RUNS.mkdir()
        gamefiles.save_setting = lambda *a: None
        saved = {k: v for k, v in gamefiles.load_settings().items() if k != 'watch'}
        gamefiles.load_settings = lambda: dict(saved)
        opened = []
        watch.edge = lambda: None
        watch.webbrowser.open = opened.append
        app = ui.Desktop(root)
        errors = []
        ui.mb.showerror = lambda title, text: errors.append(str(text))
        root.report_callback_exception = lambda *info: errors.append(repr(info[1]))

        def wait(condition, sec=40):
            end = time.monotonic() + sec
            while not condition():
                root.update()
                assert not errors, errors
                assert time.monotonic() < end, (app.note.cget('text'), app.viewer and app.viewer.body[:300])
                time.sleep(.02)

        # Hidden until it is turned on.
        def there():
            root.update()
            file = app.menus['File']
            names = [file.entrycget(i, 'label') for i in range(file.index('end') + 1) if file.type(i) == 'command']
            assert names.count('Kart models…') <= 1
            return app.watch_button.winfo_ismapped(), 'Kart models…' in names
        assert there() == (0, False)
        for on in (1, 0, 1):
            app.menus['View'].invoke('Watch search (test)')
            assert there() == (on, bool(on))
        app.watch_button.invoke()
        viewer, address = app.viewer, app.viewer.address
        assert opened == [address] and address.startswith('http://127.0.0.1:')

        def state():
            viewer.asked = time.monotonic()                   # as the page would
            return json.loads(viewer.body or b'{}')
        wait(lambda: 'Load a ghost' in state().get('message', ''))
        app.load([source])
        wait(lambda: app.timeline.data)
        course, who, what = app.course, app.character, app.vehicle
        models.make_track(course)
        track = models.MODELS / 'tracks' / models.FILES[course]
        data = (track / 'track.glb').read_bytes()
        assert data[:4] == b'glTF' and struct.unpack_from('<I', data, 8)[0] == len(data)
        kart = bool(gamefiles.kart_file(models.kart_name(who, what)))
        if kart:
            models.make_kart(who, what)
        else:                                                 # says so, and shows the track with an arrow
            viewer.failed = (course, who, what), 'no kart files'
            print('  (no Race/Kart in the game files: the kart model was not checked)')
        assert not list(models.MODELS.rglob('*.part'))
        wait(lambda: state().get('view'))
        first = state()
        assert first['track'] == models.FILES[course] and bool(first['kart']) == kart and not first['view']['attempts']

        # the server: the page's files and the models, and nothing else
        assert get(address, '')[0] == 200 and b'Teresa' in get(address, '')[1]
        page = get(address, '')[1].decode()
        assert '//cdn' not in page and all(get(address, n)[0] == 200 for n in ('three.min.js', 'GLTFLoader.js', 'OrbitControls.js', 'SkeletonUtils.js'))
        assert get(address, f'models/tracks/{models.FILES[course]}/track.glb') == (200, data)
        for bad in ('../desktop.py', '..%2fdesktop.py', 'models/../../settings.json', '../../settings.json', 'C:/Windows/win.ini', 'nothing.js'):
            assert get(address, bad)[0] == 404, bad
        assert get(address, 'state', Host='example.com')[0] == 403
        assert get(address, 'state?have=-1')[0] == 200 and get(address, f'state?have={viewer.stamp}')[0] == 204

        # a real search
        app.set_goal('Section')
        app.values['from_row'].set('1500')
        app.values['to_row'].set('1700')
        app.values['workers'].set('4')
        app.values['seconds'].set('12s')
        app.start.invoke()
        seen = set()

        def searching():
            v = state().get('view')
            if v and v['attempts']:
                seen.add(v['runs'])
            return app.proc is None
        wait(searching, 60)
        assert len(seen) >= 3, seen
        v = state()['view']
        assert v['title'] == 'Frames 1500 to 1700' and v['first'] == 1500 and 2 <= len(v['attempts']) <= 6
        ghost, best = np.array(v['ghost']), np.array(v['attempts'][0]['path'])
        assert ghost.shape[1] == best.shape[1] == 8 and np.allclose(ghost[0], best[0], atol=.11)       # same start
        whole = np.array(app.timeline.data['path'])
        assert np.allclose(ghost[:, :3], whole[1500 - app.timeline.data['go']:][:2 * len(ghost):2, :3], atol=.01)    # the right frames
        gains = [c['gain'] for c in v['attempts'] if c['gain'] is not None]
        assert gains == sorted(gains, reverse=True), gains
        wait(lambda: 'ended' in state()['note'])

        # nobody looks: nothing is asked of the search
        viewer.asked = 0
        old = viewer.stamp
        app.start.invoke()
        ipc = app.ipc
        wait(lambda: app.metrics.get('frames') and app.metrics.get('seconds', 0) > 4 or app.proc is None)
        assert app.proc and not (ipc / 'watch').exists() and not (ipc / 'live.json').exists() and viewer.stamp == old
        app.send('stop')
        wait(lambda: app.proc is None)
        app.menus['View'].invoke('Watch search (test)')       # turned off: its server is gone too
        assert there() == (0, False) and app.viewer is None
        try:
            urlopen(address, timeout=3)
            raise AssertionError('still served')
        except OSError:
            pass
        app.close()
    print('PASS: search viewer')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
