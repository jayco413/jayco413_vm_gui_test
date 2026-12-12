"""Expressions in a project's steps: small Python expressions over the app's state and the window list.

Names available: ``s`` (the app's state JSON, ``{}`` if it writes none), ``w`` (``s['windows']`` keyed by title,
when present), ``wins`` (the guest's visible windows: title, rect, foreground), every ``let`` variable, and the
helpers below. The config file belongs to the project under test and is trusted like its build script; expressions
get no builtins beyond the ones listed.
"""
from __future__ import annotations

import re
import string

SAFE_BUILTINS = {
    "len": len, "round": round, "abs": abs, "min": min, "max": max, "any": any, "all": all, "sorted": sorted,
    "str": str, "int": int, "float": float, "bool": bool, "tuple": tuple, "list": list, "dict": dict, "set": set,
    "sum": sum, "next": next, "enumerate": enumerate, "zip": zip, "range": range, "isinstance": isinstance,
    "True": True, "False": False, "None": None,
}


def center(r):
    """Centre of a rectangle [x, y, width, height]."""
    return (int(r[0] + r[2] // 2), int(r[1] + r[3] // 2))


def right(r, inset):
    """A point ``inset`` pixels in from the right edge, vertically centred (title-bar buttons)."""
    return (int(r[0] + r[2] - inset), int(r[1] + r[3] // 2))


def left(r, inset):
    """A point ``inset`` pixels in from the left edge, vertically centred."""
    return (int(r[0] + inset), int(r[1] + r[3] // 2))


def corner(r, inset=3):
    """A point just inside the bottom-right corner (resize grip)."""
    return (int(r[0] + r[2] - inset), int(r[1] + r[3] - inset))


def find(items, **match):
    """The first dict in ``items`` whose fields equal (or, for strings, regex-match) the given values."""
    for item in items or []:
        if all((isinstance(v, str) and isinstance(item.get(k), str) and re.search(v, item[k])) or item.get(k) == v
               for k, v in match.items()):
            return item
    return None


HELPERS = {"center": center, "right": right, "left": left, "corner": corner, "find": find, "re": re}


class ExprError(Exception):
    pass


def namespace(state: dict | None, windows: list | None, variables: dict) -> dict:
    state = state or {}
    ns = dict(HELPERS)
    ns.update(variables)
    ns["s"] = state
    wl = state.get("windows") if isinstance(state, dict) else None
    ns["w"] = {x.get("title"): x for x in wl if isinstance(x, dict)} if isinstance(wl, list) else {}
    ns["wins"] = windows or []
    return ns


def evaluate(expression, ns: dict):
    if not isinstance(expression, str):
        return expression
    try:
        # One namespace as globals, so lambdas defined with 'let' can use the helpers (pass them 's' explicitly).
        return eval(compile(expression, "<step>", "eval"), {**ns, "__builtins__": SAFE_BUILTINS})  # noqa: S307
    except Exception as e:  # the message goes into the step's FAIL line
        raise ExprError(f"{expression}: {type(e).__name__}: {e}") from e


def point(value) -> tuple[int, int]:
    """Accepts (x, y), [x, y], "x,y" or "x y"."""
    if isinstance(value, str):
        parts = re.split(r"[,\s]+", value.strip())
        value = parts
    try:
        x, y = value
        return int(round(float(x))), int(round(float(y)))
    except (TypeError, ValueError) as e:
        raise ExprError(f"not a point: {value!r}") from e


class _Format(string.Formatter):
    def get_value(self, key, args, kwargs):
        if isinstance(key, str) and key not in kwargs:
            raise ExprError(f"unknown placeholder {{{key}}}")
        return super().get_value(key, args, kwargs)


def fill(text: str, values: dict) -> str:
    """Replaces ``{name}`` placeholders; ``{{`` and ``}}`` stay literal braces."""
    return _Format().format(text, **values) if isinstance(text, str) else text
