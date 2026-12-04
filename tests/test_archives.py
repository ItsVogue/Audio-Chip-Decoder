# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Dumps inside .zip and .7z files open like dumps in a folder."""
import io
import zipfile

import py7zr
import pytest

from audiochip import ingest
from audiochip.collection import build, track_audio
from audiochip.ingest import DumpError, read_archive
from conftest import encode


def _pack(path, files):
    if path.suffix == ".7z":
        with py7zr.SevenZipFile(path, "w") as z:
            for name, data in files.items():
                z.writef(io.BytesIO(data), name)
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)


@pytest.mark.parametrize("ext", [".zip", ".7z"])
def test_a_compressed_set_decodes_exactly_like_the_folder(tmp_path, voice, music, ext):
    files = {}
    for name, sig in (("Dialog", voice), ("Music", music)):
        body = encode(sig, "mulaw_inv")[:60000]
        for i in range(3):
            files[f"{name}/{i + 1}.bin"] = body[i * 20000:(i + 1) * 20000]
    files["readme.txt"] = b"not a dump"
    files["__MACOSX/Dialog/._1.bin"] = b"clutter"
    for name, data in files.items():
        if name.endswith(".bin") and not name.startswith("__"):
            (tmp_path / "loose" / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "loose" / name).write_bytes(data)
    _pack(tmp_path / f"set{ext}", files)
    loose, packed = build([tmp_path / "loose"]), build([tmp_path / f"set{ext}"])
    assert not packed.errors
    assert [t.name for t in packed.tracks] == [t.name for t in loose.tracks] == ["Dialog", "Music"]
    assert packed.hyp == loose.hyp and packed.rate == loose.rate
    for a, b in zip(packed.tracks, loose.tracks):
        assert [c.name for c in a.members] == [c.name for c in b.members]
        assert (track_audio(packed, a) == track_audio(loose, b)).all()
    assert str(packed.tracks[0].members[0].dump.path).startswith(str(tmp_path / f"set{ext}"))


def test_files_at_the_top_take_the_name_of_the_compressed_file(tmp_path, voice):
    _pack(tmp_path / "Lobby board.zip", {"1.bin": encode(voice, "u8")[:20000], "2.HEX": b":00000001FF\r\n"})
    coll = build([tmp_path])                                   # found while scanning a folder, too
    assert [t.name for t in coll.tracks] == ["Lobby board"]
    assert any("2.HEX" in str(p) for p, _ in coll.errors)       # the empty HEX is reported, not fatal


def test_bad_compressed_files_are_reported_not_fatal(tmp_path, voice):
    (tmp_path / "broken.zip").write_bytes(b"PK\x03\x04 this is not a zip")
    (tmp_path / "broken.7z").write_bytes(b"7z\xbc\xaf\x27\x1c" + b"\x00" * 64)
    _pack(tmp_path / "photos.zip", {"a.jpg": b"x" * 100})
    (tmp_path / "ok.bin").write_bytes(encode(voice, "u8")[:20000])
    coll = build([tmp_path])
    assert len(coll.chips) == 1
    assert sorted(p.name for p, _ in coll.errors) == ["broken.7z", "broken.zip"]     # photos.zip is just skipped
    assert all("damaged" in why for _, why in coll.errors)
    named = build([tmp_path / "photos.zip"])                    # picked by name: say why nothing opened
    assert [why for _, why in named.errors] == ["it holds no chip dump files"]


def test_password_and_oversize_are_refused_plainly(tmp_path, monkeypatch):
    with py7zr.SevenZipFile(tmp_path / "locked.7z", "w", password="secret") as z:
        z.writef(io.BytesIO(b"\x01" * 5000), "a.bin")
    with pytest.raises(DumpError, match="password"):
        read_archive(tmp_path / "locked.7z")
    _pack(tmp_path / "big.zip", {"a.bin": b"\x00" * 300000, "b.bin": b"\x01" * 300000})
    _pack(tmp_path / "big.7z", {"a.bin": b"\x00" * 300000, "b.bin": b"\x01" * 300000})
    monkeypatch.setattr(ingest, "ARCHIVE_MAX_TOTAL", 500000)
    for name in ("big.zip", "big.7z"):
        with pytest.raises(DumpError, match="1 GB"):
            read_archive(tmp_path / name)
    monkeypatch.setattr(ingest, "ARCHIVE_MAX_FILE", 100000)
    with pytest.raises(DumpError, match="256 MB"):
        read_archive(tmp_path / "big.zip")


def test_names_that_try_to_climb_out_stay_inside(tmp_path):
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as z:
        z.writestr("../../outside.bin", b"\x05" * 3000)
        z.writestr("C:/Windows/x.bin", b"\x06" * 3000)
    got = read_archive(tmp_path / "evil.zip")
    assert len(got) == 2
    for path, _ in got:
        assert (tmp_path / "evil.zip") in path.parents and ".." not in path.parts
    assert not (tmp_path.parent / "outside.bin").exists()       # nothing is ever written to disk
