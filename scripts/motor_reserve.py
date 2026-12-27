"""Research V19. Standard quad mixer in normalized motor percentage points."""

from dataclasses import dataclass

import numpy as np
from flight_risk import bootstrap
from propulsion import replay
from robust import Scores, forcing

from pid_tune.blackbox.headers import sessions


@dataclass(frozen=True)
class Config:
    thrust: float
    limit: float

    @classmethod
    def read(cls, path, axis):
        fields = next(sessions(path)).headers
        if (
            fields.get("mixer_type") != "LEGACY"
            or not int(fields["features"]) & (1 << 22)
            or int(fields["motor_output_limit"]) != 100
        ):
            raise ValueError("unsupported mixer configuration")
        return cls(
            int(fields["thrust_linear"]) / 100,
            float(fields["pidsum_limit_yaw" if axis == "yaw" else "pidsum_limit"]),
        )


def thrust_curve(value, thrust):
    return value * (1 + thrust * (1 - value / 100) ** 2)


def inverse_thrust(value, thrust):
    if not 0 <= thrust <= 1:
        raise ValueError("invalid thrust linearization")
    x = value.copy()
    if thrust:
        for _ in range(5):
            x = x - (thrust_curve(x, thrust) - value) / (
                1 + thrust * (1 - x / 100) * (1 - 3 * x / 100)
            )
    return x


def allocate(low, high, collective, airmode=True):
    """Scale differential range first and then shift collective into feasible limits."""
    authority = 1.0 if airmode else np.minimum(1.0, 0.5 + collective / 100)
    scale = authority * 100 / np.maximum(100.0, high - low)
    shift = np.clip(collective, -scale * low, 100 - scale * high) - collective
    return scale, shift


class Mixer:
    """Replace one axis of the logged quad mix. Cache extrema per motor direction."""

    def __init__(
        self, model, b, count, stress=1.0, config=None, *, raw=None, drive=None
    ):
        self.mix = 0.1 if config else model.mix
        self.limit = config.limit if config else np.inf
        self.thrust = config.thrust if config else 0.0
        signs = np.array(model.signs)
        if (signs == 1).sum() != 2 or (signs == -1).sum() != 2 or self.mix <= 0:
            raise ValueError("unsupported mixer")
        self.drive = drive
        if raw is None:
            raw = inverse_thrust(b[6:10], self.thrust)
        self.collective = raw.mean(0)
        diff = (raw - self.collective) * stress
        self.original = np.clip(b[2:6].sum(0), -self.limit, self.limit)
        self.offset = (
            np.einsum("m,mwt->wt", signs, diff) / (4 * self.mix) - self.original
        )
        pos, neg = diff[signs > 0], diff[signs < 0]
        self.lo = pos.min(0), neg.min(0)
        self.hi = pos.max(0), neg.max(0)
        self.data = np.empty((4, count, *self.collective.shape), dtype=np.float32)

    def __call__(self, k, requested):
        bounded = np.clip(requested, -self.limit, self.limit)
        delta = self.mix * (bounded - self.original[:, k])
        low = np.minimum(self.lo[0][:, k] + delta, self.lo[1][:, k] - delta)
        high = np.maximum(self.hi[0][:, k] + delta, self.hi[1][:, k] - delta)
        c = self.collective[:, k]
        scale, shift = allocate(low, high, c)
        # Extra bidirectional differential range and nearest post-adjustment rail.
        span = 100 - (high - low)
        out_low = thrust_curve(c + shift + low * scale, self.thrust)
        out_high = thrust_curve(c + shift + high * scale, self.thrust)
        rail = np.maximum(0, np.minimum(out_low, 100 - out_high))
        self.data[0, :, :, k] = span
        self.data[1, :, :, k] = rail
        self.data[2, :, :, k] = abs(shift)
        self.data[3, :, :, k] = (
            100 * (1 - scale * (self.limit / np.maximum(self.limit, abs(requested))))
            if np.isfinite(self.limit)
            else 100 * (1 - scale)
        )
        applied = bounded + (scale - 1) * (bounded + self.offset[:, k])
        return applied if self.drive is None else self.drive(k, applied)


def longest(events):
    """Maximum consecutive samples; never bridge windows or scenarios."""
    x = events.reshape(-1, events.shape[-1])
    if not x.any():
        return 0
    x = x[x.any(1)]
    idx = np.arange(x.shape[1]) + 1
    return int(np.max(idx - np.maximum.accumulate(np.where(x, 0, idx), axis=1)))


def reserve_risk(deficit, groups, seed):
    """Paired bootstrap of integrated shortfall. Axes: scenario, candidate, window."""
    if len(np.unique(groups)) < 2:
        return np.full(deficit.shape[1], np.nan)
    w = bootstrap(groups, 512, seed)
    change = (deficit - deficit[:, :1]) @ w.T
    return (change > 1e-9).any(0).mean(1)


@dataclass
class Report:
    scores: Scores
    risk: np.ndarray
    metrics: dict

    def admissible(self):
        return self.scores.admissible().all(0) & (self.scores.gains().min(0) >= -2)


def assess_mixer(
    models,
    b,
    groups,
    scales,
    rms,
    seed,
    *,
    stress=1.0,
    reserve=5.0,
    config=None,
    controller=None,
):
    if (
        not np.all(scales[0] == 1)
        or len(groups) != b.shape[1]
        or not np.isfinite(rms).all()
    ):
        raise ValueError("invalid replay")
    rate = models[0].rate
    noise = forcing(b.shape[-1], rate, rms, seed)
    count = len(noise) // b.shape[1]
    blocks = np.tile(b[:14], (1, count, 1))
    tail = slice(round(0.1 * rate), None)
    scores = []
    deficits = []
    stats = []

    def by_window(v):
        return (
            v.mean(-1, dtype=float).reshape(len(scales), count, -1).transpose(1, 0, 2)
        )

    def mean(v):
        return by_window(v).mean(2)

    integral = None
    drive = None
    raw = None
    if controller is not None:
        controller.expand(len(noise))
        integral = controller.integrate
        drive = controller.drive
        raw = controller.output
    for m in models:
        mixer = Mixer(m, blocks, len(scales), stress, config, raw=raw, drive=drive)
        out, _, d = replay(
            m, blocks, scales, disturbance=noise, allocator=mixer, integral=integral
        )
        span, rail, shift, loss = mixer.data[..., tail]
        limited = loss > 0
        err = out[..., tail] - blocks[0, :, tail]
        tracking = np.sqrt(mean(err**2))
        scores.append(
            (
                tracking,
                mean(limited),
                np.sqrt(mean(d[..., tail] ** 2)),
                np.tile([m.radius(s) for s in scales], (count, 1)),
            )
        )
        deficits.append(by_window(np.maximum(0, reserve - rail)))
        impact = np.zeros(len(scales))
        cost = np.zeros(len(scales))
        if (mixer.data[3] > 0).any():
            ideal, _, _ = replay(
                m,
                blocks,
                scales,
                disturbance=noise,
                allocator=drive or (lambda k, u: u),
                integral=integral,
            )
            impact = np.sqrt(mean((out[..., tail] - ideal[..., tail]) ** 2)).max(0)
            if integral is not None:
                # Paired error per gesture. Do not offset damage with improvements elsewhere.
                actual = np.sqrt(by_window(err**2))
                unlimited = np.sqrt(
                    by_window((ideal[..., tail] - blocks[0, :, tail]) ** 2)
                )
                damage = np.maximum(0, actual - unlimited)
                relative = (damage - damage[:, :1]).mean(2)
                cost = 100 * np.maximum(
                    0, relative / np.maximum(tracking[:, :1], 1e-9)
                ).max(0)
        stats.append(
            {
                **({"cost": cost} if integral is not None else {}),
                "shift_pct": 100 * mean(shift > 1e-6).max(0),
                "shift_peak": shift.max((1, 2)),
                "loss_peak": loss.max((1, 2)),
                "startup_peak": mixer.data[3, :, :, : tail.start].max((1, 2)),
                "mix_loss_pct": 100 * mean(span < 0).max(0),
                "loss_ms": np.array([1000 * longest(e) / rate for e in limited]),
                "loss_pct": 100 * mean(limited).max(0),
                "impact_rms": impact,
                "shortfall": deficits[-1].mean(2).max(0),
                "span_min": span.min((1, 2)),
            }
        )
    result = Scores(*(np.concatenate(x) for x in zip(*scores, strict=True)))
    metrics = {
        k: (np.min if k == "span_min" else np.max)([s[k] for s in stats], axis=0)
        for k in stats[0]
    }
    return Report(result, reserve_risk(np.concatenate(deficits), groups, 19), metrics)
