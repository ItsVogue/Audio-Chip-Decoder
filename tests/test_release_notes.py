# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Release notes come from the changelog, and the version being released has an entry."""
import importlib.util
from pathlib import Path

import audiochip

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_notes", ROOT / "tools" / "release_notes.py")
rn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rn)


def test_the_current_version_has_a_changelog_entry():
    found = rn.sections((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert audiochip.__version__ in found, "add this version to CHANGELOG.md before releasing"
    assert found[audiochip.__version__].startswith("###")
    assert list(found)[0] == audiochip.__version__            # newest first


def test_notes_hold_only_that_version():
    text = "# Changelog\n\n## [2.0.0] - 2030-01-01\n### Added\n- B\n\n## [1.0.0] - 2029-01-01\n### Fixed\n- A\n\n[2.0.0]: http://x\n"
    two, one = rn.notes("2.0.0", text), rn.notes("1.0.0", text)
    assert "- B" in two and "- A" not in two and "Setup-2.0.0.exe" in two
    assert "- A" in one and "http://x" not in one
    assert rn.notes("9.9.9", text).startswith("## Install")     # unknown version: install text only
