# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Load chip dumps: raw binary, Intel HEX and Motorola S-record, loose or inside .zip and .7z files."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

RAW_EXT = {".bin", ".rom", ".dat", ".dmp", ".dump", ".img", ".eep", ".eeprom", ".raw", ".epr", ".u"}
HEX_EXT = {".hex", ".ihx", ".ihex", ".h86", ".mcs"}
SREC_EXT = {".s19", ".s28", ".s37", ".srec", ".mot", ".s", ".sx", ".s1", ".s2", ".s3"}
AUDIO_EXT = {".wav", ".flac", ".ogg", ".oga", ".opus", ".mp3", ".aif", ".aiff", ".aifc", ".au", ".snd", ".caf",
             ".voc", ".w64", ".vag", ".vox", ".gsm", ".g721", ".g723", ".g726", ".pcm",
             ".aac", ".adts", ".m4a", ".m4b", ".mp4", ".3gp", ".3g2", ".wma", ".asf", ".xwm", ".xwma", ".amr", ".awb",
             ".spx", ".qcp", ".adx", ".bik", ".bk2", ".binka", ".brstm", ".bfstm", ".genh", ".dsp", ".brr", ".a18"}
# all of the above are read as raw bytes
DUMP_EXT = RAW_EXT | HEX_EXT | SREC_EXT | AUDIO_EXT
ARCHIVE_EXT = {".zip", ".7z"}
ARCHIVE_MAX_FILE = 256 * 1024 * 1024        # largest single file taken out of a compressed file
ARCHIVE_MAX_TOTAL = 1024 * 1024 * 1024      # most that one compressed file may unpack to
ARCHIVE_MAX_FILES = 5000


class DumpError(ValueError):
    """The file could not be read as a chip dump."""


class NoDumpsInside(DumpError):
    """A compressed file opened fine but holds no chip dump files."""


@dataclass
class Dump:
    path: Path
    data: bytes
    source_format: str                 # "binary" | "Intel HEX" | "Motorola S-record"
    notes: list[str] = field(default_factory=list)
    sha256: str = ""

    def __post_init__(self):
        if not self.sha256:
            self.sha256 = hashlib.sha256(self.data).hexdigest()

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def size(self) -> int:
        return len(self.data)


def _assemble(mem: dict[int, bytes], notes: list[str]) -> bytes:
    """Lay address->bytes records out as one image, filling holes with 0xFF."""
    if not mem:
        raise DumpError("the file holds no data records")
    start = min(mem)
    end = max(a + len(d) for a, d in mem.items())
    if end - start > 256 * 1024 * 1024:
        raise DumpError("the address range is larger than 256 MB; this does not look like a chip dump")
    image = bytearray(b"\xFF" * (end - start))
    covered = 0
    for addr, d in mem.items():
        image[addr - start: addr - start + len(d)] = d
        covered += len(d)
    if start:
        notes.append(f"Data starts at address 0x{start:X}; the image begins there.")
    if covered < len(image):
        notes.append(f"{len(image) - covered:,} bytes had no record and were filled with FF.")
    return bytes(image)


def parse_intel_hex(text: str) -> tuple[bytes, list[str]]:
    mem: dict[int, bytes] = {}
    base = 0
    notes: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise DumpError(f"line {lineno} does not start with ':'")
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError:
            raise DumpError(f"line {lineno} has characters that are not hex digits") from None
        if len(rec) < 5 or len(rec) != rec[0] + 5:
            raise DumpError(f"line {lineno} has the wrong length")
        if sum(rec) & 0xFF:
            raise DumpError(f"line {lineno} fails its checksum")
        n, addr, typ, payload = rec[0], int.from_bytes(rec[1:3], "big"), rec[3], rec[4:4 + rec[0]]
        if typ == 0:
            mem[base + addr] = payload
        elif typ == 1:
            break
        elif typ == 2:
            base = int.from_bytes(payload, "big") << 4
        elif typ == 4:
            base = int.from_bytes(payload, "big") << 16
        # types 3 and 5 are start addresses: not data
    notes.append("Every Intel HEX record passed its checksum.")
    return _assemble(mem, notes), notes


def parse_srec(text: str) -> tuple[bytes, list[str]]:
    mem: dict[int, bytes] = {}
    notes: list[str] = []
    addr_len = {"1": 2, "2": 3, "3": 4}
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line[0] not in "Ss" or len(line) < 4:
            raise DumpError(f"line {lineno} is not an S-record")
        kind = line[1]
        try:
            rec = bytes.fromhex(line[2:])
        except ValueError:
            raise DumpError(f"line {lineno} has characters that are not hex digits") from None
        if len(rec) != rec[0] + 1:
            raise DumpError(f"line {lineno} has the wrong length")
        if (sum(rec) & 0xFF) != 0xFF:
            raise DumpError(f"line {lineno} fails its checksum")
        if kind in addr_len:
            al = addr_len[kind]
            addr = int.from_bytes(rec[1:1 + al], "big")
            mem[addr] = rec[1 + al:-1]
    notes.append("Every S-record passed its checksum.")
    return _assemble(mem, notes), notes


def _looks_like(raw: bytes, first: bytes) -> bool:
    head = raw[:4096]
    if not head.lstrip().startswith(first) and not head.lstrip().startswith(first.lower()):
        return False
    try:
        head.decode("ascii")
    except UnicodeDecodeError:
        return False
    return True


def is_archive(path: Path) -> bool:
    return path.suffix.lower() in ARCHIVE_EXT and path.is_file()


def _wanted(name: str) -> bool:
    """Inside a compressed file: keep dump files, skip folders, hidden files and system clutter."""
    parts = name.replace("\\", "/").split("/")
    if not parts[-1] or any((p.startswith(".") and p not in (".", "..")) or p == "__MACOSX" for p in parts):
        return False
    return Path(parts[-1]).suffix.lower() in DUMP_EXT


def _inner_path(archive: Path, name: str) -> Path:
    """Where a file inside a compressed file is shown: under the compressed file, as if it were a folder.
    Parts that try to climb out ("..") or start at a drive or root are dropped."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..") and ":" not in p]
    return archive.joinpath(*parts)


def _check_sizes(sizes: list[int]) -> None:
    if len(sizes) > ARCHIVE_MAX_FILES:
        raise DumpError(f"it holds {len(sizes):,} dump files; the limit is {ARCHIVE_MAX_FILES:,}")
    if any(s > ARCHIVE_MAX_FILE for s in sizes):
        raise DumpError("it holds a file larger than 256 MB; this does not look like a chip dump")
    if sum(sizes) > ARCHIVE_MAX_TOTAL:
        raise DumpError("it unpacks to more than 1 GB; unpack it yourself and open the folder")


def _read_zip(path: Path) -> list[tuple[str, bytes]]:
    import zipfile
    import zlib
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and _wanted(i.filename)]
            _check_sizes([i.file_size for i in infos])
            if any(i.flag_bits & 1 for i in infos):
                raise DumpError("it is protected by a password; unpack it yourself and open the folder")
            out = []
            for i in infos:
                with z.open(i) as f:
                    data = f.read(ARCHIVE_MAX_FILE + 1)        # never trust the size the file claims
                if len(data) > ARCHIVE_MAX_FILE:
                    raise DumpError("it holds a file larger than 256 MB; this does not look like a chip dump")
                out.append((i.filename, data))
            return out
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise DumpError(f"it is damaged or not a real .zip file ({e})") from None
    except NotImplementedError:
        raise DumpError("it uses a compression method this app cannot open; unpack it yourself "
                        "and open the folder") from None
    except RuntimeError as e:                                  # zipfile reports passwords this way
        raise DumpError(f"it could not be opened ({e})") from None


def _read_7z(path: Path) -> list[tuple[str, bytes]]:
    try:
        import py7zr
        from py7zr.io import BytesIOFactory
    except ImportError:
        raise DumpError(".7z support is missing from this installation (the py7zr package)") from None
    try:
        with py7zr.SevenZipFile(path, "r") as z:
            if z.needs_password():
                raise DumpError("it is protected by a password; unpack it yourself and open the folder")
            infos = [i for i in z.list() if not i.is_directory and _wanted(i.filename)]
            _check_sizes([int(i.uncompressed or 0) for i in infos])
            if not infos:
                return []
            factory = BytesIOFactory(ARCHIVE_MAX_FILE)
            z.extract(targets=[i.filename for i in infos], factory=factory)
            out = []
            for i in infos:
                product = factory.products.get(i.filename)
                if product is not None:
                    product.seek(0)
                    out.append((i.filename, product.read()))
            return out
    except DumpError:
        raise
    except py7zr.exceptions.PasswordRequired:
        raise DumpError("it is protected by a password; unpack it yourself and open the folder") from None
    except py7zr.exceptions.UnsupportedCompressionMethodError:
        raise DumpError("it uses a compression method this app cannot open; unpack it yourself "
                        "and open the folder") from None
    except Exception as e:                                     # the library raises many kinds for bad files
        raise DumpError(f"it is damaged or not a real .7z file ({type(e).__name__}: {e})") from None


def read_archive(path: str | Path) -> list[tuple[Path, bytes]]:
    """The dump files inside a .zip or .7z, unpacked in memory (nothing is written to disk).
    Returns (shown path, bytes) pairs in name order."""
    path = Path(path)
    try:
        with open(path, "rb") as f:
            magic = f.read(6)
    except OSError as e:
        raise DumpError(f"could not read the file: {e.strerror or e}") from None
    seven = magic.startswith(b"7z\xbc\xaf\x27\x1c") or (path.suffix.lower() == ".7z" and not magic.startswith(b"PK"))
    members = _read_7z(path) if seven else _read_zip(path)
    members = [(n, d) for n, d in members if d]
    if not members:
        raise NoDumpsInside("it holds no chip dump files")
    return sorted(((_inner_path(path, n), d) for n, d in members), key=lambda m: str(m[0]).lower())


def load_dump(path: str | Path, raw: bytes | None = None) -> Dump:
    """Load one dump. ``raw`` supplies the bytes for a file that came out of a compressed file."""
    path = Path(path)
    if raw is None:
        try:
            raw = path.read_bytes()
        except OSError as e:
            raise DumpError(f"could not read the file: {e.strerror or e}") from None
    if not raw:
        raise DumpError("the file is empty")
    ext = path.suffix.lower()
    if ext in HEX_EXT or (ext not in SREC_EXT and _looks_like(raw, b":")):
        if _looks_like(raw, b":"):
            data, notes = parse_intel_hex(raw.decode("ascii", "replace"))
            return Dump(path, data, "Intel HEX", notes)
    if ext in SREC_EXT or _looks_like(raw, b"S0") or _looks_like(raw, b"S1") or _looks_like(raw, b"S2") \
            or _looks_like(raw, b"S3"):
        if _looks_like(raw, b"S"):
            data, notes = parse_srec(raw.decode("ascii", "replace"))
            return Dump(path, data, "Motorola S-record", notes)
    return Dump(path, raw, "binary")


def is_dump_candidate(path: Path) -> bool:
    """Used when scanning folders: skip obvious non-dumps."""
    if not path.is_file() or path.name.startswith("."):
        return False
    return path.suffix.lower() in DUMP_EXT
