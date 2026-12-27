"""Require simultaneous temporal and differential support from every training flight."""

from dataclasses import dataclass, replace

import numpy as np
from differential import Loop, spectra
from hybrid import acro_forecast, forecast
from multiflight import compatible, controller, reclose
from robust import Scores, assess, ensemble, grid
from study_uncertainty import Record, prepare_record

from pid_tune.blackbox.settings import AXES


@dataclass
class Trial:
    record: Record
    models: list
    loops: list
    temporal: np.ndarray
    spectral: np.ndarray
    injection: np.ndarray
    admissible: np.ndarray
    scores: Scores


def trial(source, evidence, target, session):
    p = source.profile
    if not compatible(p, target) or evidence.profile.name != p.name:
        raise ValueError("incompatible source")
    ratio = target.pid / p.pid
    record = prepare_record(
        p.name, session, AXES.index(p.axis), source.blocks, source.groups
    )
    models = [
        replace(m, pid=tuple(np.array(m.pid) * ratio))
        for m in ensemble(record, session)
    ]
    loops = []
    for loop in evidence.rotations:
        c = controller(loop, ratio)
        h = reclose(loop.injection, controller(loop, np.ones(3)), ratio)
        loops.append(Loop(*c, h / (c[0] + c[1]), loop.coherence))
    # Time-domain parameters use groups 0-2. Both remaining groups are source gestures.
    b = source.blocks[:, (source.groups % 5 >= 3) & record.active()]
    if b.shape[1] < 3:
        raise ValueError("few source gestures")
    scales = grid(target.pid)
    scores = assess(models, b, scales, np.expm1(record.fit.predict(b)), 7)
    spectral, injection = frequency_scores(loops, scales, b, p.rate)
    return Trial(
        record,
        models,
        loops,
        scores.gains().min(0),
        spectral,
        injection,
        scores.admissible().all(0),
        scores,
    )


def frequency_scores(loops, scales, b, rate):
    _, fft = spectra(b, rate)
    band = [forecast(loops, s) for s in scales]
    pilot = [
        acro_forecast(loops, s, (fft[0], fft[5]), f)
        for s, f in zip(scales, band, strict=True)
    ]
    return np.array([f.worst for f in pilot]), np.array([f.worst for f in band])


def select(trials):
    """Same PID change must pass every scenario, including every individual flight."""
    temporal = np.minimum.reduce([t.temporal for t in trials])
    spectral = np.minimum.reduce([t.spectral for t in trials])
    injection = np.minimum.reduce([t.injection for t in trials])
    valid = np.logical_and.reduce([t.admissible for t in trials])
    active = np.arange(len(valid)) != 0
    feasible = active & valid & (temporal >= 0.1)
    gestures = feasible & (spectral >= 0.1)
    floor = np.minimum.reduce([temporal, spectral, injection])
    joint = gestures & (injection >= 0.1) & np.isfinite(floor)
    index = int(np.argmax(np.where(joint, floor, -np.inf))) if joint.any() else 0
    # Diagnostic ablation, frozen before seeing the target. No fallback recommendation.
    pilot = np.minimum(temporal, spectral)
    diagnostic = (
        int(np.argmax(np.where(gestures, pilot, -np.inf))) if gestures.any() else 0
    )
    return (index, diagnostic), {
        "candidates": len(valid) - 1,
        "temporal": int(feasible.sum()),
        "acro_ok": int(gestures.sum()),
        "joint": int(joint.sum()),
        "change": int(index != 0),
        "minimum": floor[index] if index else "",
    }


def verify(trials, target, index):
    # No refitting or re-selection after opening the held-out gestures.
    if not index:
        return {}
    b = target.blocks[:, target.blocks[0].std(1) >= 5]
    scales = grid(target.profile.pid)[[0, index]]
    gains = []
    for t in trials:
        score = assess(
            t.models, b, scales, np.expm1(t.record.fit.predict(b)), (17, 23, 31, 43)
        )
        spectral, _ = frequency_scores(t.loops, scales, b, target.profile.rate)
        gains.append(
            (
                score.gains()[:, 1].min(),
                spectral[1],
                score.admissible()[:, 1].all(),
                np.max(score.clip[:, 1] - score.clip[:, 0]) * 100,
                np.max(score.effort[:, 1] / np.maximum(score.effort[:, 0], 1e-12) - 1)
                * 100,
            )
        )
    time, freq, ok = np.min(gains, axis=0)[:3]
    clip, d = np.max(gains, axis=0)[3:]
    return {
        "test_time": time,
        "clip_pp": clip,
        "d_pct": d,
        "test_freq": freq,
        "pass": int(ok and min(time, freq) >= 0.1),
    }
