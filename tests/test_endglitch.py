# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""The glitch at the end: an end-marker click and a stray burst after the sound has gone quiet."""
import numpy as np

from audiochip import endglitch
from audiochip.collection import build, end_glitches, track_audio
from audiochip.rate import COMMON_RATES, MENU_RATES, STANDARD_RATES
from test_tone import _mulaw_inv_bytes

RATE = 32000


def sound(seconds=1.0, level=6000, seed=2):
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    return (level * np.sin(2 * np.pi * 300 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
            + rng.normal(0, 40, n)).astype(np.int16)


def hush(seconds, seed=4):
    return np.random.default_rng(seed).normal(0, 30, int(seconds * RATE)).astype(np.int16)


def test_end_marker_is_found_and_silenced():
    x = np.concatenate([sound(), hush(0.2), np.array([-32124], dtype=np.int16)])
    found = endglitch.find(x, RATE)
    assert [(g.kind, g.start, g.end) for g in found] == [("end marker", len(x) - 1, len(x))]
    y, _ = endglitch.remove(x, RATE)
    assert y[-1] == 0 and np.array_equal(y[:-1], x[:-1]) and len(y) == len(x)
    padded = np.concatenate([x, np.zeros(5000, dtype=np.int16)])            # followed by blank filler
    assert [(g.kind, g.start) for g in endglitch.find(padded, RATE)] == [("end marker", len(x) - 1)]


def test_stray_burst_after_silence_is_found():
    burst = sound(0.065, level=5000, seed=9)
    x = np.concatenate([sound(), hush(0.08), burst, hush(0.05), np.array([-32124], dtype=np.int16)])
    kinds = [g.kind for g in endglitch.find(x, RATE)]
    assert kinds == ["burst", "end marker"]
    g = endglitch.find(x, RATE)[0]
    at = len(sound()) + len(hush(0.08))
    assert abs(g.start - at) <= 320 and abs(g.end - (at + len(burst))) <= 320
    y, _ = endglitch.remove(x, RATE)
    assert np.abs(y[g.start:g.end]).max() == 0 and np.array_equal(y[:g.start], x[:g.start])
    assert "65 ms burst" in g.describe(RATE, len(x)) or "70 ms burst" in g.describe(RATE, len(x))


def test_real_sound_is_never_touched():
    assert endglitch.find(sound(), RATE) == []                               # runs to the end
    assert endglitch.find(np.concatenate([sound(), hush(0.3)]), RATE) == []  # fades to quiet
    long_tail = np.concatenate([sound(), hush(0.1), sound(0.4, seed=5), hush(0.05)])
    assert endglitch.find(long_tail, RATE) == []                             # a last word, not a blip
    loud_end = np.concatenate([sound(), np.array([30000], dtype=np.int16)])
    assert endglitch.find(loud_end, RATE) == []                              # a peak inside loud sound
    stereo = np.stack([sound(), sound(seed=3)], axis=1)
    y, found = endglitch.remove(stereo, RATE)
    assert found == [] and y is stereo
    assert endglitch.find(np.zeros(10, dtype=np.int16), RATE) == [] and endglitch.find(sound(), 0) == []


def test_whole_program_removes_it_only_when_asked(tmp_path):
    x = np.concatenate([sound(3.0), hush(0.08), sound(0.065, level=5000, seed=9), hush(0.05)])
    (tmp_path / "a.bin").write_bytes(_mulaw_inv_bytes(x) + b"\xff" + b"\x00" * 4000)
    coll = build([tmp_path])
    t = coll.tracks[0]
    assert coll.hyp.codec == "mulaw_inv" and coll.end_glitch is False
    stored = track_audio(coll, t, tone="")
    assert abs(int(stored[len(x), 0])) > 30000                                # the marker is a full-volume spike
    plain = track_audio(coll, t)
    coll.end_glitch = True
    clean = track_audio(coll, t)
    words = end_glitches(coll, t)
    assert len(words) == 2 and "burst" in words[0] and "end marker" in words[1]
    assert clean.shape == plain.shape and clean[len(x), 0] == 0
    assert np.array_equal(track_audio(coll, t, tone=""), stored)              # the stored values stay available
    assert np.array_equal(clean[:len(sound(3.0))], plain[:len(sound(3.0))])   # nothing before the glitch changes


def test_extra_speeds_are_offered_but_do_not_sway_the_estimate():
    assert 34000 in MENU_RATES and 36000 in MENU_RATES and list(MENU_RATES) == sorted(MENU_RATES)
    assert 34000 not in STANDARD_RATES and 36000 not in STANDARD_RATES and 34000 not in COMMON_RATES
    assert set(STANDARD_RATES) < set(MENU_RATES)
