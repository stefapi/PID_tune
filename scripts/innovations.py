"""V35. Time-directed tests of incremental motor information."""

import numpy as np
from forecast import ridge
from observer import project
from study_coupled import mixer


def predict(x, y, train):
    """Arrays are channel, window, time. No sample crosses a window boundary."""

    def flat(v):
        return v.reshape(len(v), -1)

    a = flat(x[:, train])
    b = flat(y[:, train])
    mu = a.mean(1, keepdims=True)
    offset = b.mean(1, keepdims=True)
    beta = ridge(a - mu, b - offset, 0.001)
    return (beta @ (flat(x) - mu) + offset).reshape(y.shape)


def innovations(f, train):
    b = f.b
    signs = mixer(b[:, train])
    rotor = project(signs, (b[10:14] * 100 / (60 * f.ctrl.pairs)) ** 2)
    command = project(signs, b[6:10])
    gyro = b[21:24]
    t = np.arange(20, b.shape[-1] - round(f.rate * 0.006), 2)
    context = np.concatenate([b[14:17], gyro, b[-3:], command])
    x = np.concatenate(
        [context[:, :, t - k] for k in (0, 1, 2, 4, 8, 16)]
        + [rotor[:, :, t - k] for k in (1, 2, 4, 8, 16)]
    )
    delta = rotor[:, :, t] - rotor[:, :, t - 1]
    innovation = delta - predict(x, delta, train)
    shuffled = innovation.copy()
    for mask in (train, ~train):
        shuffled[:, mask] = np.roll(innovation[:, mask], mask.sum() // 2, axis=1)
    for ms in (1, 3, 6):
        horizon = round(f.rate * ms / 1000)
        future = np.concatenate(
            [v[:, :, t + horizon] - v[:, :, t] for v in (gyro, b[-3:])]
        )
        residual = future - predict(x, future, train)

        def error(signal, residual=residual):
            return ((residual[:, ~train] - signal[:, ~train]) ** 2).mean((1, 2))

        baseline = error(np.zeros_like(residual))
        skill, control = [
            100 * (1 - error(predict(v, residual, train)) / baseline)
            for v in (innovation, shuffled)
        ]
        yield ms, np.sqrt(baseline), skill, control
