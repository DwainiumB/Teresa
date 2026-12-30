"""Changes to a ghost's inputs that leave the run exactly as it is.

    teresa-search repair GHOST.rkg [--out FILE]       replace illegal inputs with ones a controller can make
    teresa-search simplify GHOST.rkg [--out FILE]     take out inputs that do nothing

Every change is replayed in Kinoko and kept only if the kart does the same on every frame up to the finish: place, angle,
speed, boosts, drift, items and times. The saved file is replayed once more from the start. The ghost given is never changed;
the time, the lap times and the Mii in its header are copied. Not checked in Dolphin."""
import argparse
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

from cpu_beam import raw_block
from cpu_engine import COLS, CpuEngine, default_workers
from rkg import COUNTDOWN_START_FRAME as FIRST, GO_FRAME as GO, decode_rkg_bytes, illegal_frames, parse_rkg, replace_inputs
from section_search import BUTTONS, EXACT, GROUND, HOP, STAGE, TRICK, X, Y, Race, flags, to_raw

A, B, DRIFT = 1, 2, 8                                         # bits of the buttons column
STATE = [i for i, c in enumerate(COLS) if c not in ('hopStickX', 'flags')]
PRESSED = 3                                                   # the flags that only say that A or B is held
EVERY = 100                                                   # frames between snapshots
AFTER = 40                                                    # frames a change is watched in the first, quick test
TAIL = 60                                                     # frames watched after the last input of a ghost that does not finish


class Unchanged(ValueError):
    """No way was found to do this without changing the run."""


def switches(column):
    """How often an input changes."""
    return int((column[1:] != column[:-1]).sum())


class Ghost:
    """One ghost, how it runs, and tests of changes to it."""

    def __init__(self, data, workers=None, as_is=False):
        """as_is: race illegal inputs as they are, to see what the run does with them."""
        self.data, self.head = data, parse_rkg(data)
        if self.head['driftAuto'] or self.head['laps'] != 3 or not self.head['timeMs']:
            raise ValueError('Use a three-lap ghost driven with manual drift')
        *combo, frames = decode_rkg_bytes(data, check=not as_is)
        self.count = len(frames)
        line = np.array([[b, t, round(x * 7), round(y * 7)] for b, t, x, y in frames], np.int32)
        used = np.flatnonzero(line.any(1))
        if not len(used):
            raise ValueError('The ghost has no inputs')
        self.line = np.vstack([line, np.zeros((TAIL, 4), np.int32)])
        if not np.array_equal(to_raw(line), raw_block(frames)):
            raise ValueError("The ghost holds stick values outside the game's steps")
        self.eng = CpuEngine(*combo, workers=workers or default_workers(), frames_cap=max(600_000, 20 * len(self.line)), jobs_cap=20_000)
        self.eng.as_is = as_is
        try:
            self.ref = self.race([(-1, 0, self.line, -1)])[0]
            done = np.flatnonzero(self.ref[:, STAGE] >= 4)
            self.finished = bool(len(done))
            self.end = int(done[0]) + 1 if self.finished else int(used[-1]) + 1 + TAIL      # rows that must stay the same
            if self.finished and math.ceil(self.ref[self.end - 1, EXACT]) != self.head['timeMs']:
                raise ValueError(f"The ghost does not play back to its own time in Kinoko ({math.ceil(self.ref[self.end - 1, EXACT])} instead of "
                                 f"{self.head['timeMs']} ms), so changes cannot be checked")
            self.ref = self.ref[:self.end].copy()
            self.eng.make_slots(self.end // EVERY + 1)
        except BaseException:
            self.eng.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.eng.close()

    def race(self, runs):
        """runs: (snapshot to start from, its first frame, inputs from there, snapshot to save). Returns the rows of each."""
        out, i = [], 0
        while i < len(runs):
            total, batch = 0, []
            while i < len(runs) and len(batch) < 20_000 and total + len(runs[i][2]) <= self.eng.frames_cap:
                batch.append((total, runs[i]))
                total += len(runs[i][2])
                i += 1
            jobs = self.eng.jobs(len(batch))
            for j, (ofs, (parent, _, inputs, dest)) in zip(jobs, batch):
                self.eng.inputs[ofs:ofs + len(inputs)] = to_raw(inputs)
                j['parent'], j['dest'], j['frames'], j['in_ofs'], j['row_ofs'], j['probe'] = parent, dest, len(inputs), ofs, ofs, 2
            self.eng.run(len(batch), balance=True)
            out += [self.eng.rows[ofs:ofs + len(r[2])].copy() for ofs, r in batch]
        return out

    def same(self, rows, start=0):
        """The kart does the same as in the ghost. Columns that only repeat the input do not count; what it does shows in the others."""
        rows, ref = rows[:self.end - start], self.ref[start:start + len(rows)]
        return (np.array_equal(rows[:, STATE], ref[:, STATE], equal_nan=True)
                and np.array_equal(flags(rows) & ~PRESSED, flags(ref) & ~PRESSED))

    def whole(self, lines):
        return [self.same(rows) for rows in self.race([(-1, 0, line[:self.end], -1) for line in lines])]

    def snapshots(self):
        """States of the current line, one every EVERY frames. Slot k holds the state before frame (k + 1) * EVERY."""
        for k in range((self.end - 1) // EVERY):
            self.race([(k - 1, k * EVERY, self.line[k * EVERY:(k + 1) * EVERY], k)])

    def settle(self, groups, tidy=False):
        """Make as many changes as the run allows. groups: (rows, column, [new values, best first]).

        A quick test sorts out what changes the run within AFTER frames. The rest is put together and raced to the end; as long as
        that differs, the first change that makes the difference is dropped. What failed is tried again in halves.
        tidy: refuse changes that make an input switch more often. 'fewer': take only those that make it switch less. Returns the rows and column of the groups that failed."""
        failed = []
        while groups:
            self.snapshots()
            tests = []
            for g, (rows, column, options) in enumerate(groups):
                k = int(rows[0]) // EVERY
                for o, values in enumerate(options):
                    if np.array_equal(self.line[rows, column], values):
                        continue
                    part = self.line[k * EVERY:min(self.end, int(rows[-1]) + 1 + AFTER)].copy()
                    part[rows - k * EVERY, column] = values
                    if tidy == 'fewer' and rows[-1] + 1 >= self.end:
                        continue
                    if tidy and rows[-1] + 1 < self.end:
                        around = slice(max(0, rows[0] - 1 - k * EVERY), rows[-1] + 2 - k * EVERY)
                        before = self.line[k * EVERY:][around, column]
                        edge = int(rows[0] == k * EVERY and k > 0 and part[0, column] != self.line[k * EVERY - 1, column])
                        old = int(rows[0] == k * EVERY and k > 0 and before[0] != self.line[k * EVERY - 1, column])
                        if switches(part[around, column]) + edge + (tidy == 'fewer') > switches(before) + old:
                            continue
                    tests.append((g, o, (k - 1, k * EVERY, part, -1)))
            good = {}
            for (g, o, run), rows in zip(tests, self.race([t[2] for t in tests])):
                if g not in good and self.same(rows, run[1]):
                    good[g] = o
            picked = [(g, *groups[g][:2], groups[g][2][o]) for g, o in sorted(good.items(), key=lambda e: groups[e[0]][0][0])]
            while picked:
                # Race the first n changes for many n at once, and close in on the smallest n that differs.
                low, high = 0, len(picked) + 1                # the first `low` are fine, the first `high` are not
                while high - low > 1:
                    sizes = sorted({min(high - 1, low + max(1, round((high - low) * i / 16))) for i in range(1, 17)} | ({len(picked)} if high > len(picked) else set()))
                    lines = []
                    for n in sizes:
                        line = self.line.copy()
                        for _, rows, column, values in picked[:n]:
                            line[rows, column] = values
                        lines.append(line)
                    answers = dict(zip(sizes, self.whole(lines)))
                    if answers.get(len(picked)):              # all of them together are fine
                        low, high = len(picked), len(picked) + 1
                        break
                    high = min([n for n in sizes if not answers[n]] + [high])
                    low = max([n for n in sizes if answers[n] and n < high] + [low])
                if low == len(picked):
                    break
                good.pop(picked[low][0])
                del picked[low]
            for _, rows, column, values in picked:
                self.line[rows, column] = values
            rest = []
            for g, (rows, column, options) in enumerate(groups):
                if g in good:
                    continue
                if len(rows) == 1:
                    failed.append((rows, column))
                else:
                    half = len(rows) // 2
                    rest += [(rows[:half], column, [v[:half] for v in options]), (rows[half:], column, [v[half:] for v in options])]
            groups = rest
        return failed

    def save(self, path):
        """Write the ghost with its new inputs, then replay the file itself from the start."""
        frames = [(int(b), int(t), x / 7, y / 7) for b, t, x, y in self.line[:self.count]]
        data = replace_inputs(self.data, frames)
        *combo, again = decode_rkg_bytes(data)                # raises if anything illegal is left
        inputs = np.vstack([raw_block(again), to_raw(np.zeros((TAIL, 4), np.int32))])[:self.end]
        with CpuEngine(*combo, workers=1, frames_cap=self.end + 16, jobs_cap=4) as eng:
            eng.inputs[:self.end] = inputs
            job = eng.jobs(1)
            job['parent'], job['dest'], job['frames'], job['probe'] = -1, -1, self.end, 2
            eng.run(1)
            if not self.same(eng.rows[:self.end]):
                raise Unchanged('The new file does not play back like the ghost, so it was not saved')
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + '.tmp')
        part.write_bytes(data)
        part.replace(path)
        return path


def stretches(mask):
    """Runs of neighbouring rows where the mask is set."""
    rows = np.flatnonzero(mask)
    return np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1) if len(rows) else []


def repair(data, out, workers=None):
    """Replace the illegal inputs. Two ways for each stretch: hold A and B with the drift, or leave the drift out."""
    count = len(illegal_frames(decode_rkg_bytes(data, check=False)[3]))
    if not count:
        raise ValueError('This ghost has no illegal inputs')
    with Ghost(data, workers, as_is=True) as g:
        before = g.line.copy()
        line = g.line
        # Only a drift is ever a matter of choice. Impossible stick and D-pad values have one nearest legal value.
        late = np.arange(len(line)) >= g.end                  # after the finish nothing counts any more
        lone = (line[:, BUTTONS] & DRIFT > 0) & (line[:, BUTTONS] & 3 != 3)
        line[late & lone, BUTTONS] &= ~DRIFT
        groups = []
        for column, limit in ((TRICK, 4), (X, 7), (Y, 7)):
            fixed = np.where(line[:, TRICK] > 4, 0, line[:, TRICK]) if column == TRICK else np.clip(line[:, column], -limit, limit)
            line[late, column] = fixed[late]
            groups += [(rows, column, [fixed[rows]]) for rows in stretches(fixed != line[:, column])]
        groups += [(rows, BUTTONS, [line[rows, BUTTONS] | A | B, line[rows, BUTTONS] & ~DRIFT]) for rows in stretches(lone & ~late)]
        failed = g.settle(groups)
        if failed:
            rows = sorted({int(r) - FIRST + 1 for f in failed for r in f[0]})     # numbered like illegal_frames()
            shown = ', '.join(map(str, rows[:8])) + (f' and {len(rows) - 8} more' if len(rows) > 8 else '')
            raise Unchanged(f'This ghost has illegal inputs on {count} frame{"s" * (count > 1)}, and the run depends on {len(rows)} of them '
                            f'(frame{"s" * (len(rows) > 1)} {shown}). Without them it is a different run, so the ghost cannot be used.')
        g.save(out)
        old, new = before[:g.count, BUTTONS], g.line[:g.count, BUTTONS]
        return dict(file=str(out), frames=count, held=int(((new & 3) != (old & 3)).sum()), dropped=int(((new & DRIFT) < (old & DRIFT)).sum()),
                    finished=g.finished)


def simplify(data, out, workers=None):
    """Take out inputs that do nothing: D-pad presses, up and down on the ground, letting go of A, stick values in a hop
    other than full or neutral, letting go of B in a hop, and braking."""
    with Ghost(data, workers) as g:
        if not g.finished:                                    # a ghost that goes wrong in Kinoko would lose inputs that it needs
            laps = Race.lap_times(SimpleNamespace(eng=g.eng), g.ref)
            for lap, (_, start, _, end) in laps.items():
                told, seen = g.head['lapTimesMs'][lap - 1], math.ceil(end) - math.ceil(start)
                if told and told != seen:
                    raise ValueError(f'The ghost does not play back to its own lap {lap} in Kinoko ({seen} instead of {told} ms), so changes cannot be checked')
            if not laps:
                raise ValueError('The ghost does not complete a lap in Kinoko, so changes cannot be checked')
        before = g.line.copy()
        state = flags(g.ref)
        state[1:] |= state[:-1].copy()                        # an input acts on the state before it
        there = np.arange(len(g.line)) >= FIRST
        there[min(g.end, g.count):] = False                   # nothing can be saved after the ghost's last input
        in_air = np.append((flags(g.ref) & HOP) > 0, np.zeros(len(g.line) - g.end, bool)) & there
        ground, hop = (np.append((state & bit) > 0, np.zeros(len(g.line) - g.end, bool)) for bit in (GROUND, HOP))
        for turn in range(3):
            line, groups = g.line, []
            for column, where in ((TRICK, there & (line[:, TRICK] > 0)), (Y, there & ground & (line[:, Y] != 0))):
                for rows in stretches(where):                 # each press on its own
                    for part in np.split(rows, np.flatnonzero(np.diff(line[rows, column])) + 1):
                        groups.append((part, column, [np.zeros(len(part), np.int32)]))
            racing = there & (np.arange(len(line)) >= GO)
            # Not while B is held: A and B together without a drift is an input of its own.
            for rows in stretches(racing & (line[:, BUTTONS] & (A | B) == 0)):
                groups.append((rows, BUTTONS, [line[rows, BUTTONS] | A]))
            for rows in stretches(racing & hop & (line[:, X] % 7 != 0)):
                x = line[rows, X]
                full, none = np.sign(x) * 7, np.zeros(len(rows), np.int32)
                groups.append((rows, X, [full, none] if abs(x).mean() >= 3.5 else [none, full]))
            was = g.line.copy()
            if groups:
                g.settle(groups, tidy=True)
            # B is held until the hop ends, also if that only moves the release.
            buttons = g.line[:, BUTTONS].copy()
            groups = [(rows, BUTTONS, [buttons[rows] | A | B | DRIFT, buttons[rows] | B]) for rows in stretches(racing & in_air & (buttons & B == 0))]
            if groups:
                g.settle(groups, tidy=True)
            # Only where the buttons change less often after it.
            buttons = g.line[:, BUTTONS].copy()
            groups = [(rows, BUTTONS, [buttons[rows] | A | B | DRIFT, buttons[rows] | B]) for rows in stretches(racing & hop & (buttons & B == 0))]
            groups += [(rows, BUTTONS, [buttons[rows] & ~B | A]) for rows in stretches(racing & ~hop & (buttons & (B | DRIFT) == B))]
            if groups:
                g.settle(groups, tidy='fewer')
            if np.array_equal(was, g.line):
                break
        changed = {name: int((before[:, column] != g.line[:, column]).sum()) for name, column in (('dpad', TRICK), ('vertical', Y), ('hop', X))}
        old, new = before[:, BUTTONS], g.line[:, BUTTONS]
        held, let = (new & B) > (old & B), (new & B) < (old & B)
        changed.update(hold=int(held.sum()), brake=int(let.sum()), gas=int(((old != new) & ~held & ~let).sum()))
        result = dict(file=None, **changed, frames=int((before != g.line).any(1).sum()), finished=g.finished,
                      switches=[sum(switches(line[FIRST:g.end, c]) for c in range(4)) for line in (before, g.line)])
        if result['frames']:
            result['file'] = str(g.save(out))
        return result


def told(kind, r):
    """The result in words."""
    if kind == 'repair':
        parts = [f'{n} {"frame" if n == 1 else "frames"} {what}' for n, what in ((r['held'], 'now hold A and B' if r['held'] != 1 else 'now holds A and B'),
                                                                                (r['dropped'], 'no longer have the drift' if r['dropped'] != 1 else 'no longer has the drift')) if n]
        return f'Illegal inputs replaced on {r["frames"]} {"frame" if r["frames"] == 1 else "frames"}' + (f' ({", ".join(parts)})' if parts else '') + '. The run is the same in Kinoko.'
    if not r['frames']:
        return 'No input could be taken out without changing the run.'
    names = dict(dpad='D-pad', vertical='up/down on the ground', gas='A let go for nothing', hop='stick in hops', hold='B held through hops', brake='braking replaced with A')
    return (f'Inputs simplified on {r["frames"]:,} frames, and the run is the same in Kinoko.\n' + '\n'.join(f'{names[k]}: {r[k]:,} frames' for k in names if r[k])
            + f'\nInput changes in the whole ghost: {r["switches"][0]:,} before, {r["switches"][1]:,} now.')


def main(kind):
    ap = argparse.ArgumentParser(prog='teresa-search ' + kind, description=dict(
        repair='Replace illegal inputs, such as a drift without A and B held, if the run stays exactly the same.',
        simplify='Take out inputs that do nothing, so the ghost is easier to read and work on.')[kind])
    ap.add_argument('ghost', type=Path)
    ap.add_argument('--out', type=Path, help='the new ghost (default: next to the old one)')
    ap.add_argument('--workers', type=int, help='processor cores to use')
    ap.add_argument('--json', action='store_true', help='print the result for a program')
    a = ap.parse_args()
    out = a.out or a.ghost.with_name(f'{a.ghost.stem}-{dict(repair="repaired", simplify="simplified")[kind]}.rkg')
    if out.exists():
        raise ValueError(f'{out} already exists. Choose another name with --out')
    r = dict(repair=repair, simplify=simplify)[kind](a.ghost.read_bytes(), out, a.workers)
    if a.json:
        print(json.dumps(dict(r, text=told(kind, r))))
    else:
        print(told(kind, r) + (f'\nSaved {out}' if r['file'] else ''))
        print('Play it in Dolphin before you share it.' if r['file'] else '')
    return 0
