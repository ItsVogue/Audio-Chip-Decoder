# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Group dumps into tracks, put chips in order, and hold the decode settings.

A collection is everything the user opened. Each folder is one track; the
dumps in it are the chips of that track, in playing order.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

from .codecs import CODECS, Hypothesis, decode, is_structured, render
from .detect import Detection, combine, detect
from .ingest import Dump, DumpError, NoDumpsInside, is_archive, is_dump_candidate, load_dump, read_archive
from .rate import RateEstimate, RateEvidence, RateGuess, estimate, measure
from .structure import Structure, analyse_structure

Progress = Callable[[int, int, str], None]
RATE_BYTES = 4 << 20          # speed evidence is gathered from at most this much of each dump


@dataclass
class Chip:
    dump: Dump
    structure: Structure
    detection: Detection
    role: str = "chip"            # "chip" | "duplicate" | "prejoined" | "blank"
    role_note: str = ""
    rate_evidence: RateEvidence | None = None

    @property
    def name(self) -> str:
        return self.dump.name

    @property
    def in_track(self) -> bool:
        return self.role == "chip"


@dataclass
class Track:
    name: str
    folder: Path
    chips: list[Chip] = field(default_factory=list)        # playing order; non-members at the end
    detection: Detection = field(default_factory=Detection)
    warnings: list[str] = field(default_factory=list)
    order_basis: str = ""
    hyp_override: Hypothesis | None = None
    rate_override: int | None = None
    override_auto: bool = False          # the override came from detection, not from the user
    rate_stated: int = 0                 # playback speed carried by the chip format itself, if any
    rate_confirmed: bool = False         # this track's own speed was set by ear
    tone_override: str | None = None     # this track's own tone correction ("" = none); None follows the collection

    @property
    def members(self) -> list[Chip]:
        return [c for c in self.chips if c.in_track]

    def joined_bytes(self) -> bytes:
        return b"".join(c.dump.data for c in self.members)


@dataclass
class Collection:
    tracks: list[Track] = field(default_factory=list)
    detection: Detection = field(default_factory=Detection)
    rate_estimate: RateEstimate = field(default_factory=RateEstimate)
    hyp: Hypothesis | None = None          # collection-wide reading
    rate: int = 0                          # collection-wide playback speed
    rate_confirmed: bool = False           # True once the user (or a profile) has set the speed
    hyp_source: str = "auto"               # "auto" | "user" | "profile"
    errors: list[tuple[Path, str]] = field(default_factory=list)
    end_glitch: bool = False               # silence the end marker and any stray burst at the end (endglitch.py)
    tone: str = ""                         # tone correction in force: "" (as stored) or a curve from tone.CURVES
    tone_source: str = "auto"              # "auto" | "user" | "profile"
    tone_suggested: str = ""               # what the measurement points to
    tone_reason: str = ""                  # plain-language explanation of the measurement

    # ---- settings in force for a track
    def hyp_for(self, track: Track) -> Hypothesis | None:
        return track.hyp_override or self.hyp

    def rate_for(self, track: Track) -> int:
        return track.rate_override or track.rate_stated or self.rate

    def tone_for(self, track: Track | None) -> str:
        """Tone correction for a track. Formats with a layout of their own are never corrected."""
        hyp = self.hyp_for(track) if track is not None else self.hyp
        if hyp is None or is_structured(hyp):
            return ""
        if track is not None and track.tone_override is not None:
            return track.tone_override
        return self.tone

    @property
    def chips(self) -> list[Chip]:
        return [c for t in self.tracks for c in t.chips]


# ------------------------------------------------------------------ gathering
def gather(paths: Iterable[str | Path]) -> list[Path]:
    """Expand files and folders into a list of dump files and compressed files, in a stable order."""
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        p = Path(p)
        found = ([p] if p.is_file()
                 else sorted(q for q in p.rglob("*") if is_dump_candidate(q) or is_archive(q)) if p.is_dir() else [])
        for q in found:
            r = q.resolve()
            if r not in seen:
                seen.add(r)
                out.append(q)
    return out


def _unpack(files: list[Path], errors: list[tuple[Path, str]], progress: Progress | None,
            named: set[Path] = frozenset()) -> list[tuple[Path, bytes | None]]:
    """Replace each .zip or .7z by the dump files inside it, shown as if it were a folder.
    A compressed file with no dumps in it is reported only if the user picked it by name."""
    out: list[tuple[Path, bytes | None]] = []
    for f in files:
        if not is_archive(f):
            out.append((f, None))
            continue
        if progress:
            progress(0, 0, f"Opening {f.name}")
        try:
            out.extend(read_archive(f))
        except NoDumpsInside as e:
            if f.resolve() in named:
                errors.append((f, str(e)))
        except DumpError as e:
            errors.append((f, str(e)))
    return out


# ------------------------------------------------------------------- ordering
def _numbers(stem: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", stem)]


def _order(chips: list[Chip]) -> tuple[list[Chip], str]:
    """Order chips by the number in their file names.

    Tries the last number in each name, then the first, and uses whichever
    gives every chip a different value. Falls back to alphabetical order.
    """
    if len(chips) < 2:
        return chips, "single dump"
    nums = [_numbers(Path(c.name).stem) for c in chips]
    best = None
    for label, pick in (("the last number in each file name", -1), ("the first number in each file name", 0)):
        if all(nums):
            vals = [n[pick] for n in nums]
            if len(set(vals)) == len(vals):
                span = max(vals) - min(vals)
                if best is None or span < best[0]:
                    best = (span, label, vals)
    if best:
        _, label, vals = best
        return [c for _, c in sorted(zip(vals, chips), key=lambda t: t[0])], label
    return sorted(chips, key=lambda c: c.name.lower()), "alphabetical order (no usable numbers in the file names)"


def _assign_roles(chips: list[Chip]) -> None:
    for c in chips:
        if c.structure.blank:
            c.role, c.role_note = "blank", "Every byte is the same: blank chip or no contact when it was read."
    # identical content: keep the dump with the shortest name
    by_hash: dict[str, list[Chip]] = {}
    for c in chips:
        if c.role == "chip":
            by_hash.setdefault(c.dump.sha256, []).append(c)
    for group in by_hash.values():
        group.sort(key=lambda c: (len(c.name), c.name.lower()))
        for dup in group[1:]:
            dup.role, dup.role_note = "duplicate", f"Identical to {group[0].name}."


def _find_prejoined(chips: list[Chip]) -> None:
    """A dump that is exactly the other chips joined in order is a copy, not a chip."""
    members = [c for c in chips if c.role == "chip"]
    if len(members) < 3:
        return
    for cand in members:
        others, _ = _order([c for c in members if c is not cand])
        if sum(c.dump.size for c in others) == cand.dump.size and \
                b"".join(c.dump.data for c in others) == cand.dump.data:
            cand.role = "prejoined"
            cand.role_note = f"Exactly the other {len(others)} chips joined in order; kept out of the track."
            return


def _check_order(track: Track) -> None:
    m = track.members
    if len(m) < 2:
        return
    for i, c in enumerate(m):
        if c.structure.has_end_padding and i != len(m) - 1:
            track.warnings.append(f"{c.name} ends in {c.structure.trail_len:,} bytes of padding but is not the "
                                  "last chip. Check the chip order.")
        if c.structure.has_start_marker and i != 0:
            track.warnings.append(f"{c.name} starts with a zero marker like a first chip, but is number {i + 1}. "
                                  "Check the chip order.")
    sizes = {c.dump.size for c in m}
    if len(sizes) > 1:
        track.warnings.append("The chips are not all the same size: " + ", ".join(f"{s:,}" for s in sorted(sizes))
                              + " bytes.")
    for c in m:
        if c.structure.repeat_of:
            track.warnings.append(f"{c.name} repeats itself every {c.structure.repeat_of:,} bytes. "
                                  "It was probably read as a larger chip than it is.")


# ------------------------------------------------------------------- building
def build(paths: Iterable[str | Path], progress: Progress | None = None) -> Collection:
    """Load, analyse and organise dumps. This is the whole automatic pipeline."""
    coll = Collection()
    paths = list(paths)
    named = {Path(p).resolve() for p in paths if Path(p).is_file()}
    files = _unpack(gather(paths), coll.errors, progress, named)
    by_folder: dict[Path, list[Chip]] = {}
    total = len(files)
    for i, (f, raw) in enumerate(files):
        if progress:
            progress(i, total, f"Analysing {f.name}")
        try:
            dump = load_dump(f, raw)
        except DumpError as e:
            coll.errors.append((f, str(e)))
            continue
        st = analyse_structure(dump.data)
        det = detect(dump.data, st)
        by_folder.setdefault(f.parent, []).append(Chip(dump, st, det))

    for folder in sorted(by_folder, key=lambda p: str(p).lower()):
        chips = by_folder[folder]
        _assign_roles(chips)
        _find_prejoined(chips)
        members, basis = _order([c for c in chips if c.role == "chip"])
        rest = sorted((c for c in chips if c.role != "chip"), key=lambda c: c.name.lower())
        shown = folder.stem if folder.suffix.lower() in (".zip", ".7z") else folder.name
        track = Track(shown or str(folder), folder, members + rest, order_basis=basis)
        track.detection = combine([c.detection for c in members],
                                  [c.structure.content_end - c.structure.content_start for c in members])
        _check_order(track)
        coll.tracks.append(track)

    if progress:
        progress(total, total, "Pooling the evidence")
    _decide(coll)
    return coll


def _decide(coll: Collection) -> None:
    """Choose the collection-wide reading and speed from the pooled evidence."""
    members = [c for t in coll.tracks for c in t.members]
    coll.detection = combine([c.detection for c in members],
                             [c.structure.content_end - c.structure.content_start for c in members])
    best = coll.detection.best
    coll.hyp = best.hyp if best and coll.detection.confidence != "none" else None
    coll.hyp_source = "auto"
    # A track that clearly disagrees with the rest came from different equipment.
    for t in coll.tracks:
        tb = t.detection.best
        if (coll.hyp and tb and t.detection.confidence == "high" and tb.hyp != coll.hyp
                and not tb.hyp.is_twin_of(coll.hyp)):
            t.hyp_override = tb.hyp
            t.override_auto = True
            t.warnings.append(f"This track decodes best as {tb.hyp.label()}, unlike the rest of the collection. "
                              "It has been given its own setting.")
    measure_rates(coll)


def measure_rates(coll: Collection) -> None:
    """(Re)gather speed evidence under the readings now in force."""
    evidence = []
    for t in coll.tracks:
        t.rate_stated = _stated_rate(t, coll.hyp_for(t))
    # with the collection-wide reading in a format that states its speed, nothing needs estimating
    stated = next((t.rate_stated for t in coll.tracks if t.rate_stated and not t.hyp_override), 0) \
        if is_structured(coll.hyp) else 0
    for t in coll.tracks:
        hyp = coll.hyp_for(t)
        for c in t.members:
            if stated or t.rate_stated or hyp is None or CODECS[hyp.codec].family in ("adpcm", "delta") and c.dump.size > 1 << 18:
                c.rate_evidence = None
                continue
            end = min(c.structure.content_end, c.structure.content_start + RATE_BYTES)
            x = decode(c.dump.data[c.structure.content_start:end], hyp)
            c.rate_evidence = measure(x.mean(axis=1)) if len(x) else None
            if c.rate_evidence:
                evidence.append(c.rate_evidence)
    if stated:
        name = CODECS[coll.hyp.codec].name
        coll.rate_estimate = RateEstimate(
            [RateGuess(stated, 1.0)], informed=True, fixed=True,
            reason=f"The {name} format sets its own speed: {stated:,} Hz. Nothing needs estimating. "
                   "If the board ran the chip from a non-standard clock, the real speed scales with it.")
        if not coll.rate_confirmed:
            coll.rate = stated
        return
    coll.rate_estimate = estimate(evidence)
    if not coll.rate_confirmed:
        coll.rate = coll.rate_estimate.best
    measure_tone(coll)


def measure_tone(coll: Collection) -> None:
    """Check whether the chips hold the sound itself or the steps between samples (see tone.py)."""
    from . import tone
    hyp = coll.hyp
    coll.tone_suggested, coll.tone_reason = "", ""
    if (hyp is not None and not is_structured(hyp) and coll.rate
            and CODECS[hyp.codec].family in tone.FAMILIES):
        evidence = []
        for t in coll.tracks:
            if t.hyp_override:
                continue
            for c in t.members:
                end = min(c.structure.content_end, c.structure.content_start + RATE_BYTES)
                x = decode(c.dump.data[c.structure.content_start:end], hyp)
                if len(x):
                    evidence.append(tone.measure(x.mean(axis=1), coll.rate))
        coll.tone_suggested, coll.tone_reason = tone.suggest(evidence, CODECS[hyp.codec].family)
    if coll.tone_source == "auto":
        coll.tone = coll.tone_suggested


def decode_cost(coll: Collection, tracks: list[Track] | None = None) -> float:
    """Estimated seconds of decoding still to do before the given tracks can be shown."""
    from .codecs import decode_seconds, is_cached
    total = 0.0
    for t in (tracks if tracks is not None else coll.tracks):
        hyp = coll.hyp_for(t)
        if hyp is None or not t.members:
            continue
        if is_structured(hyp):
            total += sum(decode_seconds(hyp, c.dump.size) for c in t.members if not is_cached(c.dump.data, hyp))
        else:
            data = t.joined_bytes()
            if not is_cached(data, hyp):
                total += decode_seconds(hyp, len(data))
    return total


def warm(coll: Collection, progress=None, remeasure: bool = True) -> None:
    """Do every slow decode the window is about to ask for, so that it can be done off the UI thread.

    The results stay in the decode cache; the window's own calls then return at once.
    """
    from .codecs import check_cancel
    jobs = []
    for t in coll.tracks:
        hyp = coll.hyp_for(t)
        if hyp is None or not t.members:
            continue
        if is_structured(hyp):
            jobs += [(t, c, hyp) for c in t.members]
        else:
            jobs.append((t, None, hyp))
    for i, (t, c, hyp) in enumerate(jobs):
        check_cancel()
        if progress:
            progress(i, len(jobs), f"Decoding {t.name}" + (f" / {c.name}" if c is not None else ""))
        if c is not None:
            render(c.dump.data, hyp)
        else:
            track_audio(coll, t)
    check_cancel()
    if remeasure:
        if progress:
            progress(len(jobs), len(jobs), "Measuring the speed")
        measure_rates(coll)


def _stated_rate(track: Track, hyp: Hypothesis | None) -> int:
    """Playback speed carried by the format itself, or 0."""
    if not is_structured(hyp):
        return 0
    for c in track.members:
        r = render(c.dump.data, hyp)
        if r.rate and len(r.samples):
            return int(r.rate)
    return 0


# ------------------------------------------------------------------- decoding
def _toned(coll: Collection, track: Track, x: np.ndarray, hyp: Hypothesis, tone: str | None,
           at_end: bool = True) -> np.ndarray:
    """Apply the end-glitch removal and tone correction in force (tone "" asks for the stored values,
    untouched). ``at_end`` says the audio runs to the end of the track."""
    if hyp != coll.hyp_for(track):               # a reading being tried out is heard as it is
        return x
    if coll.end_glitch and at_end and tone is None:
        from .endglitch import remove
        x, _ = remove(x, coll.rate_for(track))
    curve = coll.tone_for(track) if tone is None else tone
    if not curve:
        return x
    from .tone import apply
    return apply(x, coll.rate_for(track), curve)


def chip_audio(coll: Collection, track: Track, chip: Chip, trim: bool = False,
               hyp: Hypothesis | None = None, tone: str | None = None) -> np.ndarray:
    hyp = hyp or coll.hyp_for(track)
    data = chip.dump.data
    if trim and chip.structure.has_end_padding:
        data = data[: chip.structure.content_end]
    return _toned(coll, track, decode(data, hyp), hyp, tone,
                  at_end=bool(track.members) and chip is track.members[-1])


def track_audio(coll: Collection, track: Track, trim: bool = False,
                hyp: Hypothesis | None = None, tone: str | None = None) -> np.ndarray:
    """Join the member chips byte for byte, then decode, so nothing is lost at the joins."""
    hyp = hyp or coll.hyp_for(track)
    members = track.members
    if not members:
        return np.zeros((0, hyp.channels), dtype=np.int16)
    if is_structured(hyp):
        # each chip carries its own index, so each is decoded on its own and the results joined
        parts = []
        for c in members:
            x = decode(c.dump.data, hyp)
            if len(x) and (not parts or x.shape[1] == parts[0].shape[1]):
                gap = np.zeros((2000, x.shape[1]), dtype=np.int16)
                parts += ([gap] if parts else []) + [x]
        return np.concatenate(parts) if parts else np.zeros((0, 1), dtype=np.int16)
    data = track.joined_bytes()
    last = members[-1]
    if trim and last.structure.has_end_padding:
        data = data[: len(data) - last.structure.trail_len]
    return _toned(coll, track, decode(data, hyp), hyp, tone)


def end_glitches(coll: Collection, track: Track, chip: Chip | None = None) -> list[str]:
    """What the end-glitch removal takes out of a track (or its last chip), in words. Empty when nothing."""
    hyp = coll.hyp_for(track)
    if hyp is None or is_structured(hyp) or not track.members or (chip is not None and chip is not track.members[-1]):
        return []
    from .endglitch import find, sound_end
    x = chip_audio(coll, track, chip, tone="") if chip is not None else track_audio(coll, track, tone="")
    rate = coll.rate_for(track)
    total = sound_end(x)                         # distances are given from where the sound stops, not the filler
    return [g.describe(rate, total) for g in find(x, rate)]


def track_sounds(coll: Collection, track: Track, audio: np.ndarray | None = None, chip: Chip | None = None):
    """The separate sounds in a track (or one chip of it): (sounds, how they were found).

    Positions are in samples of track_audio (or chip_audio when a chip is given).
    """
    from .chipformats import Sound
    from .sounds import sounds_of
    hyp = coll.hyp_for(track)
    rate = coll.rate_for(track)
    if hyp is None:
        return [], ""
    if chip is not None:
        return sounds_of(chip.dump.data, hyp, rate, None if is_structured(hyp) else audio)
    if not is_structured(hyp):
        if audio is None:
            audio = track_audio(coll, track)
        return sounds_of(b"", hyp, rate, audio)
    out, pos, basis = [], 0, "the chip's own index"
    many = len(track.members) > 1
    for c in track.members:
        r = render(c.dump.data, hyp)
        if not len(r.samples):
            continue
        if pos:
            pos += 2000
        for s in r.sounds:
            label = f"{Path(c.name).stem}: {s.label}" if many else s.label
            out.append(Sound(pos + s.start, pos + s.end, label, s.offset))
        pos += len(r.samples)
    return out, basis


def move_chip(track: Track, chip: Chip, delta: int) -> bool:
    """Move a chip earlier (-1) or later (+1) in the playing order."""
    members = track.members
    if chip not in members:
        return False
    i = members.index(chip)
    j = i + delta
    if not 0 <= j < len(members):
        return False
    members[i], members[j] = members[j], members[i]
    track.chips = members + [c for c in track.chips if not c.in_track]
    track.order_basis = "set by hand"
    track.warnings = [w for w in track.warnings if "its own setting" in w]
    _check_order(track)
    return True
