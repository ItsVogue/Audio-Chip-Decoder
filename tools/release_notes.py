# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Print the release notes for one version: its CHANGELOG.md section, then how to install.

    python tools/release_notes.py 0.8.3            notes for that version
    python tools/release_notes.py 0.8.3 notes.md   the same, written to a file as UTF-8
    python tools/release_notes.py --list           every version that has a section
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_HEAD = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.M)


def sections(text: str) -> dict[str, str]:
    """version -> the text under its heading, up to the next heading or the link list."""
    out: dict[str, str] = {}
    marks = list(_HEAD.finditer(text))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        body = text[m.end():end].split("\n", 1)[1] if "\n" in text[m.end():end] else ""
        body = re.split(r"^(?:\[[^\]]+\]: |Earlier versions|## )", body, maxsplit=1, flags=re.M)[0]
        out[m.group(1)] = body.strip()
    return out


def notes(version: str, text: str | None = None) -> str:
    body = sections(CHANGELOG.read_text(encoding="utf-8") if text is None else text).get(version, "")
    install = (f"## Install\n\nDownload **AudioChipDecoder-Setup-{version}.exe** below and run it. It installs for "
               "the current user only and needs no administrator rights and no Python.\n\n"
               "Windows SmartScreen may warn because the installer is not code-signed: choose **More info**, "
               "then **Run anyway**.")
    return (f"## What's new\n\n{body}\n\n" if body else "") + install + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    if sys.argv[1] == "--list":
        print("\n".join(sections(CHANGELOG.read_text(encoding="utf-8"))))
    elif len(sys.argv) == 3:
        Path(sys.argv[2]).write_text(notes(sys.argv[1]), encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(notes(sys.argv[1]))
