# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Tone correction: chips that hold the step between samples instead of the sound."""
import numpy as np
import pytest

from audiochip import tone
from audiochip.collection import build, track_audio


def natural(seconds=4.0, rate=32000, seed=3):
    """Sound shaped like real recordings: most of the energy low, falling away towards the treble."""
    rng = np.random.default_rng(seed)
    n = int(seconds * rate)
    f = np.fft.rfftfreq(n, 1.0 / rate)
    shape = 1.0 / np.maximum(f, 60.0)                       # falls 6 dB per octave above 60 Hz
    shape[f < 40] = 0
    x = np.fft.irfft(np.fft.rfft(rng.normal(size=n)) * shape, n)
    t = np.arange(n) / rate
    x += 0.4 * x.std() * np.sin(2 * np.pi * 220 * t) * (np.sin(2 * np.pi * 1.5 * t) > 0)
    return x / np.abs(x).max()


def as_steps(x):
    """What such a board stores: the step from each sample to the next."""
    d = np.diff(x, prepend=0.0)
    return np.round(d / np.abs(d).max() * 30000).astype(np.int16)


def test_adding_up_is_exact():
    x = np.random.default_rng(1).integers(-2000, 2000, 20000).astype(np.int16)
    want, s = np.zeros(len(x)), 0.0
    for i, v in enumerate(x):
        s = s * tone.DELTA_KEEP + float(v)
        want[i] = s
    got = tone.apply(x, 0, "delta")                         # needs no playback speed
    scale = min(1.0, 32767.0 / np.abs(want * tone.DELTA_GAIN).max())
    assert np.abs(got - want * tone.DELTA_GAIN * scale).max() <= 0.51
    assert got.dtype == np.int16 and got.shape == x.shape


def test_steps_are_recognised_and_the_sound_comes_back():
    x = natural()
    stored = as_steps(x)
    assert tone.measure(stored, 32000).bright
    curve, why = tone.suggest([tone.measure(stored, 32000)], "companded8")
    assert curve == "delta" and "tinny" in why
    back = tone.apply(stored, 32000, curve).astype(float)
    def above(sig, hz=300.0):                               # the leak only touches the very lowest part
        s = np.fft.rfft(sig)
        s[np.fft.rfftfreq(len(sig), 1.0 / 32000) < hz] = 0
        return np.fft.irfft(s, len(sig))
    assert np.corrcoef(above(x)[4000:-4000], above(back)[4000:-4000])[0, 1] > 0.99
    assert not tone.measure(back, 32000).bright


def test_natural_sound_is_left_alone():
    x = (natural(seed=8) * 20000).astype(np.int16)
    e = tone.measure(x, 32000)
    assert e.measured and not e.bright and e.tilt_db < -10
    assert tone.suggest([e], "linear8")[0] == ""
    assert tone.suggest([tone.measure(as_steps(natural()), 32000)], "adpcm")[0] == ""      # coded formats: never
    assert not tone.measure(x[::4], 8000).measured                                        # too narrow to judge


@pytest.mark.parametrize("curve", ["j17", "50us", "75us", "cd"])
def test_standard_curves_cut_treble_and_keep_the_reference(curve):
    rate, n = 32000, 32000
    t = np.arange(n) / rate
    def level(freq):
        y = tone.apply((8000 * np.sin(2 * np.pi * freq * t)).astype(np.int16), rate, curve).astype(float)
        return 20 * np.log10(y[2000:-2000].std() / (8000 / np.sqrt(2)))
    assert abs(level(800)) < 0.2
    assert level(8000) < level(800) - 3
    if curve == "j17":
        assert level(100) - level(12000) == pytest.approx(18.0, abs=1.5)


def test_never_clips_and_keeps_shape():
    x = np.full((50000, 2), 20000, dtype=np.int16)          # steps that keep climbing
    y = tone.apply(x, 32000, "delta")
    assert y.shape == x.shape and y.dtype == np.int16 and np.abs(y.astype(int)).max() <= 32767
    assert tone.apply(x, 32000, "") is x and tone.apply(x, 32000, "nonsense") is x


def test_filler_after_the_sound_does_not_upset_the_result():
    """Unprogrammed bytes decode to one large value repeated. Added up as steps that would swamp the sound."""
    stored = as_steps(natural(seconds=2))
    padded = np.concatenate([stored, np.full(40000, -32124, dtype=np.int16)])
    alone, both = tone.apply(stored, 32000, "delta"), tone.apply(padded, 32000, "delta")
    assert np.array_equal(both[:len(stored)], alone)
    assert np.abs(both[len(stored) + 2000:].astype(int)).max() < 50          # dies away to silence


def _mulaw_inv_bytes(x):
    from audiochip.codecs import Hypothesis, decode
    table = decode(bytes(range(256)), Hypothesis("mulaw_inv"))[:, 0].astype(int)
    order = np.argsort(table)
    idx = np.clip(np.searchsorted(table[order], x), 0, 255)
    return bytes(order[idx].astype(np.uint8))


def test_whole_program_corrects_a_stored_steps_chip(tmp_path):
    (tmp_path / "chip.bin").write_bytes(_mulaw_inv_bytes(as_steps(natural(seconds=6))))
    coll = build([tmp_path])
    assert coll.tone == "delta" and coll.tone_source == "auto" and "tinny" in coll.tone_reason
    t = coll.tracks[0]
    stored, heard = track_audio(coll, t, tone=""), track_audio(coll, t)
    assert tone.measure(stored[:, 0], 32000).bright and not tone.measure(heard[:, 0], 32000).bright
    coll.tone, coll.tone_source = "", "user"                 # the user can always hear it as stored
    assert np.array_equal(track_audio(coll, t), stored)
    t.tone_override = "delta"
    assert np.array_equal(track_audio(coll, t), heard)


def test_whole_program_leaves_a_normal_chip_alone(tmp_path):
    x = ((natural(seconds=6, seed=5) * 100) + 128).clip(0, 255).astype(np.uint8)
    (tmp_path / "chip.bin").write_bytes(bytes(x))
    coll = build([tmp_path])
    assert coll.tone == "" and coll.tone_suggested == ""
