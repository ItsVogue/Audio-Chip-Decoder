# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""XGecu universal programmers: TL866A/CS, TL866II Plus and T48. Read-only.

These read 24/28/32/40-pin parallel EPROMs and flash as well as serial chips.
The work is done by minipro, the open-source tool for these programmers,
which ships with the app and is run as a separate program. This module only
ever asks it to read (-r); it never passes a write or erase option.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import shlex
import shutil
import threading
import time
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from .base import Cancelled, DriverMissing, NoDevice, Progress, ReaderError

HERE = Path(__file__).with_name("xgecu")
# key printed by "minipro -k"  ->  (name shown, option for -q, chip index family)
MODELS = {
    "TL866A": ("TL866A", "tl866a", "a"), "TL866CS": ("TL866CS", "tl866a", "a"),
    "TL866II+": ("TL866II Plus", "tl866ii", "ii"), "T48": ("T48", "t48", "ii"),
    "T56": ("T56", "t56", None), "T76": ("T76", "t76", None),
}
_PROGRESS = re.compile(r"\r(?:\x1b\[K)?([^\r\n%]*?)\s*(\d{1,3})%")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\x07")


def _tool() -> list[str]:
    override = os.environ.get("AUDIOCHIP_MINIPRO")
    if override:
        return shlex.split(override)
    if sys.platform == "win32":
        exe = HERE / "minipro.exe"
        if not exe.exists():
            raise DriverMissing("The XGecu reader component (minipro.exe) is missing from this installation. "
                                "Run Install.bat again.")
        return [str(exe)]
    found = shutil.which("minipro")
    if not found:
        raise DriverMissing("Reading through an XGecu programmer needs minipro. It is included on Windows.")
    return [found]


def _env() -> dict:
    env = dict(os.environ)
    if (HERE / "infoic.xml").exists():
        env["MINIPRO_HOME"] = str(HERE)
    return env


def _cwd() -> str | None:
    """minipro looks for its chip database in the folder it is started from."""
    return str(HERE) if (HERE / "infoic.xml").exists() else None


def _flags() -> int:
    return 0x08000000 if sys.platform == "win32" else 0        # CREATE_NO_WINDOW


def _clean(text: str) -> str:
    text = _ANSI.sub("", text).replace("\r", "\n")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)


BUS = threading.RLock()     # one conversation with the programmer at a time: checks, the hold and reads take turns


def blockers() -> list[dict]:
    """Programs that can keep the programmer to themselves: XGecu's own software (which can stay running
    after its window is closed) and reader helpers left over from an earlier run of this app.
    Each entry: {"pid", "name", "ours" (a leftover helper of this app), "orphan" (its starter is gone)}."""
    out: list[dict] = []
    mine = os.getpid()
    try:
        import psutil
        for p in psutil.process_iter(["pid", "name", "exe", "ppid"]):
            try:
                name = (p.info["name"] or "").lower()
                if not name or p.info["pid"] == mine:
                    continue
                helper = name.startswith("minipro")
                if not (helper or name.startswith("xgpro") or name.startswith("tl866") or name.startswith("minipro")):
                    continue
                ours = helper and bool(p.info["exe"]) and Path(p.info["exe"]).parent == HERE
                parent = p.info["ppid"]
                orphan = not (parent and psutil.pid_exists(parent))
                out.append({"pid": p.info["pid"], "name": p.info["name"], "ours": ours,
                            "orphan": orphan, "child": parent == mine})
            except Exception:
                continue
    except Exception:
        pass
    return out


def clear_leftovers() -> list[str]:
    """End reader helpers of this app whose starter has gone away: they would hold the programmer for ever.
    Never touches another program. Returns what was done, for the log."""
    done: list[str] = []
    for b in blockers():
        if b["ours"] and b["orphan"] and not b["child"]:
            try:
                import psutil
                psutil.Process(b["pid"]).kill()
                done.append(f"ended a leftover reader helper (process {b['pid']})")
            except Exception as e:
                done.append(f"could not end the leftover reader helper (process {b['pid']}): {e}")
    for line in done:
        note("Hold: " + line + ".")
    return done


def in_the_way() -> str:
    """A sentence naming other programs that are running and can hold the programmer, or ""."""
    names = sorted({b["name"] for b in blockers() if not b["ours"]})
    if not names:
        return ""
    return (" Running right now: " + ", ".join(names) + ". That program can keep the programmer to itself even "
            "with its window closed; end it (Task Manager, or restart the PC) and try again.")


def presence(quiet: bool = False) -> tuple[str, str, str | None]:
    """Which programmer is plugged in: (name, -q option, chip-index family)."""
    try:
        with BUS:
            p = subprocess.run(_tool() + ["-k"], capture_output=True, text=True, timeout=20, env=_env(),
                               cwd=_cwd(), creationflags=_flags())
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ReaderError(f"The XGecu reader component could not be started: {e}") from None
    out = _clean(p.stderr + "\n" + p.stdout)
    if not quiet:
        note("Looking for a programmer: " + (" / ".join(ln.strip() for ln in out.splitlines() if ln.strip())
                                             or "no answer"))
    if "Programmer busy" in out:
        raise ReaderError("The programmer is connected, but Windows would not let this app open it: another "
                          "program is holding it." + in_the_way())
    if "No programmer found" in out:
        raise NoDevice("No XGecu programmer was found. Check that it is plugged in and its light is on, and close "
                       "XGecu's own Xgpro program if it is open: only one program can use the programmer at a "
                       "time. If Windows has no driver for it yet, install XGecu's Xgpro once; the driver comes "
                       "with it.")
    for line in out.splitlines():
        key = line.split(":")[-1].strip()
        if key in MODELS:
            name, opt, fam = MODELS[key]
            if fam is None:
                raise ReaderError(f"An XGecu {name} is connected. This version reads through the TL866A/CS, "
                                  "TL866II Plus and T48; the T56 and T76 need algorithm files it does not have.")
            return name, opt, fam
    raise ReaderError("The programmer answered, but its model was not recognised:\n" + out[:300])


@lru_cache(maxsize=1)
def _index() -> dict:
    with gzip.open(HERE / "devices.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def chip_count(family: str) -> int:
    return len(_index().get(family, []))


PACKAGES = {
    "dip": "DIP (through-hole, fits the socket directly)",
    "soic": "SOIC / SOP (surface-mount, 8 to 44 pins; needs an adapter)",
    "plcc": "PLCC (square, pins on four sides; needs an adapter)",
    "tsop": "TSOP / TSSOP / SSOP (thin surface-mount; needs an adapter)",
    "other": "Other (BGA, WSON, DFN and similar)",
}


def package_of(name: str) -> str:
    """Package family of a chip-list entry. Entries without a package suffix are DIP."""
    if "@" not in name:
        return "dip"
    p = name.split("@", 1)[1].upper()
    if p.startswith("DIP"):
        return "dip"
    if p.startswith(("TSOP", "TSSOP", "SSOP", "VSOP", "MSOP", "WSOP")):
        return "tsop"
    if p.startswith(("SOIC", "SOP", "PSOP", "MFP", "SO")):
        return "soic"
    if p.startswith("PLCC"):
        return "plcc"
    return "other"


def package_label(name: str) -> str:
    return name.split("@", 1)[1] if "@" in name else "DIP"


def search(family: str, text: str, limit: int = 250, package: str | None = None) -> list[tuple[str, int, bool]]:
    """Memory chips whose name contains every word typed. Returns (name, bytes, has ID)."""
    words = [w for w in re.split(r"[\s,]+", text.upper()) if w]
    if not words:
        return []
    hits = []
    for name, size, _pins, has_id in _index().get(family, []):
        up = name.upper()
        if package and package_of(name) != package:
            continue
        if all(w in up for w in words):
            base = up.split("@")[0]
            rank = (0 if base == words[0] else 1 if base.startswith(words[0]) else 2 if up.startswith(words[0])
                    else 3, 0 if package or "@" not in up or "@DIP" in up else 1, len(name), name)
            hits.append((rank, name, size, bool(has_id)))
    hits.sort()
    return [(n, s, i) for _, n, s, i in hits[:limit]]


class _Transient(ReaderError):
    """A failure of the USB exchange itself, worth one more try."""


STALL_SECONDS = 45          # the helper reports progress several times a second; this long without a word is a hang


def _stop(proc) -> None:
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        pass


def log_path() -> Path:
    """Where every exchange with the reader component is written down, for fault-finding."""
    override = os.environ.get("AUDIOCHIP_XGECU_LOG")
    if override:
        return Path(override)
    folder = Path.home() / "Documents" / "Audio Chip Decoder"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = Path(tempfile.gettempdir())
    return folder / "xgecu-log.txt"


listener = None            # set by the Read screen: called with each line of activity, from any thread


def note(text: str) -> None:
    """Record one line of what is happening: in the log file, and on screen if a window is listening."""
    stamp = time.strftime("%H:%M:%S")
    try:
        path = log_path()
        if path.exists() and path.stat().st_size > 400_000:          # keep it small: start again
            path.unlink()
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d')} {stamp}  {text}\n")
    except OSError:
        pass
    if listener is not None:
        try:
            listener(f"{stamp}  {text}")
        except Exception:
            pass


def _log(what: str, code, seconds: float, said: str) -> None:
    note(f"{what}: finished with exit code {code} after {seconds:.1f} s")


def _summary(said: str) -> str:
    lines = [ln.strip() for ln in said.splitlines() if ln.strip() and "%" not in ln[-5:]]
    return " / ".join(lines[-3:]) or "(it said nothing)"


TRIES = 3


def read(device: str, model_opt: str | None = None, progress: Progress | None = None,
         check_id: bool = False, cancelled=None, stall: float | None = None) -> bytes:
    """Read a chip. A failure of the USB link itself (no answer, a failed exchange, the programmer busy or
    briefly gone) is tried again, up to three times, with a pause for the programmer to settle. If it still
    fails, the message says what the programmer reported on every try, so nothing is hidden by the retries."""
    history: list[str] = []
    clear_leftovers()
    for attempt in range(1, TRIES + 1):
        try:
            with BUS:                       # the hold's keep-awake check never overlaps a read
                return _read_once(device, model_opt, progress, check_id, cancelled, stall, history)
        except _Transient as e:
            if (cancelled and cancelled()) or attempt == TRIES:
                tries = "\n".join(f"  Try {i}: {_summary(h)}" for i, h in enumerate(history, 1))
                raise ReaderError(f"{e}\n\nTried {len(history)} time{'s' if len(history) != 1 else ''}. "
                                  f"What the programmer reported:\n{tries}\n"
                                  f"A full record is kept in {log_path()}") from None
            pause = 3.0 if "found" in str(e) or "busy" in str(e) else 1.5
            note(f"Try {attempt} of {TRIES} failed: {_summary(history[-1]) if history else e}")
            note(f"Waiting {pause:.1f} s for the programmer to settle, then trying again")
            time.sleep(pause)
            if progress:
                progress(0, 100, "")
    raise ReaderError("The read did not finish.")           # not reached


def _read_once(device: str, model_opt: str | None = None, progress: Progress | None = None,
               check_id: bool = False, cancelled=None, stall: float | None = None,
               history: list | None = None) -> bytes:
    """Read a chip once. `device` is a name from the chip index, e.g. "AM27C020@DIP32".

    check_id=False passes -x, so no ID request is made. On EPROMs an ID request puts 12 V on
    address pin A9, which a plain read never needs.

    The helper is watched while it runs: if it says nothing for `stall` seconds it is stopped and
    the last thing it said is reported, and `cancelled()` returning True stops it at once. It is
    never left running with the window waiting on it.
    """
    stall = STALL_SECONDS if stall is None else stall
    tmp = Path(tempfile.mkdtemp(prefix="audiochip_x_")) / "read.bin"
    args = _tool() + ["-p", device, "-r", str(tmp), "-z"] + ([] if check_id else ["-x"])
    try:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                env=_env(), cwd=_cwd(), creationflags=_flags())
    except OSError as e:
        shutil.rmtree(tmp.parent, ignore_errors=True)
        raise ReaderError(f"The XGecu reader component could not be started: {e}") from None
    captured = bytearray()
    began = time.monotonic()
    heard = [began]
    note(f"Starting a read of {device}" + ("" if check_id else " (no ID request)")
         + f": {Path(_tool()[0]).name} -p {device} -r (temporary file) {' '.join(args[args.index('-r') + 2:])}")
    told = 0                                               # bytes of the component's output already reported
    quarter = -1

    def pump():
        fd = proc.stderr.fileno()
        try:
            while True:
                chunk = os.read(fd, 4096)              # returns as soon as anything arrives
                if not chunk:
                    break
                captured.extend(chunk)
                heard[0] = time.monotonic()
        except OSError:
            pass

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    shown = -1
    try:
        while reader.is_alive():
            reader.join(0.1)
            last = None
            for last in _PROGRESS.finditer(bytes(captured[-200:]).decode("latin1")):
                pass
            if last and progress and int(last.group(2)) != shown:
                shown = min(int(last.group(2)), 100)
                progress(shown, 100, "")
            if last and min(int(last.group(2)), 100) // 25 != quarter:
                quarter = min(int(last.group(2)), 100) // 25
                note(f"Programmer: {last.group(1).strip()} {min(int(last.group(2)), 100)}%")
            told = _tell(captured, told)
            if cancelled and cancelled():
                _stop(proc)
                raise Cancelled("Stopped. If a chip is in the socket, unplug the programmer's USB cable for a "
                                "moment before removing it: the socket may still be powered.")
            if time.monotonic() - heard[0] > stall:
                _stop(proc)
                said = _clean(bytes(captured).decode("utf-8", "replace")).strip()
                where = f"at {shown}%" if shown >= 0 else "before any data arrived"
                note(f"No word from the programmer for {stall:.0f} s; stopping the reader component")
                if history is not None:
                    history.append(said + "\n(no answer; stopped)")
                raise _Transient(
                    f"The programmer stopped answering {where} and the read was abandoned after {stall:.0f} "
                    "seconds of silence. Unplug the programmer's USB cable, plug it back in, reseat the chip and "
                    "try again. If it stops at the same place every time, the chip type chosen probably does not "
                    "match the chip, or this programmer's firmware is newer than the reader component knows.\n"
                    "The programmer's last words:\n" + ("\n".join(said.splitlines()[-6:]) or "(nothing)"))
        code = proc.wait()
        _tell(captured, told, final=True)
        text = _clean(bytes(captured).decode("utf-8", "replace"))
        _log(f"Read of {device}", code, time.monotonic() - began, text)
        if code != 0 or not tmp.exists():
            if history is not None:
                history.append(text)
            low = text.lower()
            link = "io error" in low or "no programmer found" in low or "programmer busy" in low
            raise (_Transient if link else ReaderError)(_explain(text, device))
        data = tmp.read_bytes()
    finally:
        if proc.poll() is None:
            _stop(proc)
        try:
            proc.stderr.close()
        except OSError:
            pass
        shutil.rmtree(tmp.parent, ignore_errors=True)
    if not data:
        raise ReaderError("The programmer returned no data.\n" + text[-300:])
    return data


def _tell(captured: bytearray, told: int, final: bool = False) -> int:
    """Pass on the component's complete, new output lines (progress lines are summarised elsewhere)."""
    raw = bytes(captured[told:])
    cut = len(raw) if final else max(raw.rfind(b"\n"), raw.rfind(b"\r")) + 1
    for line in re.split(r"[\r\n]+", _clean(raw[:cut].decode("utf-8", "replace"))):
        line = line.strip()
        if line and not re.search(r"\d{1,3}%$", line) and not line.endswith("..."):
            note(f"Programmer: {line}")
    return told + cut


def _explain(text: str, device: str) -> str:
    low = text.lower()
    tail = "\n".join(text.splitlines()[-6:])
    if "programmer busy" in low:
        return ("The programmer is connected, but Windows would not let this app open it: another program is "
                "using it. Close XGecu's Xgpro and any other chip-programming software, unplug the programmer's "
                "USB cable, plug it back in and try again." + in_the_way())
    if "no programmer found" in low:
        return ("The programmer was not found when the read started: Windows did not see it on USB. If it "
                "showed as connected a moment ago, it dropped off USB, which usually means the port or cable "
                "cannot supply it steadily. Plug it straight into a port on the PC (a rear or USB 3 port if "
                "there is one), without a hub or extension, and try another cable.")
    if "bad contact" in low:
        pins = ", ".join(re.findall(r"Bad contact on pin:\s*(\d+)", text))
        return (f"Poor contact on pin {pins}. Nothing was read. Clean the chip's legs, reseat it with the lever "
                "fully down, and try again.")
    if "chip id mismatch" in low or "invalid chip id" in low:
        m = re.search(r"expected (0x[0-9A-Fa-f]+), got (0x[0-9A-Fa-f]+)", text)
        got = f" It answered {m.group(2)}; {device} should answer {m.group(1)}." if m else ""
        return ("The chip's ID does not match the type chosen." + got + " Pick the type printed on the chip, "
                "or untick the ID check to read it anyway.")
    if "io error" in low:
        return ("The USB exchange with the programmer failed part-way. Unplug its USB cable, plug it straight "
                "into a port on the PC (no hub or extension), close XGecu's Xgpro if it is open, and try again. "
                "The programmer reported:\n" + tail)
    if "overcurrent" in low:
        return ("The programmer cut the power: the chip drew too much current. It is probably in the socket "
                "the wrong way round, or it is the wrong type. Remove it and check before trying again.")
    if "not found" in low and "database" in low or "device" in low and "not found" in low:
        return f"The programmer's database has no chip called {device}."
    return "The read did not finish. The programmer reported:\n" + (tail or "(no message)")
