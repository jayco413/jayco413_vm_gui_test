"""One key-combination syntax for both guests: ``ctrl+shift+Tab``, ``Return``, ``F4``, ``a``.

Linux gets xdotool key names; Windows gets virtual-key codes for the Hyper-V synthetic keyboard.
"""
from __future__ import annotations

_VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "super": 0x5B, "win": 0x5B,
    "return": 0x0D, "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "page_up": 0x21, "prior": 0x21, "pagedown": 0x22, "page_down": 0x22, "next": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "menu": 0x5D, "apps": 0x5D,
    "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
}
_X = {
    "ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "super": "super", "win": "super",
    "return": "Return", "enter": "Return", "tab": "Tab", "escape": "Escape", "esc": "Escape", "space": "space",
    "backspace": "BackSpace", "delete": "Delete", "insert": "Insert", "home": "Home", "end": "End",
    "pageup": "Prior", "page_up": "Prior", "prior": "Prior", "pagedown": "Next", "page_down": "Next", "next": "Next",
    "left": "Left", "up": "Up", "right": "Right", "down": "Down", "menu": "Menu", "apps": "Menu",
    "plus": "plus", "minus": "minus", "comma": "comma", "period": "period",
}


class KeyError_(ValueError):
    pass


def _parts(combo: str) -> list[str]:
    parts = [p.strip() for p in combo.split("+")]
    if not combo or any(not p for p in parts):
        raise KeyError_(f"bad key combination '{combo}'")
    return parts


def vk(name: str) -> int:
    low = name.lower()
    if low in _VK:
        return _VK[low]
    if len(name) == 1 and name.isalnum():
        return ord(name.upper())
    if low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
        return 0x6F + int(low[1:])
    raise KeyError_(f"unknown key '{name}'")


def to_windows(combo: str) -> str:
    """hv-input step for a combination: ``key:13`` or ``combo:17+9``."""
    codes = [vk(p) for p in _parts(combo)]
    return f"key:{codes[0]}" if len(codes) == 1 else "combo:" + "+".join(str(c) for c in codes)


def to_xdotool(combo: str) -> str:
    out = []
    for p in _parts(combo):
        low = p.lower()
        if low in _X:
            out.append(_X[low])
        elif len(p) == 1 and p.isalnum():
            out.append(p.lower())
        elif low.startswith("f") and low[1:].isdigit():
            vk(p)  # validates the range
            out.append(p.upper())
        else:
            raise KeyError_(f"unknown key '{p}'")
    return "+".join(out)
