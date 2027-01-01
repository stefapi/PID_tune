"""Recorded software filters, scoped to reviewed Betaflight revisions."""

from dataclasses import dataclass, replace

import numpy as np

from pid_tune import i18n

from ..blackbox.firmware import BF4_REVISIONS, TRYP, TRYP_REVISION, revision_key


@dataclass(frozen=True)
class Layout:
    family: str
    gyro: tuple[str, ...]
    dterm: tuple[str, ...]
    types: tuple[str, ...]


MODERN = Layout(
    "2025.12.x",
    ("gyro_lpf2", "rpm", "gyro_notch1", "gyro_notch2", "gyro_lpf1", "dyn_notch"),
    ("dterm_notch", "dterm_lpf1", "dterm_lpf2"),
    ("PT1", "Biquad", "PT2", "PT3"),
)
LEGACY = Layout(
    "3.1.x",
    ("gyro_lpf1", "gyro_notch1", "gyro_notch2"),
    ("dterm_notch", "dterm_lpf1"),
    ("PT1", "Biquad", "FIR"),
)
REVISIONS = {
    **{key: replace(MODERN, family=family) for key, family in BF4_REVISIONS.items()},
    "Betaflight 2025.12.0-beta (9d3558c3f)": MODERN,
    "Betaflight 2025.12.3-alpha (db7df6e48)": MODERN,
    "Betaflight 3.1.5 (4646f9d)": LEGACY,
}
PT_CORRECTION = {"PT1": 1.0, "PT2": 1.553773974, "PT3": 1.961459177}


@dataclass(frozen=True)
class Stage:
    key: str
    name: str
    kind: str
    enabled: bool | None
    setting: str
    sources: tuple[str, ...]
    rate: float | None
    cutoff: int | None = None

    @property
    def modeled(self) -> bool:
        return (
            self.enabled is True
            and self.kind in PT_CORRECTION
            and self.rate is not None
            and self.cutoff is not None
            and 0 < self.cutoff < self.rate / 2
        )

    def transfer(self, hz: np.ndarray) -> np.ndarray:
        """Nominal discrete response of a single static cascade, zero initial state."""
        if not self.modeled or self.rate is None or self.cutoff is None:
            raise ValueError(i18n.text("Unmodelled stage"))
        if not np.all((hz >= 0) & (hz <= self.rate / 2)):
            raise ValueError(i18n.text("Off-band frequency"))
        k = 2 * np.pi * self.cutoff * PT_CORRECTION[self.kind] / self.rate
        return (k / (1 + k - np.exp(-2j * np.pi * hz / self.rate))) ** int(
            self.kind[-1]
        )


@dataclass(frozen=True)
class Chain:
    layout: Layout | None
    stages: tuple[Stage, ...]
    raw: tuple[str, ...]
    method: str = "bf-filter-chain-v1"


def chain(session: dict) -> Chain:
    params = session.get("parameters", {})
    revision = revision_key(session.get("firmware"))
    layout = REVISIONS.get(revision)
    if session.get("firmware") == TRYP_REVISION:
        layout = replace(MODERN, family=TRYP)
    if layout is None or layout.family != session.get("family"):
        raw = tuple(
            f"{p['source']} = {p['raw']}"
            for k, p in sorted(params.items())
            if k.startswith(
                ("gyro_", "dterm_", "dyn_notch_", "rpm_filter_", "dshot_bidir")
            )
            and p.get("raw") is not None
        )
        return Chain(None, (), raw)

    def value(key):
        return params.get(key, {}).get("value")

    period = value("looptime")
    denom = value("pid_process_denom")
    sample = 1e6 / period if period and period > 0 else None
    pid = sample / denom if sample and denom else None
    modern = layout is not LEGACY

    def stage(key: str) -> Stage:
        keys: tuple[str, ...]
        rate = (
            sample
            if key == "gyro_lpf2" or (not modern and key.startswith("gyro"))
            else pid
        )
        if key == "rpm":
            keys = (
                "rpm_filter_harmonics",
                "dshot_bidir",
                "rpm_filter_min_hz",
                "rpm_filter_weights",
                "rpm_filter_q",
                "rpm_filter_fade_range_hz",
                "rpm_filter_lpf_hz",
            )
            count, bidir, minimum, weights = map(value, keys[:4])
            active = None
            if count == 0 or bidir == 0:
                active = False
            elif count and count <= 3 and bidir and layout.family == "4.3.x":
                # This revision has no per-harmonic weights in the log.
                active = True
            elif count and count <= 3 and bidir and weights:
                active = any(weights[str(i)] > 0 for i in range(1, count + 1))
            setting = f"{count} harm. · min. {minimum} Hz" if count and minimum else "—"
            return Stage(
                key,
                "RPM",
                i18n.text("Adaptive"),
                active,
                setting,
                keys,
                rate,
            )
        if key == "dyn_notch":
            keys = (
                "dyn_notch_count",
                "dyn_notch_min_hz",
                "dyn_notch_max_hz",
                "dyn_notch_q",
            )
            n, low, high = map(value, keys[:3])
            valid = low and high and low <= high
            active = False if n == 0 else True if n and valid else None
            return Stage(
                key,
                i18n.text("Dynamic Notch"),
                i18n.text("Adaptive"),
                active,
                f"{n} × {low}–{high} Hz" if valid and n else "—",
                keys,
                rate,
            )
        if "notch" in key:
            gyro = key.startswith("gyro")
            prefix = key[:-1] if gyro else key
            keys = (prefix + "_hz", prefix + "_cutoff")
            center, edge = map(value, keys)
            if gyro:
                center = (center or {}).get(key[-1])
                edge = (edge or {}).get(key[-1])
            active = (
                False
                if center == 0
                else True
                if center and edge and edge < center
                else None
            )
            setting = (
                (i18n.text("{0} Hz · cutoff {1} Hz").format(f"{center}", f"{edge}"))
                if active
                else "—"
            )
            return Stage(
                key,
                "Notch " + key[-1] if gyro else i18n.text("D notch"),
                "Biquad",
                active,
                setting,
                keys,
                rate,
            )

        keys = (key + "_static_hz", key + "_type")
        cutoff, code = map(value, keys)
        kind = (
            layout.types[code]
            if code is not None and 0 <= code < len(layout.types)
            else i18n.text("Unknown")
        )
        name = "LPF " + key[-1]
        if modern and key.endswith("1"):
            keys += (key + "_dyn_hz", key + "_dyn_expo")
            dyn = value(keys[2])
            if dyn is None:
                cutoff = None
            elif dyn["min"]:
                return Stage(
                    key,
                    name,
                    kind,
                    True if kind != i18n.text("Unknown") else None,
                    (
                        i18n.text("{0}–{1} Hz throttle").format(
                            f"{dyn['min']}", f"{dyn['max']}"
                        )
                    ),
                    keys,
                    rate,
                )
        active = (
            False
            if cutoff == 0
            else True
            if cutoff and kind != i18n.text("Unknown")
            else None
        )
        setting = f"{cutoff} Hz" if cutoff else "—"
        if key == "gyro_lpf2" and active is False:
            setting = i18n.text("Average of samples")
        if not modern and cutoff and cutoff > 255 and kind == "PT1":
            active = None
        return Stage(key, name, kind, active, setting, keys, rate, cutoff)

    return Chain(layout, tuple(stage(k) for k in layout.gyro + layout.dterm), ())
