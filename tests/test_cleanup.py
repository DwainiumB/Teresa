"""Repair of illegal inputs and Simplify inputs: the rules, real ghosts, the command line and the app.

    python tests/test_cleanup.py [FOLDER WITH THE KINOKO SAMPLES]          (about 40 s)"""
from paths import HOME
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import zlib

import numpy as np

import cleanup
from cpu_beam import raw_block
from cpu_engine import CpuEngine
import desktop as ui
from rkg import decode_rkg, decode_rkg_bytes, encode_rkg, illegal_frames, parse_rkg
import rkg


def play(data, as_is=False):
    """The run of a file, by another way than cleanup.py uses."""
    course, character, vehicle, frames = decode_rkg_bytes(data, check=not as_is)
    raw = raw_block(frames)
    with CpuEngine(course, character, vehicle, workers=1, frames_cap=len(raw) + 16, jobs_cap=4) as eng:
        eng.as_is = as_is
        eng.inputs[:len(raw)] = raw
        job = eng.jobs(1)
        job['parent'], job['dest'], job['frames'] = -1, -1, len(raw)
        eng.run(1)
        rows = eng.rows[:len(raw)].copy()
    done = np.flatnonzero(rows[:, 0] >= 4)
    rows = rows[:done[0] + 1] if len(done) else rows
    rows[:, 13] = rows[:, 13].astype(int) & ~3                 # A and B held
    rows[:, 12] = 0                                            # the stick at the hop
    return rows


def same(a, b):
    return np.array_equal(a, b, equal_nan=True)


def dirty(ghost, change):
    """The ghost with illegal inputs written into it."""
    data = ghost.read_bytes()
    line = [list(f) for f in decode_rkg(ghost)[3]]
    change(line)
    keep, rkg._legal_buttons = rkg._legal_buttons, lambda b: b & 15
    try:
        return rkg.replace_inputs(data, [tuple(f) for f in line])
    finally:
        rkg._legal_buttons = keep


def main(samples):
    ghost = HOME / 'suite-inputs/ryf-rta-0-58-648.rkg'
    original = ghost.read_bytes()
    frames = decode_rkg(ghost)[3]
    tracks = samples / 'samples/tracks'
    with tempfile.TemporaryDirectory(dir=HOME / 'runs') as tmp:
        tmp = Path(tmp)
        # Only the inputs of a file change, not its header, and the file is valid.
        again = rkg.replace_inputs(original, frames)
        assert decode_rkg_bytes(again)[3][:len(frames)] == frames and again[:12] == original[:12] and again[16:0x88] == original[16:0x88]
        assert int.from_bytes(again[-4:], 'big') == zlib.crc32(again[:-4])

        # B let go in the middle of drifts, while the drift stays: gives the same run with B held.
        held = [i for i in range(rkg.GO_FRAME + 300, 3000) if all(f[0] & 11 == 11 for f in frames[i - 2:i + 3])][::40][:5]
        def let_go(line):
            for i in held:
                line[i][0] &= ~2
        bad = dirty(ghost, let_go)
        assert len(illegal_frames(decode_rkg_bytes(bad, check=False)[3])) == len(held) == 5
        r = cleanup.repair(bad, tmp / 'a.rkg', 4)
        assert r['frames'] == 5 and r['held'] + r['dropped'] == 5, r
        assert same(play(bad, True), play((tmp / 'a.rkg').read_bytes()))
        try:
            cleanup.repair(original, tmp / 'b.rkg', 2)
            raise AssertionError('nothing to repair')
        except ValueError as exc:
            assert 'no illegal' in str(exc)

        # A real one from an old search.
        real = next(p for p in sorted((tracks / 'luigi-circuit/runs/beam').glob('*.rkg')) if illegal_frames(decode_rkg_bytes(p.read_bytes(), check=False)[3]))
        cleanup.repair(real.read_bytes(), tmp / 'real.rkg', 4)
        assert same(play(real.read_bytes(), True), play((tmp / 'real.rkg').read_bytes())), real

        # A hop without the gas is another run with A held and with no hop, so this one cannot be repaired.
        def drift_only(line):
            i = next(i for i in range(rkg.GO_FRAME + 200, 3000) if all(f[0] == 1 for f in frames[i - 20:i + 20]))
            for j in range(i, i + 12):
                line[j][0] = 8
        needs = dirty(ghost, drift_only)
        end = play(needs, True)[-1]
        if end[0] >= 4:                                       # the header must hold the time of this run
            keep, rkg._legal_buttons = rkg._legal_buttons, lambda b: b & 15
            c, k, v, f = decode_rkg_bytes(needs, check=False)
            needs = encode_rkg(c, k, v, f, int(end[1]))
            rkg._legal_buttons = keep
        (tmp / 'needs.rkg').write_bytes(needs)
        try:
            cleanup.repair(needs, tmp / 'no.rkg', 4)
            raise AssertionError('repaired')
        except cleanup.Unchanged as exc:
            shown = [int(n) for n in re.findall(r'\d+', str(exc).split('(frame')[1].split(')')[0])]
            assert shown[0] in illegal_frames(decode_rkg_bytes(needs, check=False)[3]), exc         # both count from the start of the countdown
            assert 'the run depends on' in str(exc) and not (tmp / 'no.rkg').exists(), exc

        # Simplify: put useless inputs in, and they must all go.
        def noise(line):
            for i in range(rkg.GO_FRAME - 100, rkg.GO_FRAME - 60, 7):
                line[i][1] = 3                                # D-pad left on the ground
            for i in range(rkg.GO_FRAME + 5, rkg.GO_FRAME + 60, 9):
                line[i][3] = 1 / 7
        noisy = dirty(ghost, noise)
        base = play(original)
        assert same(play(noisy), base)
        for data, name in ((original, 'c.rkg'), (noisy, 'd.rkg')):
            r = cleanup.simplify(data, tmp / name, 4)
            assert r['switches'][1] < r['switches'][0] and r['frames'], r
            assert same(play((tmp / name).read_bytes()), base) and parse_rkg((tmp / name).read_bytes()) == dict(parse_rkg(original), compressed=False)
        assert (tmp / 'c.rkg').read_bytes() == (tmp / 'd.rkg').read_bytes()
        r2 = cleanup.simplify((tmp / 'c.rkg').read_bytes(), tmp / 'e.rkg', 4)
        assert r2['switches'][1] <= r2['switches'][0] and r2['frames'] < 20, r2          # hardly anything is left to do
        flap = tracks / 'koopa-cape/ultra_flap/ghosts/KC_ultra_lap_counts_3m21s15.rkg'      # stops after its lap
        r3 = cleanup.simplify(flap.read_bytes(), tmp / 'f.rkg')
        assert not r3['finished'] and r3['gas'] and same(play(flap.read_bytes()), play((tmp / 'f.rkg').read_bytes())), r3
        print('simplified', r, r3, flush=True)

        # Letting go of B in the middle of a hop and braking for nothing both go. What is left switches less often.
        state = cleanup.Ghost(original, 2)
        with state as g:
            hop = np.append((cleanup.flags(g.ref) & cleanup.HOP) > 0, np.zeros(len(g.line) - g.end, bool))
            line, runs = g.line.copy(), []
            for i in np.flatnonzero(hop[1:-3] & hop[2:-2] & hop[3:-1]) + 2:
                if (line[i - 1:i + 2, 0] & 11 == 11).all():
                    runs.append((i, 1))                       # B and the drift let go for one frame
            for i in range(rkg.GO_FRAME + 200, g.end - 50, 25):
                if not hop[i - 5:i + 8].any() and (line[i - 5:i + 8, 0] == 1).all():
                    runs.append((i, 3))                       # A and B without a drift
            quiet = []
            for i, value in runs:
                other = line[:g.end].copy()
                other[i, 0] = value
                quiet.append((i, value, g.whole([np.vstack([other, line[g.end:]])])[0]))
        hops, brakes = ([i for i, v, ok in quiet if ok and v == value][:3] for value in (1, 3))
        assert hops and brakes, quiet
        def fiddle(line):
            for i in hops:
                line[i][0] = 1
            for i in brakes:
                line[i][0] = 3
        fiddly = dirty(ghost, fiddle)
        r4 = cleanup.simplify(fiddly, tmp / 'g.rkg', 4)
        assert r4['hold'] == len(hops) and r4['brake'] == len(brakes) and same(play((tmp / 'g.rkg').read_bytes()), base), (r4, hops, brakes)
        assert (tmp / 'g.rkg').read_bytes() == (tmp / 'c.rkg').read_bytes() and 'B held through hops' in cleanup.told('simplify', r4)

        # B is held until the hop ends, although that only moves the release. This ghost lets go early in several hops.
        early = (HOME / 'suite-inputs/rr-rta-1-24-751.rkg').read_bytes()
        def releases(data):
            """How often B is let go within a hop, and how many of those would not change the run if it were held."""
            with cleanup.Ghost(data, 2) as g:
                hop, line = (cleanup.flags(g.ref) & cleanup.HOP) > 0, g.line
                rows = [i for i in range(rkg.GO_FRAME + 1, min(g.end, g.count)) if hop[i - 1] and hop[i] and line[i - 1, 0] & 2 and not line[i, 0] & 2]
                tries = []
                for i in rows:
                    tries.append(line.copy())
                    tries[-1][i, 0] = 11
                return len(rows), sum(g.whole(tries)) if tries else 0
        r5 = cleanup.simplify(early, tmp / 'h.rkg', 4)
        assert releases(early)[1] >= 4 and r5['hold'] and releases((tmp / 'h.rkg').read_bytes())[1] == 0, r5
        assert same(play((tmp / 'h.rkg').read_bytes()), play(early))

        # The command line never writes over a file.
        cmd = [sys.executable, '-B', str(HOME / 'teresa/teresa_search.py')]
        p = subprocess.run([*cmd, 'simplify', str(ghost), '--out', str(tmp / 'c.rkg')], capture_output=True, text=True)
        assert p.returncode and 'already exists' in p.stderr, p
        (tmp / 'bad.rkg').write_bytes(bad)
        p = subprocess.run([*cmd, 'repair', str(tmp / 'bad.rkg')], capture_output=True, text=True)
        assert not p.returncode and 'Illegal inputs replaced on 5 frames' in p.stdout and (tmp / 'bad-repaired.rkg').is_file(), p
        app(tmp, ghost, tmp / 'needs.rkg', bad)
    assert ghost.read_bytes() == original
    print('PASSED')


def app(tmp, ghost, needs, bad):
    ui.RUNS = tmp / 'runs'
    ui.RUNS.mkdir()
    root = tk.Tk()
    root.geometry('1060x790+2200+40')
    a = ui.Desktop(root)
    errors, infos, crash = [], [], []
    ui.mb.showerror = lambda title, text: errors.append(text)
    ui.mb.showinfo = lambda title, text: infos.append(text)
    root.report_callback_exception = lambda *info: crash.append(repr(info[1]))

    def wait(done, sec=40):
        end = time.monotonic() + sec
        while not done():
            assert time.monotonic() < end and not crash, (crash, errors, infos, a.note.cget('text'))
            root.update()
            time.sleep(.03)
    try:
        # Repaired when loaded, with an info message, and the search runs from the copy.
        src = tmp / 'bad.rkg'
        a.load([src])
        assert a.cleaner and str(a.start.cget('state')) == str(a.simple.cget('state')) == 'disabled'
        wait(lambda: a.timeline.data)
        assert len(infos) == 1 and 'Your file is unchanged' in infos[0] and not errors and src.read_bytes() == bad
        assert a.source.parent.name == 'repaired' and not illegal_frames(decode_rkg(a.source)[3])
        a.set_goal('Ending')
        for key, value in (('workers', '4'), ('pop', '512'), ('seconds', '4s')):
            a.values[key].set(value)
        a.start.invoke()
        wait(lambda: a.proc is None)
        assert a.history and not errors, (a.history, errors)
        # Simplify the selected line of that run.
        saved = tmp / 'simple.rkg'
        names = []
        ui.fd.asksaveasfilename = lambda **kw: names.append(kw['initialfile']) or str(saved)
        a.simple.invoke()
        wait(lambda: a.cleaner is None)
        assert saved.is_file() and 'the run is the same' in infos[1] and names[0].endswith('-simple.rkg'), (infos, errors)
        assert same(play(saved.read_bytes()), play((a.folder / a.history[-1]['file']).read_bytes()))
        # The second time the copy is there already.
        a.load([src])
        assert not a.cleaner and a.source.parent.name == 'repaired' and len(infos) == 2 and 'repaired copy' in a.note.cget('text')
        # Loading another ghost ends a simplify that is still busy.
        a.load([ghost])
        wait(lambda: a.timeline.data)
        a.simple.invoke()
        assert a.cleaner
        a.load([ghost])
        assert a.cleaner is None and a.simple_folder is None
        # In a list, only the chosen one is repaired. One that needs its illegal inputs cannot be used.
        a.load([ghost, needs])
        assert not a.cleaner and len(a.files) == 2
        a.library.current(1)
        a.choose()
        wait(lambda: a.cleaner is None)
        assert len(errors) == 1 and str(a.start.cget('state')) == 'disabled', (errors, infos)
        a.library.current(0)
        a.choose()
        wait(lambda: a.timeline.data)
        assert str(a.start.cget('state')) == 'normal' and len(errors) == 1
        print('app:', infos[0].splitlines()[0], '|', errors[0])
    finally:
        if a.proc:
            a.send('stop')
            a.proc.wait(timeout=15)
        a.proc = None
        if not a.destroyed:
            a.close()


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else 'D:/Kinoko'))
