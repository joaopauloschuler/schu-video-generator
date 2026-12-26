"""HDR pictures (HLG, PQ) in standard colours: :func:`standard_colours` turns the 16-bit code
values FFmpeg decodes into the 8-bit BT.709 colours a standard film holds.

HDR white (:data:`WHITE_NITS`, BT.2408) becomes the film's white and brighter highlights roll off
into it; colours beyond BT.709 are clipped. Pixels go through lookup tables in strips of rows, so
that a video frame stays fast and its light values are never all in memory.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

#: The transfer characteristics (H.273 codes, as FFmpeg states them) of HDR video -> their names.
HDR_TRANSFERS = {16: "PQ", 18: "HLG"}
#: The H.273 code of BT.709 colour primaries.
BT709_PRIMARIES = 1
#: The H.273 codes of the matrix HDR video is coded with, and of one the file does not state.
BT2020_MATRIX, UNSTATED = 9, 2
#: The brightness of diffuse white in HDR video, and of the display HLG is shown on (nits).
WHITE_NITS, HLG_PEAK_NITS = 203.0, 1000.0
#: From this light on (1: white) highlights are compressed instead of cut off.
KNEE = 0.9
#: Light at or above this shows as full white after the roll-off.
BRIGHTEST = 2.0
STRIP_ROWS = 60

_BT2020_TO_BT709 = np.array([[1.660491, -0.587641, -0.072850], [-0.124550, 1.132900, -0.008349], [-0.018151, -0.100579, 1.118730]], dtype=np.float32)
_BT2020_LUMINANCE = np.array([0.2627, 0.6780, 0.0593], dtype=np.float32)
_BT709_LUMINANCE = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
#: Steps of the tables read by the square root of the light, which keeps dark tones apart.
_ROOT_STEPS = 8191


@lru_cache(maxsize=2)
def _light_table(transfer: str) -> np.ndarray:
    """The light of each 16-bit code value: for PQ of the display (1: white), for HLG of the scene (1: brightest)."""
    code = np.arange(65536) / 65535.0
    if transfer == "HLG":
        a, b, c = 0.17883277, 0.28466892, 0.55991073
        light = np.where(code <= 0.5, code**2 / 3, (np.exp((code - c) / a) + b) / 12)
    else:
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
        root = code ** (1 / m2)
        light = (np.maximum(root - c1, 0) / (c2 - c3 * root)) ** (1 / m1) * 10000 / WHITE_NITS
    return light.astype(np.float32)


@lru_cache(maxsize=1)
def _hlg_gain_table() -> np.ndarray:
    """How much an HLG display brightens scene light (its system gamma of 1.2), by the root of the scene luminance."""
    root = np.arange(_ROOT_STEPS + 1) / _ROOT_STEPS
    return (root**0.4 * HLG_PEAK_NITS / WHITE_NITS).astype(np.float32)


@lru_cache(maxsize=1)
def _code_table() -> np.ndarray:
    """The 8-bit value of light, by the root of ``light / BRIGHTEST``: rolled off above :data:`KNEE`, then encoded."""
    light = (np.arange(_ROOT_STEPS + 1) / _ROOT_STEPS) ** 2 * BRIGHTEST
    rolled = np.where(light <= KNEE, light, 1 - (1 - KNEE) * np.exp(-(light - KNEE) / (1 - KNEE)))
    return np.rint(255 * rolled ** (1 / 2.4)).astype(np.uint8)


def standard_colours(codes: np.ndarray, transfer: str, primaries: int | None = None) -> np.ndarray:
    """``codes`` (rows x columns x RGB, full-range uint16) of a ``transfer`` of :data:`HDR_TRANSFERS`
    as opaque RGBA (uint8) in BT.709. ``primaries``: their H.273 code; all but BT.709's count as BT.2020."""
    rows, columns = codes.shape[:2]
    out = np.full((rows, columns, 4), 255, dtype=np.uint8)
    narrow = primaries == BT709_PRIMARIES
    luminance = _BT709_LUMINANCE if narrow else _BT2020_LUMINANCE
    light_of, code_of = _light_table(transfer), _code_table()
    for top in range(0, rows, STRIP_ROWS):
        light = light_of[codes[top : top + STRIP_ROWS]]
        if transfer == "HLG":
            root = np.sqrt(np.minimum(light @ luminance, 1.0))
            light *= _hlg_gain_table()[(root * _ROOT_STEPS + 0.5).astype(np.intp)][..., None]
        if not narrow:
            light = light @ _BT2020_TO_BT709.T
        root = np.sqrt(np.clip(light / BRIGHTEST, 0.0, 1.0))
        out[top : top + STRIP_ROWS, :, :3] = code_of[(root * _ROOT_STEPS + 0.5).astype(np.intp)]
    return out
