"""A project's GUI-test configuration (``vm-gui-test.json`` in the project's repository).

See ``docs/config.md`` for every field. Values that differ between guests can be given per OS:
``{"windows": ..., "linux": ...}``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

PER_OS = {"windows", "linux"}
STEP_ACTIONS = {
    "check", "let", "click", "double_click", "right_click", "drag", "key", "type", "wait", "wait_until",
    "shot", "window", "uia", "guest", "restart_app",
}


class ConfigError(Exception):
    pass


def pick(value, os_name: str):
    """Chooses the value for one OS when ``value`` is a ``{"windows": ..., "linux": ...}`` mapping."""
    if isinstance(value, dict) and value and set(value) <= PER_OS:
        return value.get(os_name)
    return value


@dataclass
class ProjectConfig:
    path: Path
    root: Path
    name: str
    vms: list[str]
    raw: dict
    steps: list[dict] = field(default_factory=list)

    def get(self, key: str, os_name: str, default=None):
        value = pick(self.raw.get(key, default), os_name)
        return default if value is None else value


def find_root(start: Path) -> Path:
    for p in [start, *start.parents]:
        if (p / ".git").exists():
            return p
    return start


def validate_steps(steps: list) -> None:
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise ConfigError(f"step {i}: must be an object")
        actions = [k for k in step if k in STEP_ACTIONS]
        if len(actions) != 1:
            raise ConfigError(f"step {i}: needs exactly one action of {sorted(STEP_ACTIONS)}, got {actions or list(step)}")
        only = step.get("only")
        if only is not None and only not in PER_OS:
            raise ConfigError(f"step {i}: 'only' must be 'windows' or 'linux'")
        action = actions[0]
        if action == "check" and "expr" not in step:
            raise ConfigError(f"step {i}: 'check' needs an 'expr'")
        if action == "drag" and "by" not in step and "to" not in step:
            raise ConfigError(f"step {i}: 'drag' needs 'by' [dx, dy] or 'to'")
        if action == "let" and not isinstance(step["let"], dict):
            raise ConfigError(f"step {i}: 'let' must map names to expressions")


def load(path: str | Path) -> ProjectConfig:
    path = Path(path).resolve()
    if not path.is_file():
        raise ConfigError(f"no config file at {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e
    for key in ("name", "app", "steps"):
        if key not in raw:
            raise ConfigError(f"{path}: missing '{key}'")
    root = (path.parent / raw["root"]).resolve() if raw.get("root") else find_root(path.parent)
    vms = raw.get("vms") or ["windows", "ubuntu"]
    if not isinstance(vms, list) or not vms:
        raise ConfigError(f"{path}: 'vms' must be a non-empty list of VM roles")
    validate_steps(raw["steps"])
    if raw.get("ready") is not None and not isinstance(raw["ready"], dict):
        raise ConfigError(f"{path}: 'ready' must be an object like {{\"expr\": ..., \"timeout\": 60}}")
    return ProjectConfig(path=path, root=root, name=raw["name"], vms=vms, raw=raw, steps=raw["steps"])
