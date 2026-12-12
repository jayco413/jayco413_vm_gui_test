"""Finds a file in an ISO 9660 image and rewrites its contents in place (same extent, same or smaller size).

Used to turn a stock Ubuntu Server ISO into an unattended installer without repacking it (no xorriso, no admin):
only ``/boot/grub/grub.cfg`` changes, padded to its original length. The El Torito and hybrid boot structures are
untouched because no file moves.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

SECTOR = 2048


@dataclass
class Extent:
    lba: int
    size: int


def _records(data: bytes):
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:  # records never cross a sector boundary: skip to the next sector
            pos = (pos // SECTOR + 1) * SECTOR
            continue
        yield data[pos : pos + length]
        pos += length


def _name(record: bytes) -> str:
    n = record[32]
    raw = record[33 : 33 + n]
    if raw in (b"\x00", b"\x01"):
        return raw.decode("latin-1")
    name = raw.decode("latin-1").split(";")[0]
    return name.rstrip(".")


def find(f, path: str) -> Extent:
    """Returns the extent of ``path`` (case-insensitive, ISO 9660 primary names) in the open image ``f``."""
    f.seek(16 * SECTOR)
    pvd = f.read(SECTOR)
    if pvd[1:6] != b"CD001" or pvd[0] != 1:
        raise ValueError("not an ISO 9660 image (no primary volume descriptor)")
    root = pvd[156 : 156 + 34]
    lba, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
    parts = [p for p in path.strip("/").split("/") if p]
    for i, part in enumerate(parts):
        f.seek(lba * SECTOR)
        directory = f.read(size)
        for record in _records(directory):
            if _name(record).lower() == part.lower():
                lba = struct.unpack_from("<I", record, 2)[0]
                size = struct.unpack_from("<I", record, 10)[0]
                is_dir = bool(record[25] & 2)
                if (i < len(parts) - 1) != is_dir:
                    raise FileNotFoundError(path)
                break
        else:
            raise FileNotFoundError(path)
    return Extent(lba, size)


def read(path_iso: str, path: str) -> bytes:
    with open(path_iso, "rb") as f:
        extent = find(f, path)
        f.seek(extent.lba * SECTOR)
        return f.read(extent.size)


def pad(content: bytes, size: int, filler: bytes = b"#") -> bytes:
    """Pads ``content`` to ``size`` bytes with a trailing comment line, so the file keeps its recorded length."""
    if len(content) > size:
        raise ValueError(f"new content is {len(content)} bytes; the file only has room for {size}")
    if len(content) == size:
        return content
    if not content.endswith(b"\n"):
        content += b"\n"
    rest = size - len(content)
    if rest <= 0:
        return content[:size]
    return content + filler * (rest - 1) + b"\n" if rest > 1 else content + b"\n"


def write(path_iso: str, path: str, content: bytes) -> None:
    with open(path_iso, "r+b") as f:
        extent = find(f, path)
        data = pad(content, extent.size)
        f.seek(extent.lba * SECTOR)
        f.write(data)


UBUNTU_AUTOINSTALL_GRUB = b"""set timeout=1
set default=0
menuentry "Unattended install (vm-gui-test)" {
\tset gfxpayload=keep
\tlinux\t/casper/vmlinuz autoinstall ---
\tinitrd\t/casper/initrd
}
"""


def make_ubuntu_autoinstall(path_iso: str) -> None:
    """Makes a copy of an Ubuntu live-server ISO boot straight into an unattended install (kernel argument
    ``autoinstall``; the answers come from a separate CIDATA seed disk)."""
    current = read(path_iso, "/boot/grub/grub.cfg")
    if b"/casper/vmlinuz" not in current and b"vm-gui-test" not in current:
        raise ValueError("this ISO's /boot/grub/grub.cfg does not look like an Ubuntu live-server one")
    write(path_iso, "/boot/grub/grub.cfg", UBUNTU_AUTOINSTALL_GRUB)
