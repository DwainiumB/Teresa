"""Fastest lap: the game's lap times, a search that begins before the lap, and an unfinished flap in the app.  (about 30 s)"""
import paths  # the app is one folder up
from pathlib import Path
import math
import random
import sys
import tempfile
import time
import tkinter as tk

import numpy as np

import desktop as ui
import section_search as S
from rkg import parse_rkg


def scoring(ghost):
    """The header holds the game's own lap times. Batches must score like a replay from frame 0."""
    for lap, want in enumerate((35024, 35519, 34440), 1):
        race = S.Race(ghost, 6, 1024, lap=lap)
        try:
            assert math.ceil(race.exact) == want, (lap, race.exact)
            end = race.finish - S.GO
            for first in [end - 130] + ([race.start_row - S.GO - 40] if lap > 1 else []):
                goal, A = S.Lap(race, [.3], .4, S.GO + first), S.GO + first
                assert goal.moves == (first != end - 130)
                F, N = goal.end - A + 1, 192 if goal.moves else 400
                X = np.repeat(race.inputs[None, A:goal.end + 1], N, 0).copy()
                w = 30 if goal.moves else F
                mutate = S.Mutator(random.Random(4), w, [], None, None)
                for x in X[1:]:
                    x[:w] = mutate(x[:w].copy())
                race.play(race.inputs, A, dest=0)
                race.eng.inputs[:N * F] = S.to_raw(X).reshape(-1, 4)
                j = race.eng.jobs(N)
                j['dest'], j['frames'], j['probe'] = -1, F, 2
                j['in_ofs'] = j['row_ofs'] = np.arange(N) * F
                race.eng.run(N, batch=8)
                rows = race.eng.rows[:N * F].reshape(N, F, -1)[:, -min(goal.tail, F):].copy()
                cost, t = goal.cost(rows), goal.estimate(rows)[0]
                ok = cost < S.BAD
                assert cost[0] == race.exact and np.abs(t - cost)[ok].max() < 1.1
                if goal.moves:
                    exact = S.lap_starts(rows[:, :-goal.LAST], lap, race.eng.finish_line)[0]
                    assert len(set(exact[np.isfinite(exact)])) > 5      # the edits do reach the start of the lap
                for q in np.flatnonzero(ok)[:6]:
                    assert race.result(np.concatenate([race.inputs[:A], X[q]]))[0] == cost[q]
        finally:
            race.eng.close()


def app(flap):
    with tempfile.TemporaryDirectory(dir=ui.RUNS) as tmp:
        ui.RUNS = Path(tmp)
        root = tk.Tk()
        root.geometry('1060x790+2200+40')
        a, errors = ui.Desktop(root), []
        ui.mb.showerror = lambda title, msg: errors.append(str(msg))
        root.report_callback_exception = lambda *info: errors.append(str(info))

        def wait(done, sec=25):
            end = time.monotonic() + sec
            while not done():
                assert time.monotonic() < end and not errors, (errors, a.note.cget('text'))
                root.update()
                time.sleep(.03)
        try:
            a.load([flap])
            wait(lambda: a.timeline.data)
            assert a.goal() == 'Fastest lap' and 'does not finish' in a.note.cget('text')
            assert 'Lap 2, 0:04.819' in a.region_text() and 'Best lap 0:04.819' in a.stats['best'].cget('text'), a.region_text()
            a.values['lap'].set('Lap 1')
            assert 'Lap 1, 3:16.364' in a.region_text()
            a.values['lap'].set('Lap 3')
            a.start.invoke()
            assert a.proc is None and 'does not complete' in errors.pop()
            a.values['lap'].set('Fastest')
            for goal in ('Ending', 'Whole race'):             # these need a finished race
                a.set_goal(goal)
                a.start.invoke()
                assert a.proc is None and 'Choose Fastest lap' in errors.pop()
            a.set_goal('Fastest lap')
            for key, value in (('lap_rows', '120'), ('workers', '8'), ('pop', '1024'), ('seconds', '6s')):
                a.values[key].set(value)
            a.start.invoke()
            wait(lambda: a.proc is None)
            best, folder = a.history[-1], a.folder
            assert best['exact_ms'] < a.history[0]['exact_ms'] and a.history[0]['ms'] == 4819, a.history
            head = parse_rkg((folder / best['file']).read_bytes())
            assert head['lapTimesMs'] == [196364, best['ms'], 99 * 60000 + 59999] and head['timeMs'] == 271097, head
            assert 'flap-0m04s8' in a.export_name(folder / best['file'], best)
            a.load([flap])                                    # a saved run goes on with the same lap
            a.open_run(folder)
            assert a.goal() == 'Fastest lap' and a.values['lap'].get() == 'Lap 2' and a.values['lap_rows'].get() == '120'
            a.values['seconds'].set('2s')
            a.start.invoke()
            wait(lambda: a.proc is None)
            assert a.history[-1]['exact_ms'] <= best['exact_ms']
            return best
        finally:
            if a.proc:
                a.send('stop')
                a.proc.wait(timeout=15)
            a.proc = None
            if not a.destroyed:
                a.close()


def main(root):
    tracks = root / 'samples/tracks'
    scoring(next((tracks / 'warios-gold-mine/ghosts').rglob('*104.983s_057f981.rkg')))
    print('PASSED', app(tracks / 'koopa-cape/ultra_flap/ghosts/KC_ultra_lap_counts_3m21s15.rkg'))


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else 'D:/Kinoko'))
