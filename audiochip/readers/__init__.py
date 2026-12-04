# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Hardware readers: get the bytes off a chip or card. Read-only by design."""
from .base import Cancelled, DriverMissing, NoDevice, ReaderError

__all__ = ["ReaderError", "DriverMissing", "NoDevice", "Cancelled"]
