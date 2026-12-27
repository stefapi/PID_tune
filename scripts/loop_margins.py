"""V32. In-band return ratios and adaptive operating-point refinement."""

import numpy as np
from lpv import close, ratios
from multiband import Experiment, measures, summarize


def crossings(hz, loop):
    """Signed classical margins. Missing crossovers remain unobserved."""
    gain, phase, delay = [], [], []
    db = 20 * np.log10(np.maximum(abs(loop), 1e-14))
    angle = np.unwrap(np.angle(loop))
    for j in range(len(hz) - 1):
        a, b = db[j : j + 2]
        p, q = angle[j : j + 2]
        if a != b and a * b <= 0:
            t = -a / (b - a)
            frequency = hz[j] + t * (hz[j + 1] - hz[j])
            margin = np.angle(-np.exp(1j * (p + t * (q - p))))
            phase.append(np.rad2deg(margin))
            delay.append(1000 * margin / (2 * np.pi * frequency))
        if p != q:
            turn = np.pi + 2 * np.pi * np.ceil((min(p, q) - np.pi) / (2 * np.pi))
            if turn <= max(p, q):
                gain.append(-(a + (b - a) * (turn - p) / (q - p)))
        elif abs(abs(np.angle(loop[j])) - np.pi) < 1e-12:
            gain.extend((-a, -b))
    return tuple(min(v, default=None) for v in (gain, phase, delay))


def margins(bank, original, target):
    # Break one axis at a time, keeping feedback on the others closed.
    from lpv import interpolate

    w = np.stack(
        [np.interp(np.linspace(0, 2, 21), np.arange(3), v) for v in np.eye(3)], axis=1
    )
    args = interpolate(bank, w, True)
    _, _, s = close(*args, ratios(original, target))
    diag = s.diagonal(axis1=2, axis2=3)
    if np.any(abs(diag) < 1e-12):
        raise ValueError("singular return ratio")
    loop = 1 / diag - 1
    for j in range(3):
        data = [crossings(bank.hz, row[:, j]) for row in loop]
        result = {}
        for name, values in zip(
            ("gain_db", "phase_deg", "delay_ms"), zip(*data, strict=True), strict=True
        ):
            valid = [v for v in values if v is not None]
            result[name] = min(valid, default="")
            result[name + "_points"] = len(valid)
        yield result


def losses(base, new, active):
    # Positive values mean degradation. One row per scenario.
    error = 100 * (new[0] / base[0] - 1)
    return np.column_stack(
        (
            error[:, :, :active].max(2).T,
            error[0, :, 2],
            100 * (new[1] / base[1] - 1).max(1),
            100 * (new[2] / base[2] - 1),
        )
    )


def refine(grid, objective, steps=14):
    """Refine sampled local maxima separately for each stress case and cost."""
    worst = grid.max((0, 1))
    middle = grid[:, 1:-1]
    left, right = grid[:, :-2], grid[:, 2:]
    peaks = (middle >= left) & (middle >= right) & ((middle > left) | (middle > right))
    # Also check edge intervals for a maximum just inside the domain.
    peaks[:, 0] |= grid[:, 0] > middle[:, 0]
    peaks[:, -1] |= grid[:, -1] > middle[:, -1]
    scenario, index, metric = np.where(peaks)
    if not len(index):
        return worst
    lo = index.astype(float)
    hi = lo + 2

    def score(x):
        values = objective(scenario, x)
        np.maximum(worst, values.max(0), out=worst)
        return values[np.arange(len(x)), metric]

    for _ in range(steps):
        a = (2 * lo + hi) / 3
        b = (lo + 2 * hi) / 3
        rising = score(a) < score(b)
        lo = np.where(rising, a, lo)
        hi = np.where(rising, hi, b)
    score((lo + hi) / 2)
    return worst


class Continuous(Experiment):
    def __init__(self, bank, original, reference, *, baseline=None):
        super().__init__(bank, original, reference, 10)
        self.fields = [a.reshape(10, 21, *a.shape[1:]) for a in self.ensemble]

        # A filter change affects the plant and controller, even at fixed PID.
        self.original_fields = self.fields
        if baseline is not None:
            self.base = baseline.base
            self.original_fields = baseline.fields

    def evaluate(self, target, *, screen=True):
        new = ratios(self.original, target)
        old = ratios(self.original, self.reference)
        active = 3 if not np.array_equal(target[2], self.reference[2]) else 2
        grid = losses(
            self.base, measures(self.ensemble, new, self.masks), active
        ).reshape(10, 21, 7)
        sign = np.array([-1] * 5 + [1, 1])
        fixed = sign * grid.max((0, 1))
        if screen and not summarize([fixed])["passes"]:
            return fixed

        def objective(scenario, x):
            j = np.minimum(x.astype(int), 19)

            def blend(a):
                t = (x - j).reshape((-1,) + (1,) * (a.ndim - 2))
                return (1 - t) * a[scenario, j] + t * a[scenario, j + 1]

            args = tuple(blend(a) for a in self.fields)
            initial = (
                args
                if self.original_fields is self.fields
                else tuple(blend(a) for a in self.original_fields)
            )
            return losses(
                measures(initial, old, self.masks),
                measures(args, new, self.masks),
                active,
            )

        return sign * refine(grid, objective)


def slack(values):
    return np.array([-0.1, 0, 0, 0, 0.1, 5, 2]) + values * np.array([1] * 5 + [-1, -1])


def classify(values, radius):
    distance = slack(values)
    if np.any(distance + radius < 0):
        return "rejected"
    if np.all(distance - radius > 0):
        return "supported"
    return "uncertain"
