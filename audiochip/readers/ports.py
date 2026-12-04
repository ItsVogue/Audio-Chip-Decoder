# Audio Chip Decoder. Copyright (C) 2026 ItsVogue.
# Free software under the GNU General Public License, version 3 or later. See LICENSE.txt.
"""Which reader is plugged into which port.

Looks at the USB devices and serial (COM) ports Windows lists, without opening
any of them, and names the ones this app can read through. Nothing here talks
to a reader, so it is safe to call at any time, even while another program has
the reader open.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# (vendor, product) -> (the app's reader id, name shown)
USB_READERS: dict[tuple[int, int], tuple[str, str]] = {
    (0x1A86, 0x5512): ("ch341a", "CH341A programmer"),
    (0x1A86, 0x55DB): ("ch347", "CH347 adapter"),
    (0x1A86, 0x55DD): ("ch347", "CH347 adapter"),
    (0x1A86, 0x55DE): ("ch347", "CH347 adapter"),
    (0xA466, 0x0A53): ("xgecu", "XGecu programmer (TL866II Plus, T48 or T56)"),
    (0x04D8, 0xE11C): ("xgecu", "XGecu TL866A/CS"),
    (0xA466, 0x1A86): ("xgecu", "XGecu T76"),
    (0x0403, 0x6014): ("ft232h", "FT232H board"),
    (0x0403, 0x6010): ("ft232h", "FT2232H board"),
    (0x0403, 0x6011): ("ft232h", "FT4232H board"),
}
# plugged in, but not usable as it stands: say why
USB_HINTS: dict[tuple[int, int], str] = {
    (0x1A86, 0x5523): "CH341A in serial mode. Move its jumper to the 1-2 (programmer) position and replug it.",
    (0x1A86, 0x55DA): "CH347 in serial-only mode. Set its mode switch to SPI/I2C (mode 1) and replug it.",
}
# serial adapters that are never a serprog board on their own
_SERIAL_BOARDS = {0x2E8A: "Raspberry Pi Pico", 0x2341: "Arduino", 0x2A03: "Arduino", 0x1B4F: "SparkFun board",
                  0x239A: "Adafruit board", 0x0483: "STM32 board", 0x16C0: "Teensy or serprog board"}


@dataclass(frozen=True)
class Port:
    key: str            # stable id for this socket: "usb:1-4.2" or "com:COM5"
    where: str          # shown to the user: "USB port 1-4.2" or "COM5"
    name: str           # what is plugged in
    reader: str = ""    # the app's reader id, or "" when it cannot be read through
    device: str = ""    # the COM port name for serial devices
    hint: str = ""      # what to do about a device that is not usable as it stands

    def label(self) -> str:
        return f"{self.where}  -  {self.name}"


def _usb() -> list[Port]:
    out: list[Port] = []
    try:
        import libusb_package
        import usb.core
        backend = libusb_package.get_libusb1_backend()
        if backend is None:
            return out
        devices = list(usb.core.find(find_all=True, backend=backend))
    except Exception:                                   # no USB access at all: the caller still gets COM ports
        return out
    for d in devices:
        try:
            ident = (int(d.idVendor), int(d.idProduct))
            if ident not in USB_READERS and ident not in USB_HINTS:
                continue
            path = ".".join(str(n) for n in (d.port_numbers or ())) or f"device {d.address}"
            key, where = f"usb:{d.bus}-{path}", f"USB port {d.bus}-{path}"
            if ident in USB_READERS:
                reader, name = USB_READERS[ident]
                out.append(Port(key, where, name, reader))
            else:
                out.append(Port(key, where, USB_HINTS[ident].split(".")[0], "", "", USB_HINTS[ident]))
        except Exception:
            continue
    return out


def _serial() -> list[Port]:
    out: list[Port] = []
    try:
        from serial.tools import list_ports as lp
        ports = list(lp.comports())
    except Exception:
        return out
    for p in ports:
        try:
            vid, pid = getattr(p, "vid", None), getattr(p, "pid", None)
            if vid is not None and (vid, pid) in USB_HINTS:
                out.append(Port(f"com:{p.device}", p.device, USB_HINTS[(vid, pid)].split(".")[0], "", p.device,
                                USB_HINTS[(vid, pid)]))
                continue
            name = _SERIAL_BOARDS.get(vid) or p.description or "serial port"
            if name in ("n/a", p.device):
                name = "serial port"
            out.append(Port(f"com:{p.device}", p.device, name, "serprog", p.device))
        except Exception:
            continue
    return out


def scan() -> list[Port]:
    """Every port with a reader, or something that could be one, on it. Never raises.

    AUDIOCHIP_PORTS replaces the real scan for tests and demonstrations:
    "usb:1-4|USB port 1-4|XGecu programmer|xgecu;com:COM5|COM5|Pico|serprog|COM5".
    """
    fake = os.environ.get("AUDIOCHIP_PORTS")
    if fake is not None:
        out = []
        for item in filter(None, fake.split(";")):
            f = (item.split("|") + [""] * 6)[:6]
            out.append(Port(*f))
        return out
    found = _usb() + _serial()
    order = {"xgecu": 0, "ch341a": 1, "ch347": 2, "ft232h": 3, "serprog": 4, "": 5}
    return sorted(found, key=lambda p: (order.get(p.reader, 9), p.where))


def find(ports: list[Port], reader: str, device: str = "") -> Port | None:
    """The port a given reader is on (for a serial board, the one with that COM name)."""
    for p in ports:
        if p.reader == reader and (not device or p.device == device):
            return p
    return None
