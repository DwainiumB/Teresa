"""Section search in the desktop app: goals, fields, timeline, live gains, pause, stop, resume, export, saved runs, errors.  (about 30 s)"""
import paths  # finds the app
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk

import desktop as ui
from refine import verify


def main(root_folder):
    source = next((root_folder / 'samples/tracks/warios-gold-mine/ghosts').rglob('*104.983s_057f981.rkg'))
    with tempfile.TemporaryDirectory(dir=ui.RUNS) as tmp:
        ui.RUNS = Path(tmp)
        root = tk.Tk()
        root.geometry('1060x790+2200+40')
        app = ui.Desktop(root)
        errors = []
        ui.mb.showerror = lambda title, msg: errors.append(str(msg))
        root.report_callback_exception = lambda *info: errors.append(str(info))

        def wait(condition, sec=25, expect=False):
            start = time.monotonic()
            while time.monotonic() - start < sec:
                root.update()
                assert expect or not errors, errors
                if condition():
                    return
                time.sleep(.03)
            raise AssertionError((app.badge.cget('text'), app.note.cget('text'), app.metrics))

        def shown():
            root.update()
            return {k for k in app.inputs if app.inputs[k].winfo_ismapped()}

        def mouse(*rows):
            c, t = app.timeline.canvas, app.timeline
            c.event_generate('<Button-1>', x=round(t.x(rows[0])), y=60)
            c.event_generate('<B1-Motion>', x=round(t.x(rows[-1])), y=60, state=256)
            c.event_generate('<ButtonRelease-1>', x=round(t.x(rows[-1])), y=60)
            root.update()

        def near(key, row):
            return abs(int(app.values[key].get()) - row) <= 8     # a pixel is several rows
        try:
            app.load([source])
            root.geometry('1040x600+2200+40')
            app.load([source, ui.HOME / 'tests/start-68706.rkg'])   # with the ghost list, the tightest case
            assert len(app.files) == 2
            for name, (_, own, extra) in ui.GOALS.items():
                app.menus['Search'].invoke(name)
                assert app.goal() == name and shown() == {'seconds', *own}, (name, shown())
                app.toggle_more.invoke()
                assert shown() == {'seconds', 'workers', 'seed', *own, *extra}, (name, shown())
                for key in shown():                           # nothing is cut off at the smallest window size
                    w = app.inputs[key]
                    assert w.winfo_height() >= w.winfo_reqheight() and w.winfo_width() >= w.winfo_reqwidth(), (name, key)
                    assert w.winfo_rootx() + w.winfo_width() <= app.root.winfo_rootx() + app.root.winfo_width(), (name, key)
                    assert w.winfo_rooty() + w.winfo_height() <= app.timeline.canvas.winfo_rooty(), (name, key)
                assert app.export.winfo_rooty() + app.export.winfo_height() <= app.badge.winfo_rooty() and app.timeline.canvas.winfo_height() > 100
                app.toggle_more.invoke()
            # The timeline fills in the rows.
            app.load([source])
            app.set_goal('Ending')                            # the race time counts again, not a lap
            assert not app.library.winfo_ismapped()
            assert not app.can_pick() or app.timeline.data is None
            wait(lambda: app.timeline.data)
            data = app.timeline.data
            assert not app.history and ' ms to 1:44.982' in app.stats['best'].cget('text'), app.stats['best'].cget('text')
            assert data['go'] == 240 and data['finish'] == 6533 and data['laps'] == [2340, 4469] and data['items'] == [329, 5894, 6456], data['items']
            assert len(data['speed']) == len(data['quality']) == 6293
            app.menus['Search'].invoke('Section')
            mouse(5472, 5250)                                 # backwards works too
            assert near('from_row', 5250) and near('to_row', 5472)
            mouse(6340, 6532)                                 # up to the edge means the finish
            assert app.region(6533)[1] == 6533 and '--to' not in app.section_command() and '--repeat' in app.section_command()
            app.values['to_row'].set('6533')
            assert app.region(6533)[1] == 6533 and 'the finish' in app.timeline_text.cget('text')
            app.values['to_row'].set('6533')
            app.values['from_row'].set('6340')
            app.values['focus'].set('')
            app.values['seconds'].set('3s')
            app.values['workers'].set('10')
            app.start.invoke()
            wait(lambda: app.proc is None)
            folder = app.folder
            app.open_run(folder)
            assert app.region(6533) and near('from_row', 6340)
            assert app.goal() == 'Ending' and near('last_rows', 193), app.values['last_rows'].get()
            app.load([source])
            wait(lambda: app.timeline.data)
            app.menus['Search'].invoke('Walk back')
            mouse(5250)
            assert near('walk_row', 5250)
            app.menus['Search'].invoke('Ending')
            mouse(6340)
            assert near('last_rows', 193)
            app.menus['Search'].invoke('Whole race')
            mouse(3240)
            assert near('last_rows', 193) and near('walk_row', 5250)
            app.values['last_rows'].set('130')
            for text, seconds in (('0', 0), ('', 0), ('10', 600), ('1.5m', 90), ('90s', 90), ('2H', 7200)):
                assert ui.parse_time(text) == seconds, text
            # Bad input is explained, nothing starts.
            for a, b, focus in (('', '600', ''), ('100', '600', ''), ('700', '600', ''), ('600', '800', 'x'), ('600', '800', '510-550'), ('600', '800', '')):
                app.values['strategy'].set('Section')
                for k, v in (('from_row', a), ('to_row', b), ('focus', focus)):
                    app.values[k].set(v)
                app.values['seconds'].set('soon' if (a, focus) == ('600', '') else '0')
                app.start.invoke()
                assert app.proc is None and errors, (a, b, focus)
                errors.clear()
            app.values['seconds'].set('0')
            app.values['workers'].set('10')
            # Ending: gains show up live, pause freezes, stop keeps everything.
            app.values['strategy'].set('Ending')
            app.values['pop'].set('1024')
            app.values['minutes'].set('0.1')                  # several searches in a row
            app.start.invoke()
            wait(lambda: len(app.history) > 1 and app.metrics.get('stages', 0) > 1)
            app.pause.invoke()
            wait(lambda: app.metrics.get('paused'))
            t, frames = app.metrics['seconds'], app.metrics['frames']
            for _ in range(20):
                root.update()
                time.sleep(.05)
            assert abs(app.metrics['seconds'] - t) < .02 and frames == app.metrics['frames']
            app.pause.invoke()
            wait(lambda: not app.metrics['paused'] and app.metrics['frames'] > frames)
            app.stop.invoke()
            wait(lambda: app.proc is None)
            folder, best, count = app.folder, app.history[-1], len(app.history)
            verify(next(folder.glob('*-best.rkg')), best['ms'], best['exact_ms'])
            # Resume from disk with the saved settings and a time limit.
            app.load([source])
            app.values['strategy'].set('Adaptive')
            app.menus['File'].invoke('Saved runs…')
            root.update()
            table = app.runs_window.table
            assert len(table.get_children()) == 2 and 'Ending' in table.item(table.get_children()[0], 'values')
            app.runs_window.go.invoke()
            assert app.folder == folder and app.start.cget('text') == 'Continue run'
            assert app.locked and app.values['strategy'].get() == 'Ending' and app.values['last_rows'].get() == '130'
            ui.fd.asksaveasfilename = lambda **kw: str(Path(tmp) / 'export.rkg')
            app.export.invoke()
            verify(Path(tmp) / 'export.rkg', best['ms'], best['exact_ms'])
            app.values['seconds'].set('3s')
            app.start.invoke()
            wait(lambda: app.proc is None)
            assert app.metrics['frames'] > frames and app.metrics['seconds'] > t + 2.9 and len(app.history) >= count
            assert app.history[-1]['exact_ms'] <= best['exact_ms']
            verify(next(folder.glob('*-best.rkg')), app.history[-1]['ms'], app.history[-1]['exact_ms'])
            # A new run from the best ghost is free to use another goal; the section ends by itself and says what happened.
            app.again.invoke()
            assert app.source == (folder / app.source.name).resolve() and app.source.name != 'input.rkg' and not app.locked
            app.values['strategy'].set('Section + carry')
            for k, v in (('from_row', '5940'), ('to_row', '6020'), ('focus', ''), ('minutes', '0.05'), ('seconds', '0')):
                app.values[k].set(v)
            app.start.invoke()
            wait(lambda: app.proc is None, 40)
            assert 'Finished' in app.badge.cget('text') and 'lead' in app.note.cget('text'), app.note.cget('text')
            # Section goes on until stopped. Its attempts are lines of the table and can be exported.
            app.load([source])
            app.set_goal('Section')
            wait(lambda: app.timeline.data)
            for k, v in (('from_row', '5940'), ('to_row', '6020'), ('max_off', '30'), ('max_angle', '5')):
                app.values[k].set(v)
            cmd = app.section_command()
            assert '--repeat' in cmd and '--carry' not in cmd and cmd[cmd.index('--max-off') + 1] == '30.0' and cmd[cmd.index('--max-angle') + 1] == '5.0'
            app.start.invoke()
            wait(lambda: app.parts and app.metrics.get('stages', 0) > 2)
            assert app.proc                                   # past the 0.05 minutes of one search
            app.stop.invoke()
            wait(lambda: app.proc is None)
            last = f'part{len(app.parts) - 1}'
            assert app.table.exists(last) and 'Section to' in app.table.item(last, 'values')[1] and 'attempt' in app.note.cget('text')
            app.table.selection_set(last)
            src, r = app.selected()
            assert src.is_file() and 'section-' in app.export_name(src, r)
            app.export.invoke()
            assert (Path(tmp) / 'export.rkg').read_bytes() == src.read_bytes()
            # After Stop everything can be changed. The next section goes on from the last attempt, and the ghost stays loaded.
            folder, box = app.folder, app.values['begin']
            assert app.start.cget('text') == 'Continue run' and box.get().startswith('Section to') and app.begin.winfo_ismapped()
            assert str(app.inputs['from_row'].cget('state')) == 'normal' and str(app.goal_box.cget('state')) == 'readonly' and app.can_pick()
            w = app.begin_box
            assert w.winfo_width() >= w.winfo_reqwidth() and app.ghost_info.winfo_width() >= app.ghost_info.winfo_reqwidth()
            app.table.selection_set('0')
            app.start_here()
            assert box.get() == ui.LOADED and app.start.cget('text') == 'Start' and '--line' not in app.section_command()
            app.table.selection_set(last)
            app.start_here()
            assert app.start.cget('text') == 'Continue run'
            attempt, first = src, app.parts[-1]
            app.values['from_row'].set(str(first['frame']))
            app.values['to_row'].set(str(first['frame'] + 80))
            cmd = app.section_command()
            assert app.start.cget('text') == 'Start' and cmd[cmd.index('--line') + 1] == str(attempt), cmd
            app.start.invoke()
            assert not app.parts and app.folder != folder and app.source == source.resolve()
            wait(lambda: app.parts, 40)
            app.stop.invoke()
            wait(lambda: app.proc is None)
            assert app.parts[-1]['frame'] > first['frame'] and len(app.starts) >= 2 and app.source == source.resolve()
            assert (app.folder / 'base.rkg').read_bytes() == attempt.read_bytes() and (app.folder / 'input.rkg').read_bytes() == source.read_bytes()
            second, chained = app.folder, app.folder / app.parts[-1]['file']
            app.load([source])
            assert not app.starts and box.get() == ui.LOADED
            app.open_run(second)
            assert box.get() == 'The start of this run' and app.start.cget('text') == 'Continue run'
            # An attempt that does not finish can be loaded too, and searched up to the end of its inputs.
            if app.parts[-1]['ms'] is None:
                app.load([chained])
                wait(lambda: app.timeline.data)
                assert app.goal() == 'Section' and not app.timeline.data['finished'] and app.timeline.data['finish'] > 6500, app.timeline.data['finish']
                assert app.stats['best'].cget('text') == 'Does not finish yet' and 'the finish' not in app.region_text()
                app.values['from_row'].set(str(first['frame'] + 100))
                app.values['to_row'].set(str(first['frame'] + 200))
                app.start.invoke()
                wait(lambda: app.metrics.get('sections', 0) > 2)
                app.stop.invoke()
                wait(lambda: app.proc is None)
                assert app.table.item('0', 'values')[2] == 'No finish'
                print('unfinished ghost searched')
            app.load([source])
            app.open_run(folder)
            assert app.goal() == 'Section' and app.values['max_off'].get() == '30.0' and app.table.exists(last), app.goal()
            app.values['max_off'].set('')
            app.values['max_angle'].set('')
            # A row outside the race is reported by the search itself.
            app.load([source])
            app.values['strategy'].set('Walk back')
            app.values['walk_row'].set('9000')
            app.start.invoke()
            wait(lambda: app.proc is None, expect=True)
            assert errors and 'Frames must be between 250 and 6523' in errors[0], errors
            errors.clear()
            print('PASSED', len(app.history), best)
        finally:
            if app.proc:
                app.send('stop')
                app.proc.wait(timeout=15)
            app.proc = None
            if not app.destroyed:
                app.close()


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else 'D:/Kinoko'))
