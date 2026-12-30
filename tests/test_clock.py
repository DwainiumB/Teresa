"""Times within a long millisecond: an earlier crossing always gets a lower time, and rounded up it is the game's time."""
import paths  # finds the app
import numpy as np
from checkpoints import PERIOD, clock_time, frame_start, to_next


def main():
    n = np.arange(40000)                                      # 11 minutes
    base = frame_start(n)
    assert set(np.diff(base)) == {16, 17}
    offsets = np.unique(np.float32(np.r_[1e-6, np.linspace(.01, 16.68, 400), 1, 16, PERIOD]))
    last = -1.
    for i in range(0, 40000):
        t = clock_time(base[i], offsets)
        assert (np.diff(t) > 0).all() and t[0] > last, i
        assert (np.ceil(t) == base[i] + np.ceil(offsets)).all(), i
        last = t[-1]
    # Real distance to the next millisecond: the two frames at 66 ms share 67 ms.
    end, start = clock_time(50, 16.5), clock_time(66, .5)
    assert base[3] == 50 and base[4] == 66 and np.ceil(end) == np.ceil(start) == 67 and end < start
    assert abs(to_next(67, float(end)) - .5) < 1e-6 and abs(to_next(67, float(start)) - (float(PERIOD) - 16 + .5)) < 1e-6
    assert to_next(60, 59.25) == .25
    print('PASSED')


if __name__ == '__main__':
    main()
