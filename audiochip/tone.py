# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Tone correction (de-emphasis).

Many digital sound boards did not store the sound itself. They stored the
step from each sample to the next (or, which is nearly the same thing, the
sound with its treble turned far up) and rebuilt the sound in the playback
electronics after the chip. That hides the hiss of 8-bit and companded
storage. Decoded as it stands, such a chip sounds tinny and hissy: no bass,
all edge. Adding the steps back up restores the sound the machine really
played and takes the hiss down with it.

Nothing in a dump says this was done, so it is recognised by measuring the
recording: natural sound carries far more energy in its low and middle range
than in its treble; stored steps are the other way round.

Curves:

* ``delta`` the stored values are steps. Each output sample is the one before
            (times 127/128, so that small errors die away instead of piling
            up) plus the stored step. Needs no playback speed.
* ``j17``   ITU-T J.17, used by 32 kHz broadcast-style digital audio. A shelf
            of 18.75 dB turning at 477 Hz and 4,135 Hz.
* ``50us``  50 microseconds (3,183 Hz), a mild treble cut.
* ``75us``  75 microseconds (2,122 Hz).
* ``cd``    50/15 microseconds, the compact-disc curve (3,183 Hz to 10,610 Hz).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

_BLOCK = 1 << 16

# id -> (name shown, zero frequency of the boost in Hz, pole frequency in Hz or 0 for none)
DELTA_KEEP = 127.0 / 128.0     # share of the running total carried to the next sample
DELTA_GAIN = 0.25              # the total of many steps is larger than any one of them
CURVES: dict[str, tuple[str, float, float]] = {
    "delta": ("Full tone: rebuild the sound from stored steps", 0.0, 0.0),
    "j17": ("Warm: broadcast de-emphasis (J.17)", 3000.0 / (2 * math.pi), 3000.0 * math.sqrt(75.0) / (2 * math.pi)),
    "75us": ("Softer treble: 75 microseconds", 1.0 / (2 * math.pi * 75e-6), 0.0),
    "50us": ("Slightly softer treble: 50 microseconds", 1.0 / (2 * math.pi * 50e-6), 0.0),
    "cd": ("Slightly softer treble: CD curve (50/15)", 1.0 / (2 * math.pi * 50e-6), 1.0 / (2 * math.pi * 15e-6)),
}
_REFERENCE_HZ = 800.0          # the level at this frequency is left unchanged
BRIGHT_DB = 0.0                # treble at or above the low-mid range marks stored steps
MIN_RATE = 16000               # below this the band is too narrow to judge
FAMILIES = ("linear8", "companded8", "linear16")     # plain sample formats; coded formats carry their own tone


def name_of(curve: str) -> str:
    return CURVES[curve][0] if curve in CURVES else "As stored on the chip"


def _response(f: np.ndarray, curve: str) -> np.ndarray:
    """Complex gain of the de-emphasis at each frequency, with the reference frequency at 1."""
    _, fz, fp = CURVES[curve]

    def h(freq):
        top = (1 + 1j * freq / fp) if fp else 1.0
        return top / (1 + 1j * freq / fz)
    return h(f) / abs(h(np.array([_REFERENCE_HZ]))[0])


def _filter(x: np.ndarray, rate: int, curve: str) -> np.ndarray:
    n = len(x)
    if n <= _BLOCK:
        nfft = max(n, 16)
        return np.fft.irfft(np.fft.rfft(x, nfft) * _response(np.fft.rfftfreq(nfft, 1.0 / rate), curve), nfft)[:n]
    hop = _BLOCK // 2
    win = np.hanning(_BLOCK + 1)[:-1]                       # overlapping halves add up to 1
    g = _response(np.fft.rfftfreq(_BLOCK, 1.0 / rate), curve)
    pad = np.concatenate([np.zeros(hop), x, np.zeros(_BLOCK)])
    out = np.zeros(len(pad))
    for start in range(0, len(pad) - _BLOCK + 1, hop):
        out[start:start + _BLOCK] += np.fft.irfft(np.fft.rfft(pad[start:start + _BLOCK] * win) * g, _BLOCK)
    return out[hop:hop + n]


_FILLER_RUN = 32               # this many identical non-zero values in a row are filler, not sound


def _without_filler(x: np.ndarray) -> np.ndarray:
    """Blank or filler bytes decode to one value repeated. As steps that would be an endless climb,
    which no recording contains, so such runs count as "no change"."""
    n = len(x)
    if n < _FILLER_RUN:
        return x
    edges = np.flatnonzero(np.diff(x) != 0) + 1
    starts = np.concatenate(([0], edges))
    ends = np.concatenate((edges, [n]))
    filler = (ends - starts >= _FILLER_RUN) & (x[starts] != 0)
    if not filler.any():
        return x
    x = x.copy()
    for a, b in zip(starts[filler], ends[filler]):
        x[a:b] = 0
    return x


def _sum_steps(x: np.ndarray) -> np.ndarray:
    """y[n] = DELTA_KEEP * y[n-1] + x[n], exactly, a few thousand samples at a time."""
    x = _without_filler(x)
    n = len(x)
    out = np.empty(n)
    size = 4096
    grow = DELTA_KEEP ** -np.arange(1, size + 1)            # 1/k^1 .. 1/k^size
    decay = DELTA_KEEP ** np.arange(1, size + 1)
    state = 0.0
    for start in range(0, n, size):
        seg = x[start:start + size]
        m = len(seg)
        out[start:start + m] = decay[:m] * (state + np.cumsum(seg * grow[:m]))
        state = out[start + m - 1]
    return out * DELTA_GAIN


def apply(x: np.ndarray, rate: int, curve: str) -> np.ndarray:
    """Correct int16 audio shaped (frames,) or (frames, channels). Unknown or empty curve: unchanged."""
    if curve not in CURVES or not len(x) or (rate <= 0 and curve != "delta"):
        return x
    y = x.astype(np.float64)
    flat = y.ndim == 1
    if flat:
        y = y.reshape(-1, 1)
    for c in range(y.shape[1]):
        col = y[:, c]
        y[:, c] = _sum_steps(col) if curve == "delta" else _filter(col - col.mean(), rate, curve)
    peak = float(np.abs(y).max())
    if peak > 32767.0:                                      # never clip: a whole-file gain change is inaudible
        y *= 32767.0 / peak
    out = np.round(y).astype(np.int16)
    return out[:, 0] if flat else out


@dataclass
class ToneEvidence:
    low_db: float = 0.0          # level of 100 to 800 Hz
    high_db: float = 0.0         # level of 2 kHz to 8 kHz (or the top of the band)
    measured: bool = False

    @property
    def tilt_db(self) -> float:
        return self.high_db - self.low_db

    @property
    def bright(self) -> bool:
        return self.measured and self.tilt_db >= BRIGHT_DB


def measure(x: np.ndarray, rate: int) -> ToneEvidence:
    """Compare the treble of a mono signal with its low and middle range."""
    from .detect import spectrum
    if rate < MIN_RATE or len(x) < 8192:
        return ToneEvidence()
    p = spectrum(np.asarray(x, dtype=np.float64), 4096)
    f = np.fft.rfftfreq(4096, 1.0 / rate)
    top = min(8000.0, 0.45 * rate)
    low = float(p[(f >= 100) & (f < 800)].sum())
    high = float(p[(f >= 2000) & (f < top)].sum())
    if low <= 0 and high <= 0:
        return ToneEvidence()
    return ToneEvidence(10 * math.log10(low + 1e-12), 10 * math.log10(high + 1e-12), True)


def suggest(evidence: list[ToneEvidence], family: str) -> tuple[str, str]:
    """Pick a curve for a set of recordings from the same equipment. Returns (curve id or "", reason)."""
    seen = [e for e in evidence if e.measured]
    if family not in FAMILIES or not seen:
        return "", ""
    tilts = sorted(e.tilt_db for e in seen)
    median = tilts[len(tilts) // 2]
    share = sum(1 for e in seen if e.bright) / len(seen)
    if median >= BRIGHT_DB and share >= 0.5:
        return "delta", (f"The treble (2 to 8 kHz) is {median:.0f} dB louder than the low and middle range "
                         "(100 to 800 Hz). Natural sound is the other way round by 10 dB or more. That is the "
                         "mark of a chip that holds the step from each sample to the next, for the playback "
                         "board to add back up, so the steps are added up here. Without that it sounds tinny "
                         "and hissy.")
    return "", (f"The treble is {-median:.0f} dB below the low and middle range, as in natural sound, "
                "so no tone correction is applied.")
