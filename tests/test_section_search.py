"""Section search checks on the WGM ghost: python tests/test_section_search.py [KINOKO_FOLDER]  (about 20 s)"""
import paths  # finds the app
import json
import math
from pathlib import Path
import random
import sys
import tempfile

import numpy as np

import section_search as S
from rkg import decode_rkg, parse_rkg


def with_progress(race):
    """The ghost's rows as a section search sees them."""
    rows = race.ref.copy()
    rows[:, S.PROGRESS] = race.progress
    return rows


def checkpoints():
    """Rainbow Road with a shortcut: laps 1 and 2 only count because the kart touches a far checkpoint on frames 893 and 1827."""
    ghost = Path(__file__).parents[1] / 'suite-inputs/rr-rta-1-24-751.rkg'
    race = S.Race(ghost, 2, 64)
    try:
        rows = with_progress(race)
        assert np.array_equal(race.play(race.inputs, probe=3), rows, equal_nan=True) or np.array_equal(race.play(race.inputs, probe=3)[:, :19], rows[:, :19])
        for row in range(60, race.finish - S.GO - 40):        # the ghost itself counts wherever a section may end
            assert race.on_course(rows[None, :S.GO + row + 12], np.array([S.GO + row]), S.GO + row)[0], row + S.FRAME
        row = 1010 - S.FRAME                                  # after the shortcut
        missed, no_key = rows.copy(), rows.copy()
        missed[S.GO + 893 - S.FRAME - 5:, S.COMPLETION] = rows[S.GO + 893 - S.FRAME - 5, S.COMPLETION]       # same place, far checkpoint never touched
        no_key[:, S.PROGRESS] -= 1                            # same area, one key checkpoint short
        goals = [S.Gate(race, row, tight, after, 100, 0) for tight in (True, False) for after in (0, 30)] + [S.Early(race, row, 0)]
        for g in goals:
            part = slice(g.end + 1 - g.tail, g.end + 1)
            assert g.cost(rows[None, part])[0] < S.BAD and all(g.cost(bad[None, part])[0] >= S.BAD for bad in (missed, no_key)), g
        assert race.keeps_checkpoints(rows, row) and not race.keeps_checkpoints(missed, row) and not race.keeps_checkpoints(no_key, row)
    finally:
        race.eng.close()


def main(root):
    checkpoints()
    ghost = next((root / 'samples/tracks/warios-gold-mine/ghosts').rglob('*104.983s_057f981.rkg'))
    race = S.Race(ghost, 8, 1024)
    try:
        goal = S.Finish(race, [.3], .4)
        assert race.last_cp == 44 and race.finish - S.GO == 6293
        # The ghost scores exactly itself, on every kind of goal.
        rows = race.ref[None, :goal.end + 1]
        assert goal.cost(rows[:, -45:])[0] == race.exact
        for tight in (True, False):
            g = S.Gate(race, 5650, tight, 30, 100, 0)
            assert abs(g.cost(with_progress(race)[None, g.end + 1 - g.tail:g.end + 1])[0] - g.base) < 1e-6
        # The limits: the ghost itself always counts, a run just outside does not, one inside pays nothing for it.
        g = S.Gate(race, 5650, True, 0, 100, 0, max_off=10, max_angle=2)
        rows = with_progress(race)[None, g.end + 1 - g.tail:g.end + 1]
        assert abs(g.cost(rows)[0] - g.base) < 1e-6
        for up, counts in ((9, True), (11, False)):
            high = rows.copy()
            high[..., S.PYI] += up
            assert (g.cost(high)[0] < S.BAD) == counts and (not counts or abs(g.cost(high)[0] - g.base) < 1e-6)
        assert S.Gate(race, 5650, True, 0, 100, 0).cost(rows + np.where(np.arange(rows.shape[-1]) == S.PYI, 9, 0))[0] > g.base + 2
        # A copy of the ghost's state from n rows later is a perfect n-frame lead.
        early = S.Early(race, 5600, 2)
        fake = with_progress(race)[None, early.end + 1 - early.tail + 2:early.end + 3]
        assert abs(early.base - early.cost(fake)[0] - 2 * S.P) < 1e-6
        # Edits stay legal, stay in their window, and leave locked items alone.
        rng, A = random.Random(3), S.GO + 6165
        base = race.inputs[A:goal.end + 1]
        items = base[:, 0] & 4
        m = S.Mutator(rng, len(base), [40], [20, 50], items)
        for _ in range(3000):
            g = m(base.copy())
            assert abs(g[:, 2:]).max() <= 7 and 0 <= g[:, 1].min() and g[:, 1].max() <= 4 and ((g[:, 0] & 4) == items).all()
            g = S.Mutator(rng, len(base), [], None, None)(base.copy(), (30, 60))
            assert np.array_equal(g[:30], base[:30]) and np.array_equal(g[60:], base[60:])
        # Soft score: equal to the real score for runs that count, near the real time for all of them, WGM corner rule.
        N, F = 1000, len(base)
        X = np.repeat(base[None], N, 0).copy()
        m = S.Mutator(rng, F, [], None, None)
        for g in X[1:]:
            m(g)
        race.play(race.inputs, A, dest=0)
        race.eng.inputs[:N * F] = S.to_raw(X).reshape(-1, 4)
        j = race.eng.jobs(N)
        j['dest'], j['frames'] = -1, F
        j['in_ofs'] = j['row_ofs'] = np.arange(N) * F
        race.eng.run(N, batch=16)
        rows = race.eng.rows[:N * F].reshape(N, F, -1)[:, -45:].copy()
        cost = goal.cost(rows)
        soft = goal.soft_cost(rows, cost, .3)
        ok = cost < S.BAD
        assert 50 < ok.sum() < N and np.array_equal(cost[ok], soft[ok])
        t, miss, low, lost = goal.estimate(rows)
        assert np.abs(t - cost)[ok].max() < .5 and not miss[ok].any() and not lost[ok].any()
        # Batch replays equal a run from frame 0.
        k = int(np.where(ok, cost, np.inf)[1:].argmin()) + 1
        assert race.result(np.concatenate([race.inputs[:A], X[k]]))[0] == cost[k]
    finally:
        race.eng.close()

    with tempfile.TemporaryDirectory() as folder:
        def trial(name, *extra):
            out = Path(folder) / name
            assert S.main([str(ghost), '--pop', '512', '--islands', '4', '--minutes', '.1', '--out', str(out), *extra]) == 0
            return out
        out = trial('finish', '--last', '125')
        assert parse_rkg(next(out.glob('*-best.rkg')).read_bytes())['timeMs'] <= 104983
        # Section attempts are ghosts: the lead in the name is really there, and the old inputs follow it.
        def attempts(out):
            state = json.loads((out / 'checkpoint.json').read_text())
            assert state['parts'] and not list(out.glob('*.npy'))
            race = S.Race(ghost, 2, 64)
            try:
                for p in state['parts']:
                    assert parse_rkg((out / p['file']).read_bytes())['timeMs'] == (p['ms'] or 104983) and (p['ms'] is None) == ('no-finish' in p['file'])
                    frames = decode_rkg(str(out / p['file']))[3]
                    line = np.array([[b, t, round(x * 7), round(y * 7)] for b, t, x, y in frames], np.int32)
                    k = S.GO + p['frame'] - S.FRAME + 1
                    if p['ms'] is None:
                        assert np.array_equal(line[k:len(race.inputs) - 40], race.inputs[k:len(line)][:len(race.inputs) - 40 - k])
                    assert abs(race.lead(race.play(line), p['frame'] - S.FRAME)[0] - p['lead']) < 1e-3, p
                    if p['ms']:
                        assert abs(math.ceil(race.result(np.concatenate([line, race.inputs[-40:] * 0]))[0]) - p['ms']) == 0
            finally:
                race.eng.close()
            return state
        out = trial('gate', '--from', '5940', '--to', '6020')
        attempts(out)
        # Until stopped: several searches, never back to a worse attempt, and a resumed run goes on from the last one.
        out = trial('on', '--from', '5940', '--to', '6020', '--repeat', '--minutes', '.05', '--seconds', '9')
        state = attempts(out)
        assert state['strategy'] == 'section' and state['planner']['count']['section'] > 1
        n = len(state['parts'])
        right = state['history'][0]['exact_ms']
        assert state.pop('clock') == 2                        # as saved before long milliseconds were timed right
        state['history'][0]['exact_ms'] -= .25
        (out / 'checkpoint.json').write_text(json.dumps(state))
        assert S.main(['--resume', str(out), '--seconds', '4']) == 0
        assert json.loads((out / 'checkpoint.json').read_text())['history'][0]['exact_ms'] == right
        assert len(attempts(out)['parts']) >= n and 'could not be read' not in (out / 'search.log').read_text()
        # On from that attempt: its inputs come first, and the lead is still the one over the ghost.
        part = attempts(out)['parts'][-1]
        first, row = decode_rkg(str(out / part['file']))[3], part['frame']
        out2 = trial('next', '--line', str(out / part['file']), '--from', str(row), '--to', str(row + 60), '--repeat', '--seconds', '8')
        state = attempts(out2)
        assert state['base'] == 'base.rkg' and (out2 / 'base.rkg').read_bytes() == (out / part['file']).read_bytes()
        assert decode_rkg(str(out2 / state['parts'][-1]['file']))[3][:S.GO + row - S.FRAME] == first[:S.GO + row - S.FRAME]
        assert f"{part['lead']:+.1f}"[:3] in (out2 / 'search.log').read_text().split('ahead of the ghost')[0]
        assert S.main(['--resume', str(out2), '--seconds', '3']) == 0 and (out2 / 'search.log').read_text().count('Going on from another run') == 2
        # Any frame of a run that does not finish can be searched, but not its ending.
        lines = decode_rkg(str(ghost))
        broken = Path(folder) / 'broken.rkg'
        broken.write_bytes(S.encode_rkg(*lines[:3], [f if i < S.GO + 5000 else (1, 0, 1., 0.) for i, f in enumerate(lines[3][:S.GO + 5600])], 104983))
        race = S.Race(broken, 2, 64, show=True)
        try:
            assert race.open and race.finish == S.GO + 5600 and S.overview(race)['finished'] is False and len(race.laps) == 2
        finally:
            race.eng.close()
        out3 = Path(folder) / 'open'
        assert S.main([str(broken), '--from', '4900', '--to', '5000', '--pop', '512', '--islands', '4', '--seconds', '3', '--repeat', '--out', str(out3)]) == 0
        assert json.loads((out3 / 'checkpoint.json').read_text())['history'][0]['no_finish']
        for args in (['--last', '130'], ['--from', '4900', '--to', '6200']):
            try:
                S.main([str(broken), *args, '--out', str(Path(folder) / 'never')])
                raise AssertionError(args)
            except ValueError as error:
                assert 'does not finish' in str(error) or 'inputs end' in str(error), error
    print('PASSED')


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else 'D:/Kinoko'))
