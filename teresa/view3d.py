"""The track in 3D for the desktop app: its surfaces, the ghost's path and the part to be searched.

The shapes are what the kart drives on and hits (course.kcl in the game's own course file), so there are no textures and no moving
objects. Drawn with the OpenGL that is part of Windows."""
import ctypes as C
from ctypes import wintypes as W
from functools import lru_cache
import os
import struct
import threading
import tkinter as tk
from tkinter import ttk

import numpy as np

import gamefiles
from gamefiles import FILES
from rkg import _yaz_decompress

# Surface types of the game that can be seen, and their colour. The others are invisible walls and triggers.
ROAD, SLIPPERY, ROUGH, RAMP, WALL = (.56, .58, .63), (.50, .60, .68), (.27, .43, .27), (.35, .62, .62), (.40, .37, .45)
COLORS = {0: ROAD, 1: SLIPPERY, 2: (.42, .50, .33), 3: ROUGH, 4: (.21, .35, .22), 5: SLIPPERY, 6: (.85, .62, .20), 7: RAMP, 8: RAMP, 10: (.16, .24, .36),
          11: (.25, .42, .62), 12: WALL, 15: WALL, 19: RAMP, 20: WALL, 21: (.60, .55, .50), 22: ROAD, 23: ROAD, 25: WALL, 29: ROAD, 30: WALL}
LENS = .5                                                     # half the height of the view, as an angle


def course_file(data, name):
    """One file out of a course (.szs)."""
    u = bytes(_yaz_decompress(data))
    root = struct.unpack_from('>I', u, 4)[0]
    count = struct.unpack_from('>I', u, root + 8)[0]
    for i in range(count):
        kind, at, size = struct.unpack_from('>III', u, root + 12 * i)
        text = root + 12 * count + (kind & 0xFFFFFF)
        if not kind >> 24 and u[text:u.index(b'\0', text)] == name:
            return u[at:at + size]
    raise ValueError('The course file has no ' + name.decode())


def triangles(kcl):
    """(corners [n, 3, 3], normals [n, 3], surface types [n]) of a .kcl"""
    corners, normals, prisms, end = struct.unpack_from('>4I', kcl)
    def vectors(part):
        return np.frombuffer(part[:len(part) // 12 * 12], '>f4').reshape(-1, 3).astype(float)
    corners, normals = vectors(kcl[corners:normals]), vectors(kcl[normals:prisms + 16])
    part = kcl[prisms + 16:end]
    p = np.frombuffer(part[:len(part) // 16 * 16], np.dtype([('height', '>f4'), *((n, '>u2') for n in ('corner', 'face', 'a', 'b', 'c', 'type'))]))
    first, face, a, b, c = corners[p['corner']], normals[p['face']], normals[p['a']], normals[p['b']], normals[p['c']]
    height = p['height'].astype(float)[:, None]
    along_a, along_b = np.cross(a, face), np.cross(b, face)
    with np.errstate(all='ignore'):
        second = first + along_b * height / (along_b * c).sum(1)[:, None]
        third = first + along_a * height / (along_a * c).sum(1)[:, None]
    t = np.stack([first, second, third], 1)
    good = np.isfinite(t).all((1, 2)) & (np.abs(t) < 1e6).all((1, 2))
    t, face = t[good], face[good]
    turned = (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * face).sum(1) < 0
    t[turned] = t[turned][:, ::-1]                            # corners run the same way round, so that back faces can be left out
    return t, face, p['type'][good] & 31


@lru_cache(4)
def track(course):
    """(corners, colours) of the visible triangles, ready to draw."""
    path = os.path.join(gamefiles.game_root(), 'Race', 'Course', FILES[course] + '.szs')
    with open(path, 'rb') as f:
        t, face, kind = triangles(course_file(f.read(), b'course.kcl'))
    seen = np.isin(kind, list(COLORS))
    table = np.zeros((32, 3))
    for k, color in COLORS.items():
        table[k] = color
    light = .45 + .55 * np.clip(face[seen] @ np.array([.30, .87, .39]), 0, 1)
    color = np.repeat(table[kind[seen]] * light[:, None], 3, 0)
    return t[seen].reshape(-1, 3).astype(np.float32), color.astype(np.float32)


class Format(C.Structure):
    _fields_ = [('size', W.WORD), ('version', W.WORD), ('flags', W.DWORD), ('bytes', C.c_ubyte * 20), ('masks', W.DWORD * 3)]


class GL:
    """OpenGL 1.1 in a window of Tk. The first calls that fail raise OSError."""

    def __init__(self, window):
        self.window = window
        self.gl, self.user, self.gdi = C.WinDLL('opengl32'), C.WinDLL('user32'), C.WinDLL('gdi32')
        P = C.c_void_p
        for dll, name, back, args in ((self.user, 'GetDC', P, [P]), (self.user, 'ReleaseDC', C.c_int, [P, P]), (self.gdi, 'ChoosePixelFormat', C.c_int, [P, P]),
                                      (self.gdi, 'SetPixelFormat', C.c_int, [P, C.c_int, P]), (self.gdi, 'SwapBuffers', C.c_int, [P]),
                                      (self.gl, 'wglCreateContext', P, [P]), (self.gl, 'wglMakeCurrent', C.c_int, [P, P]), (self.gl, 'wglDeleteContext', C.c_int, [P]),
                                      (self.gl, 'glLoadMatrixf', None, [P]), (self.gl, 'glVertexPointer', None, [C.c_int, C.c_uint, C.c_int, P]),
                                      (self.gl, 'glColorPointer', None, [C.c_int, C.c_uint, C.c_int, P]), (self.gl, 'glClearColor', None, [C.c_float] * 4),
                                      (self.gl, 'glColor4f', None, [C.c_float] * 4), (self.gl, 'glLineWidth', None, [C.c_float])):
            fn = getattr(dll, name)
            fn.restype, fn.argtypes = back, args
        self.context = None
        self.dc = self.user.GetDC(window)
        f = Format(size=40, version=1, flags=0x25)            # a window, OpenGL, two buffers
        f.bytes[1], f.bytes[15] = 32, 24                      # bits of colour and depth
        kind = self.gdi.ChoosePixelFormat(self.dc, C.byref(f))
        if kind and self.gdi.SetPixelFormat(self.dc, kind, C.byref(f)):
            self.context = self.gl.wglCreateContext(self.dc)
        if not self.context or not self.gl.wglMakeCurrent(self.dc, self.context):
            self.close()
            raise OSError('Windows could not start OpenGL')
        for on in (0x0B71, 0x0B44, 0x0BE2, 0x0B20):           # depth, no back faces, blending, smooth lines
            self.gl.glEnable(on)
        self.gl.glDepthFunc(0x0203)
        self.gl.glBlendFunc(0x0302, 0x0303)
        self.gl.glEnableClientState(0x8074)
        self.gl.glMatrixMode(0x1701)

    def shape(self, mode, points, colors=None):
        """points and colors: [n, 3] float32"""
        g = self.gl
        g.glVertexPointer(3, 0x1406, 0, points.ctypes.data)
        if colors is not None:
            g.glEnableClientState(0x8076)
            g.glColorPointer(3, 0x1406, 0, colors.ctypes.data)
        g.glDrawArrays(mode, 0, len(points))
        if colors is not None:
            g.glDisableClientState(0x8076)

    def close(self):
        if self.context:
            self.gl.wglMakeCurrent(None, None)
            self.gl.wglDeleteContext(self.context)
        if self.dc:
            self.user.ReleaseDC(self.window, self.dc)
        self.context = self.dc = None


def unit(v):
    return v / max(np.linalg.norm(v), 1e-9)


class View3D:
    """The panel. show() gives it a race, choose() the part to be searched, point() the frame under the mouse."""

    def __init__(self, parent, button):
        self.frame = tk.Frame(parent)
        row = tk.Frame(self.frame)
        row.pack(side='bottom', fill='x', pady=(4, 0))
        self.switch = button(row, 'Behind the kart', self.other_camera, width=16)
        self.switch.pack(side='left')
        self.hint = tk.Label(row, text='Drag to turn, scroll to zoom, double-click to reset', anchor='w', bd=0, font=('Segoe UI', 9))
        self.hint.pack(side='left', padx=8)
        self.screen = tk.Frame(self.frame, bg='', bd=0, highlightthickness=0)                # Tk never paints it
        self.words = tk.Label(self.frame, bd=0, font=('Segoe UI', 9), wraplength=300)
        self.gl = self.path = self.facing = self.mesh = self.chosen = self.row = self.drawn = self.later = self.grab = None
        self.go = self.course = 0
        self.loading, self.behind, self.failed = None, False, False
        self.paper, self.line = (.1, .1, .1), (.5, .7, 1)
        self.yaw, self.pitch, self.zoom = 0., .9, 1.
        for event, fn in (('<Configure>', self.soon), ('<Expose>', self.soon), ('<Button-1>', self.press), ('<B1-Motion>', self.drag),
                          ('<MouseWheel>', self.wheel), ('<Double-1>', self.reset), ('<Destroy>', self.close)):
            self.screen.bind(event, fn)
        self.say('The track shows here once a ghost is loaded.')

    def say(self, text):
        """Words in place of the picture, or None for the picture."""
        if text is None:
            self.words.pack_forget()
            self.screen.pack(fill='both', expand=True)
        else:
            self.screen.pack_forget()
            self.words.config(text=text)
            self.words.pack(fill='both', expand=True)

    # ------------------------------------------------------------- what to show
    def show(self, data, course=0):
        """data: what the timeline shows, None while there is no race."""
        self.path = self.row = self.chosen = None
        if self.failed:
            return
        if not data:
            return self.say('The track shows here once a ghost is loaded.')
        moves = np.array(data['path'], float).reshape(-1, 7)
        self.path, (x, y, z, w) = moves[:, :3], moves[:, 3:].T
        self.path[:, 1] += 20                                 # just above the road
        self.facing = np.stack([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)], 1)
        self.go = data['go']
        self.reset()
        self.load(course)

    def load(self, course):
        if self.mesh and self.course == course:
            return self.say(None)
        self.course, self.mesh, self.drawn = course, None, None
        self.say('Reading the track…')
        found = self.loading = {}

        def read():
            try:
                found['mesh'] = track(course)
            except Exception as exc:
                found['error'] = exc
        threading.Thread(target=read, daemon=True).start()

    def tick(self):
        """Called a few times a second: is the track read?"""
        if self.loading:
            found, self.loading = self.loading, None
            if 'error' in found:
                self.say(f'The track could not be shown: {found["error"]}')
            else:
                self.mesh = found['mesh']
                self.say(None if self.path is not None else 'The track shows here once a ghost is loaded.')
                self.soon()

    def choose(self, part):
        """part: (first frame, last frame) to be searched, or None"""
        if part != self.chosen:
            self.chosen = part
            self.soon()

    def point(self, row):
        """row: the frame under the mouse on the timeline, or None"""
        if row != self.row:
            self.row = row
            self.soon()

    def colors(self, paper, line, words, background):
        """The theme's colours, as Tk names."""
        def rgb(name):
            return tuple(c / 65535 for c in self.frame.winfo_rgb(name))
        self.paper, self.line = rgb(paper), rgb(line)
        self.words.config(bg=paper, fg=words)
        self.hint.config(bg=background, fg=words)
        self.soon()

    # ------------------------------------------------------------------- mouse
    def press(self, event):
        self.grab = event.x, event.y

    def drag(self, event):
        if self.grab:
            self.yaw -= (event.x - self.grab[0]) * .008
            self.pitch = min(max(self.pitch + (event.y - self.grab[1]) * .008, -.3), 1.5)
            self.grab = event.x, event.y
            self.soon()

    def wheel(self, event):
        self.zoom = min(max(self.zoom * .87 ** (event.delta / 120), .05), 8)
        self.soon()

    def reset(self, event=None):
        self.yaw, self.pitch, self.zoom = 0., .35 if self.behind else .9, 1.
        self.soon()

    def other_camera(self):
        self.behind = not self.behind
        self.switch.config(text='From above' if self.behind else 'Behind the kart')
        self.reset()

    # ----------------------------------------------------------------- drawing
    def part(self):
        """The chosen part of the path, the whole path if nothing is chosen."""
        if not self.chosen:
            return self.path
        a, b = (n - self.go for n in self.chosen)
        return self.path[max(a, 0):b + 1] if a < len(self.path) else self.path

    def kart(self):
        """Index into the path of the kart to show."""
        return min(max((self.row if self.row is not None else self.chosen[0] if self.chosen else self.go) - self.go, 0), len(self.path) - 1)

    def camera(self, shape):
        """(axes of the view: right, up, back; what it looks at; distance)"""
        i, at = self.kart(), self.path[self.kart()]
        if self.behind:
            way, size, fit = self.path[min(i + 6, len(self.path) - 1)] - self.path[max(i - 6, 0)], 700., None
            if np.linalg.norm(way[[0, 2]]) < 20:              # standing still
                way = self.facing[i]
            at, turn = at + [0, 90, 0], self.yaw
        else:
            fit = self.part()
            middle = (fit.min(0) + fit.max(0)) / 2
            reach = np.linalg.norm(fit - middle, axis=1).max()
            way, turn = fit[-1] - fit[0], self.yaw + np.pi / 2                                 # it runs from left to right
            if np.linalg.norm(way[[0, 2]]) < reach / 2:       # a whole lap has no direction: put its longest side across
                flat = fit[:, [0, 2]] - middle[[0, 2]]
                x, z = np.linalg.eigh(flat.T @ flat)[1][:, 1]
                way = np.array([x, 0, z])
            if self.row is not None and np.linalg.norm(at - middle) > reach + 1500:
                fit, size = None, 9000.                       # the mouse is elsewhere in the race: look there
            else:
                at = middle
        angle = np.arctan2(way[0], way[2]) + turn
        flat = np.cos(self.pitch)
        back = np.array([-np.sin(angle) * flat, np.sin(self.pitch), -np.cos(angle) * flat])
        right = unit(np.cross([0, 1, 0], back))
        axes = np.array([right, np.cross(back, right), back])
        if fit is not None:                                   # just far enough to see all of it, with some room
            x, y, z = axes @ (fit - at).T
            size = max((np.maximum(np.abs(x) / shape, np.abs(y)) / np.tan(LENS) * 1.2 + z).max(), 2500)
        return axes, at, size * self.zoom

    def matrix(self, shape):
        axes, at, size = self.camera(shape)
        look = np.eye(4)
        look[:3, :3] = axes
        look[:3, 3] = -axes @ (at + size * axes[2])
        near, far, q = max(20, size * .02), size + 400_000, 1 / np.tan(LENS)
        lens = np.array([[q / shape, 0, 0, 0], [0, q, 0, 0], [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)], [0, 0, -1, 0]])
        return lens @ look, size

    def marker(self, size):
        """The kart as an arrow, larger from far away."""
        i, big = self.kart(), max(1, size / 2600)
        ahead = unit(self.facing[i])
        side = unit(np.cross([0, 1, 0], ahead))
        up = np.cross(ahead, side)
        base = self.path[i]
        nose, left, right, tail, top = (base + big * (a * ahead + s * side + u * up) for a, s, u in
                                        ((130, 0, 10), (-80, 70, 10), (-80, -70, 10), (-45, 0, 10), (-50, 0, 70)))
        faces = np.array([nose, left, top, nose, top, right, left, tail, top, tail, right, top, nose, tail, left, nose, right, tail], np.float32)
        color = np.repeat(np.array([[1, .30, .25], [.85, .22, .18], [.6, .15, .12], [.6, .15, .12], [.4, .1, .1], [.4, .1, .1]], np.float32), 3, 0)
        return faces, color

    def soon(self, event=None):
        """Draw when Tk is idle, once for any number of changes."""
        if self.later is None and not self.failed:
            self.later = self.screen.after_idle(self.draw)

    def draw(self):
        self.later = None
        if self.failed or self.path is None or not self.mesh or not self.screen.winfo_ismapped():
            return
        try:
            self.paint()
        except Exception as exc:                              # the app works without it
            self.failed = True
            self.say(f'The 3D view does not work on this computer ({exc}).')

    def paint(self):
        if not self.gl:
            self.gl = GL(self.screen.winfo_id())
            self.drawn = None
        gl, g = self.gl, self.gl.gl
        wide, high = max(self.screen.winfo_width(), 1), max(self.screen.winfo_height(), 1)
        g.glViewport(0, 0, wide, high)
        g.glClearColor(*self.paper, 1)
        g.glClear(0x4100)
        m, size = self.matrix(wide / high)
        m = m.T.astype(np.float32).copy()
        g.glLoadMatrixf(m.ctypes.data)
        if self.drawn is not self.mesh:                       # kept by the graphics card
            g.glNewList(1, 0x1300)
            gl.shape(4, *self.mesh)
            g.glEndList()
            self.drawn = self.mesh
        g.glCallList(1)
        whole, part = self.path.astype(np.float32), self.part().astype(np.float32).copy()
        g.glDepthMask(0)
        for hidden in (True, False):                          # faint where the track covers it
            (g.glDisable if hidden else g.glEnable)(0x0B71)
            fade = .3 if hidden else 1
            g.glLineWidth(2)
            g.glColor4f(*self.line, fade)
            gl.shape(3, whole)
            if self.chosen:
                g.glLineWidth(5)
                g.glColor4f(1, .60, .12, fade)
                gl.shape(3, part)
        g.glDepthMask(1)
        g.glDisable(0x0B44)
        if not self.behind:
            g.glClear(0x100)                                  # from above the kart is never hidden
        faces = self.marker(size)
        gl.shape(4, *faces)
        g.glEnable(0x0B44)
        gl.gdi.SwapBuffers(gl.dc)

    def close(self, event=None):
        self.failed = True
        if self.later:
            self.screen.after_cancel(self.later)
            self.later = None
        if self.gl:
            self.gl.close()
            self.gl = None
