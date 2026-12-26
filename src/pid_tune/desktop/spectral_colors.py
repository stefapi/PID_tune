"""Shared logarithmic display and color scale for spectral maps."""

import numpy as np
from PySide6.QtGui import QColor

FLOOR = -120


def db(power):
    return 10 * np.log10(np.maximum(power, 10 ** (FLOOR / 10)))


def spectral_palette():
    palette = [QColor("#414854").rgb()]
    stops = np.array(
        [
            [11, 17, 45],
            [55, 42, 128],
            [23, 153, 174],
            [119, 230, 167],
            [255, 217, 96],
            [255, 103, 63],
        ]
    )
    colors = np.stack(
        [
            np.interp(np.linspace(0, 5, 255), np.arange(6), channel)
            for channel in stops.T
        ],
        axis=1,
    )
    palette.extend(QColor(*map(int, rgb)).rgb() for rgb in colors)
    return palette
