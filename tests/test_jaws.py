# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Regression against the real Jaws 93 EPROM set and the WAV hashes from the original conversion.

Skipped unless AUDIOCHIP_JAWS_DIR (the extracted archive) and AUDIOCHIP_JAWS_MANIFEST are set.
"""
import hashlib
import json
import os
from pathlib import Path

import pytest

from audiochip.codecs import Hypothesis, decode
from audiochip.collection import build, track_audio
from audiochip.export import wav_bytes

ROOT = os.environ.get("AUDIOCHIP_JAWS_DIR")
MANIFEST = os.environ.get("AUDIOCHIP_JAWS_MANIFEST")
pytestmark = pytest.mark.skipif(not (ROOT and MANIFEST), reason="Jaws test data not configured")
MULAW = Hypothesis("mulaw_inv")


@pytest.fixture(scope="module")
def manifest():
    return json.loads(Path(MANIFEST).read_text())["files"]


@pytest.fixture(scope="module")
def coll():
    return build([ROOT])


def test_every_single_chip_wav_hash_is_reproduced(manifest):
    entries = [e for e in manifest if e["wav"].startswith("Individual") and "HEX" not in e["source"]]
    assert len(entries) == 72
    for e in entries:
        data = (Path(ROOT) / e["source"].replace("\\", "/")).read_bytes()
        assert hashlib.sha256(wav_bytes(decode(data, MULAW), 32000)).hexdigest() == e["wav_sha256"], e["source"]


def test_detection_is_unaided_and_confident(coll):
    assert coll.hyp == MULAW and coll.detection.confidence == "high"
    assert not any(t.hyp_override for t in coll.tracks)


def test_speed_estimate_puts_32k_first(coll):
    assert coll.rate_estimate.informed and coll.rate == 32000
    assert 32000 in coll.rate_estimate.top(3)


def test_every_joined_track_hash_is_reproduced(coll, manifest):
    joined = {Path(e["wav"]).stem: e for e in manifest if e["wav"].startswith("Continuous")}
    assert len(joined) == 13 == len(coll.tracks)
    for t in coll.tracks:
        e = joined[t.name]
        assert " + ".join(c.name for c in t.members) == e["source"], t.name
        got = hashlib.sha256(wav_bytes(track_audio(coll, t, trim=False, tone=""), 32000)).hexdigest()
        assert got == e["wav_sha256"], t.name


def test_copies_are_left_out(coll):
    roles = {(t.name, c.name): c.role for t in coll.tracks for c in t.chips}
    assert roles[("Scene 1 Dialog", "combined.bin")] == "prejoined"
    assert roles[("Scene 5 Music", "1 16 bits.BIN")] == "duplicate"
    assert roles[("Show Engine", "4 non flash.BIN")] == "duplicate"
    assert roles[("Scene 3 Music", "1.HEX")] == "duplicate"
    assert not any(t.warnings for t in coll.tracks), [t.warnings for t in coll.tracks if t.warnings]


def test_stored_steps_are_recognised_and_added_up(coll):
    """These chips hold the step between samples: played as stored they are tinny (measured 13 dB
    more treble than low-mid). The app must notice and rebuild the sound without being told."""
    from audiochip import tone
    assert coll.tone == coll.tone_suggested == "delta" and coll.tone_source == "auto"
    t = next(t for t in coll.tracks if t.name == "Scene 1 Music")
    stored, heard = track_audio(coll, t, tone=""), track_audio(coll, t)
    assert heard.shape == stored.shape and heard.dtype == stored.dtype
    before, after = tone.measure(stored[:, 0], 32000), tone.measure(heard[:, 0], 32000)
    assert before.bright and before.tilt_db > 8 and not after.bright and after.tilt_db < before.tilt_db - 15


def test_end_glitch_removal_on_the_real_chips(coll):
    """Every track ends 00 00 FF: the FF is a stop marker that decodes to a full-volume click.
    The four dialog tracks also carry the same 65 ms burst after the speech has ended."""
    from audiochip.collection import end_glitches
    try:
        coll.end_glitch = True
        for t in coll.tracks:
            words = end_glitches(coll, t)
            assert words and "end marker" in words[-1], t.name
            assert ("burst" in words[0]) == ("Dialog" in t.name), (t.name, words)
            if "Dialog" in t.name:
                assert "65 ms burst" in words[0]
                ms = int(words[0].split("starting ")[1].split(" ms")[0])
                assert 90 <= ms <= 170, words[0]              # measured from the end of the sound, not the filler
            stored, clean = track_audio(coll, t, trim=True, tone=""), track_audio(coll, t, trim=True)
            assert abs(int(stored[-1, 0])) > 30000 and len(clean) == len(stored)
            assert abs(int(clean[-1, 0])) < 2000                      # no click left at the end
    finally:
        coll.end_glitch = False
