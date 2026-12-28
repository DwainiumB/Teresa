"""The 3D view and zooming on the graph: every track loads and fits real ghosts, the camera, and the panel in the app.  (about 30 s)

    python tests/test_view3d.py [FOLDER WITH THE KINOKO SAMPLES]"""
from paths import HOME
import ctypes
from pathlib import Path
import sys
import time
import tkinter as tk

import numpy as np

import cleanup
import desktop as ui
from names import COURSES
from rkg import decode_rkg_bytes, parse_rkg
import view3d


def on_track(places, course):
    """How many of the places have a surface of this track right under them."""
    t = view3d.track(course)[0].reshape(-1, 3, 3).astype(float)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    n = np.cross(b - a, c - a)
    area = np.maximum(np.linalg.norm(n, axis=1), 1e-9)
    n /= area[:, None]
    found = 0
    for p in places:
        d = ((p - a) * n).sum(1)
        at = p - d[:, None] * n
        inside = np.stack([(np.cross(y - x, at - x) * n).sum(1) for x, y in ((a, b), (b, c), (c, a))]) / area
        found += bool(((d > -60) & (d < 150) & (n[:, 1] > .3) & (inside > -.02).all(0)).any())
    return found


def tracks(samples):
    ghosts = {}
    for folder in (HOME / 'suite-inputs', HOME / 'ghosts', samples / 'samples'):
        for p in folder.rglob('*.rkg') if len(ghosts) < 32 else ():
            data = p.read_bytes()
            try:
                h = parse_rkg(data)
                if h['course'] in ghosts or h['driftAuto'] or h['laps'] != 3 or not h['timeMs']:
                    continue
                decode_rkg_bytes(data)
            except (ValueError, IndexError):
                continue
            ghosts[h['course']] = data
    for course in range(32):
        corners, colors = view3d.track(course)
        assert len(corners) == len(colors) > 3000 and np.isfinite(corners).all(), COURSES[course]
    for course, data in ghosts.items():
        with cleanup.Ghost(data, 1) as g:
            rows = g.ref[420::211]
        places = rows[(rows[:, 13].astype(int) & 4) > 0][:, 2:5]
        n = on_track(places, course)
        assert n >= .7 * len(places) > 0, (COURSES[course], n, len(places))
    print(f'32 tracks loaded, {len(ghosts)} checked with a ghost', flush=True)


def app():
    errors = []
    ui.gamefiles.save_setting = lambda *a: None
    saved = {k: v for k, v in ui.gamefiles.load_settings().items() if k != 'view3d'}
    ui.gamefiles.load_settings = lambda: dict(saved)
    ui.mb.showerror = lambda title, text: errors.append(text)

    def start():
        root = tk.Tk()
        a = ui.Desktop(root)
        root.geometry('1100x760+60+60')
        root.report_callback_exception = lambda *info: errors.append(repr(info[1]))
        assert not a.view_on.get() and not a.lower.panes()[1:]                          # off until someone turns it on
        return root, a

    def wait(done, sec=25):
        end = time.monotonic() + sec
        while not done():
            assert time.monotonic() < end and not errors, errors
            root.update()
            time.sleep(.01)

    def picture():
        """What the graphics card has drawn."""
        v.draw()
        w, h = v.screen.winfo_width(), v.screen.winfo_height()
        out = ctypes.create_string_buffer(w * h * 3)
        g = v.gl.gl
        g.glReadBuffer(0x0404)                                # the front
        g.glPixelStorei(0x0D05, 1)
        g.glReadPixels(0, 0, w, h, 0x1907, 0x1401, out)
        assert not g.glGetError()
        return np.frombuffer(out.raw, np.uint8).reshape(h, w, 3).astype(int)
    root, a = start()
    v = a.view
    root.attributes('-topmost', True)
    v.point, point = lambda row: None, v.point                # the real mouse stays out of it
    a.load([HOME / 'suite-inputs/ryf-rta-0-58-648.rkg'])
    wait(lambda: a.timeline.data)
    a.view_box.invoke()                                       # turned on with a ghost already there
    wait(lambda: v.mesh and v.screen.winfo_ismapped())
    a.set_goal('Section')
    a.values['from_row'].set('1900')
    a.values['to_row'].set('2300')
    wait(lambda: v.chosen == (1900, 2300))
    assert len(v.part()) == 401 and not v.failed
    for shape in (.6, 1, 2.5):                                # the chosen part is always in view
        m, _ = v.matrix(shape)
        p = np.c_[v.part(), np.ones(401)] @ m.T
        assert (np.abs(p[:, :2] / p[:, 3:]) < .9).all() and (p[:, 3] > 0).all()
    # Zooming in on the graph makes every frame easy to hit.
    t, c = a.timeline, a.timeline.canvas
    x = round(t.x(2100))
    for _ in range(30):
        c.event_generate('<MouseWheel>', x=x, y=80, delta=120)
    first, last = t.shown
    assert last - first == t.CLOSEST and abs(t.row(x) - 2100) <= 5 and v.chosen == (1900, 2300)
    c.event_generate('<Button-3>', x=500, y=80)
    c.event_generate('<B3-Motion>', x=400, y=80, state=1024)
    assert t.shown[0] > first and t.shown[1] - t.shown[0] == t.CLOSEST
    first, last = t.shown
    a.values['from_row'].set('1900')
    c.event_generate('<Button-1>', x=round(t.x(first + 7)), y=80)
    c.event_generate('<B1-Motion>', x=round(t.x(first + 40)), y=80, state=256)
    c.event_generate('<ButtonRelease-1>', x=round(t.x(first + 40)), y=80)
    root.update()
    assert v.chosen == (first + 7, first + 40), (v.chosen, first)                      # to the frame
    c.event_generate('<Button-1>', x=round(t.x(first + 40)), y=80)
    for _ in range(12):
        c.event_generate('<B1-Motion>', x=t.LEFT + t.wide + 60, y=80, state=256)
    c.event_generate('<ButtonRelease-1>', x=t.LEFT + t.wide + 60, y=80)
    assert t.shown[0] > first and int(a.values['to_row'].get()) == t.shown[1] > last       # dragged past the edge
    # The scroll bar moves the graph and never the section.
    root.update()
    kept, y = v.chosen, t.bottom + 18
    left, right = t.thumb()
    c.event_generate('<Button-1>', x=round(left + 5), y=y)
    c.event_generate('<B1-Motion>', x=round(left + 205), y=y + 40, state=256)          # may leave the bar meanwhile
    assert abs(t.thumb()[0] - left - 200) <= 2
    c.event_generate('<B1-Motion>', x=5000, y=y, state=256)
    assert t.shown[1] == t.data['finish']
    c.event_generate('<B1-Motion>', x=-500, y=y, state=256)
    c.event_generate('<ButtonRelease-1>', x=-500, y=y)
    assert t.shown[0] == 240 and t.slide is None
    c.event_generate('<Button-1>', x=600, y=y)                # beside the handle
    c.event_generate('<ButtonRelease-1>', x=600, y=y)
    root.update()
    assert t.thumb()[0] <= 600 <= t.thumb()[1] and v.chosen == kept
    for _ in range(40):
        c.event_generate('<MouseWheel>', x=x, y=80, delta=-120)
    assert t.shown == (240, t.data['finish'])
    a.values['from_row'].set('1900')
    a.values['to_row'].set('2300')
    wait(lambda: v.chosen == (1900, 2300))
    one = picture()
    orange = (one[..., 0] > 220) & (abs(one[..., 1] - 153) < 25) & (one[..., 2] < 60)
    assert orange.sum() > 200 and len(np.unique(one.reshape(-1, 3), axis=0)) > 30, orange.sum()
    v.other_camera()
    assert (picture() != one).any()
    before = v.matrix(1)[0]
    point(3000)
    assert v.kart() == 3000 - 240 and (v.matrix(1)[0] != before).any()
    point(None)
    assert v.kart() == 1900 - 240 and (v.matrix(1)[0] == before).all()
    a.menus['View'].invoke('Track in 3D')
    root.update()
    assert not v.screen.winfo_ismapped()
    a.menus['View'].invoke('Track in 3D')
    root.update()
    assert v.screen.winfo_ismapped() and not v.failed
    picture()
    a.look.set('Light')
    a.theme()
    a.close()
    # Without OpenGL there are words in its place and everything else works.
    class Broken:
        def __init__(self, window):
            raise OSError('Windows could not start OpenGL')
    real, view3d.GL = view3d.GL, Broken
    root, a = start()
    v = a.view
    a.load([HOME / 'suite-inputs/ryf-rta-0-58-648.rkg'])
    wait(lambda: a.timeline.data)
    a.view_box.invoke()
    wait(lambda: v.failed)
    assert 'does not work on this computer' in v.words.cget('text') and str(a.start.cget('state')) == 'normal'
    a.set_goal('Section')
    root.update()
    a.close()
    view3d.GL = real
    assert not errors, errors


if __name__ == '__main__':
    tracks(Path(sys.argv[1] if len(sys.argv) > 1 else 'D:/Kinoko'))
    app()
    print('PASSED')
