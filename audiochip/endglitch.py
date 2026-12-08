# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""The glitch at the end of a recording.

Sound boards often put something after the last sound that was never meant to
be heard through a clean decode:

* an end marker: one byte that tells the board to stop. Decoded as a sample it
  is a single full-volume spike, heard as a click.
* a short burst (a cue tone or a fragment of whatever followed in the
  recording) sitting on its own after the sound has gone quiet.

Both are found by shape, on the values as stored, before any tone correction:
a spike is a lone huge value straight after near-silence; a burst is at most
0.15 s of sound with silence before it and silence after it, inside the last
half second. What is found is replaced by silence, so nothing moves in time.
Sound that simply runs to the end of the chip is never touched.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SPIKE_LEVEL = 16000        # at least half of full volume
SPIKE_SAMPLES = 4          # an end marker is a byte or two
BURST_MAX_S = 0.15
BURST_WINDOW_S = 0.5
BURST_MIN_LEVEL = 800      # quieter than this is not worth calling a glitch
GAP_BEFORE_S = 0.02        # silence needed in front of a burst
GAP_AFTER_S = 0.01         # and after it
_BLOCK_S = 0.005


@dataclass(frozen=True)
class Glitch:
    kind: str              # "end marker" or "burst"
    start: int             # first frame
    end: int               # one past the last frame

    def describe(self, rate: int, total: int) -> str:
        if self.kind == "end marker":
            return "the end marker (a click on the very last sample)"
        ms = (self.end - self.start) * 1000.0 / rate
        before = (total - self.start) * 1000.0 / rate
        return f"a {ms:.0f} ms burst starting {before:.0f} ms before the end"


def sound_end(x: np.ndarray) -> int:
    """Where the recording stops and constant filler begins (its length when there is none)."""
    mono = x if x.ndim == 1 else x[:, 0]
    n = len(mono)
    if n < 2:
        return n
    differs = np.flatnonzero(mono != mono[-1])
    if not len(differs):
        return 0
    last = int(differs[-1]) + 1
    return last if n - last >= 8 else n


def find(x: np.ndarray, rate: int) -> list[Glitch]:
    """Glitches at the end of int16 audio shaped (frames,) or (frames, channels), as stored."""
    if rate <= 0 or len(x) < 64:
        return []
    a = np.abs(x.astype(np.int32))
    mono = a if a.ndim == 1 else a.max(axis=1)
    signed = x if x.ndim == 1 else x[:, 0]
    out: list[Glitch] = []
    end = sound_end(signed)
    if end < 64:
        return []

    # ---- end marker: up to a few huge samples straight after near-silence
    k = 0
    while k < SPIKE_SAMPLES and mono[end - 1 - k] >= SPIKE_LEVEL:
        k += 1
    if k:
        lead = mono[max(0, end - k - int(0.01 * rate) - 1):end - k]
        if len(lead) and float(np.sqrt((lead.astype(np.float64) ** 2).mean())) * 20 <= float(mono[end - k:end].max()):
            out.append(Glitch("end marker", end - k, end))
            end -= k

    # ---- burst: a short island of sound inside the last half second
    block = max(int(_BLOCK_S * rate), 8)
    count = min(int(BURST_WINDOW_S * rate), end) // block
    if count >= 8:
        start = end - count * block
        level = np.sqrt((mono[start:end].astype(np.float64).reshape(count, block) ** 2).mean(axis=1))
        peak = float(level.max())
        if peak >= BURST_MIN_LEVEL:
            loud = level >= 0.1 * peak
            idx = np.flatnonzero(loud)
            last = int(idx[-1])
            first = last
            while first > 0 and (loud[first - 1] or (first > 1 and loud[first - 2])):
                first -= 1                              # one quiet block inside a burst does not split it
            after = count - 1 - last
            before = 0
            while first - 1 - before >= 0 and not loud[first - 1 - before]:
                before += 1
            length = last - first + 1
            if (length * block <= BURST_MAX_S * rate and after * block >= GAP_AFTER_S * rate
                    and before * block >= GAP_BEFORE_S * rate
                    and float(level[first:last + 1].max()) >= BURST_MIN_LEVEL):
                out.append(Glitch("burst", start + first * block, start + (last + 1) * block))
    return sorted(out, key=lambda g: g.start)


def remove(x: np.ndarray, rate: int) -> tuple[np.ndarray, list[Glitch]]:
    """Silence what find() reports. Returns the audio (the same object when nothing was found) and the list."""
    found = find(x, rate)
    if not found:
        return x, found
    y = x.copy()
    for g in found:
        y[g.start:g.end] = 0
    return y, found
