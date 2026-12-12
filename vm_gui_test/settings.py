"""Per-machine settings: where VMs live, their names, sizes, users, SSH key and credential item names.

Nothing machine-specific is in the repository. Values come, in increasing priority, from the built-in defaults
below, the settings file (``GUI_TEST_SETTINGS`` or ``~/.config/vm-gui-test/settings.json``; see
``examples/settings.example.json``) and a few environment variables (``VM_ROOT``, ``GUI_TEST_SWITCH``,
``GUI_TEST_SSH_KEY``, ``GUI_TEST_<ROLE>_VM``, ``GUI_TEST_<ROLE>_HOST``).
"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULTS: dict = {
    "vm_root": None,  # VM_ROOT, else ~/VirtualMachines
    "iso_dir": None,  # default <vm_root>/iso
    "switch": "Default Switch",
    "ssh_key": "~/.ssh/gui-test_ed25519",
    "known_hosts": "~/.ssh/gui-test_known_hosts",
    "ssh_key_item": "gui-test-ssh-key",
    "checkpoint": "clean",
    "secrets": {
        "backend": "bitwarden",  # bitwarden | dpapi
        "bitwarden": {
            "password_wcm_target": None,  # Windows Credential Manager target holding the master password
            "email": None,  # account to log in with when the CLI is logged out
            "organization_id": None,  # new items go into this organization ...
            "collection": None,  # ... and this collection (by name)
        },
    },
    "vms": {
        "windows": {
            "os": "windows",
            "name": "gui-test-windows11",
            "user": "tester",
            "credential_item": None,  # default: the VM name
            "memory_gb": 8,
            "cpus": 4,
            "disk_gb": 128,
            "host": None,  # fixed address; default: asked from Hyper-V each time
            "work_dir": "C:\\GuiTest",
        },
        "ubuntu": {
            "os": "linux",
            "name": "gui-test-ubuntu",
            "user": "tester",
            "credential_item": None,
            "memory_gb": 8,
            "cpus": 4,
            "disk_gb": 64,
            "host": None,
            "work_dir": "~/gui-test",
        },
    },
}


def _merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def settings_path(env: dict | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("GUI_TEST_SETTINGS"):
        return Path(env["GUI_TEST_SETTINGS"]).expanduser()
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base).expanduser() / "vm-gui-test" / "settings.json"


@dataclass
class VmSettings:
    role: str
    os: str
    name: str
    user: str
    credential_item: str
    memory_gb: int
    cpus: int
    disk_gb: int
    host: str | None
    work_dir: str

    @property
    def is_windows(self) -> bool:
        return self.os == "windows"


@dataclass
class Settings:
    vm_root: Path
    iso_dir: Path
    switch: str
    ssh_key: Path
    known_hosts: Path
    ssh_key_item: str
    checkpoint: str
    secrets: dict
    vms: dict[str, VmSettings] = field(default_factory=dict)
    source: Path | None = None

    def vm(self, role_or_name: str) -> VmSettings:
        if role_or_name in self.vms:
            return self.vms[role_or_name]
        for vm in self.vms.values():
            if vm.name == role_or_name:
                return vm
        known = ", ".join(f"{r} ({v.name})" for r, v in self.vms.items())
        raise SettingsError(f"unknown VM '{role_or_name}'; configured: {known}")

    def vm_dir(self, vm: VmSettings) -> Path:
        return self.vm_root / "Hyper-V" / vm.name

    def public(self) -> dict:
        """The effective settings, for display (they hold no secrets)."""
        return {
            "settings_file": str(self.source) if self.source else None,
            "vm_root": str(self.vm_root),
            "iso_dir": str(self.iso_dir),
            "switch": self.switch,
            "ssh_key": str(self.ssh_key),
            "known_hosts": str(self.known_hosts),
            "ssh_key_item": self.ssh_key_item,
            "checkpoint": self.checkpoint,
            "secrets_backend": self.secrets.get("backend"),
            "vms": {r: v.__dict__ for r, v in self.vms.items()},
        }


class SettingsError(Exception):
    pass


def load(env: dict | None = None, path: Path | None = None) -> Settings:
    env = os.environ if env is None else env
    path = path or settings_path(env)
    raw = copy.deepcopy(DEFAULTS)
    source = None
    if path.is_file():
        try:
            raw = _merge(raw, json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            raise SettingsError(f"{path}: {e}") from e
        source = path

    home = Path(env.get("USERPROFILE") or env.get("HOME") or Path.home())
    vm_root = env.get("VM_ROOT") or raw.get("vm_root") or str(home / "VirtualMachines")
    vm_root_path = Path(os.path.expandvars(vm_root)).expanduser()
    iso_dir = Path(os.path.expandvars(raw.get("iso_dir") or str(vm_root_path / "iso"))).expanduser()
    vms = {}
    for role, values in raw["vms"].items():
        template = DEFAULTS["vms"]["windows" if values.get("os") == "windows" else "ubuntu"]
        values = {**template, **values}
        key = role.upper().replace("-", "_")
        if env.get(f"GUI_TEST_{key}_VM"):
            values["name"] = env[f"GUI_TEST_{key}_VM"]
        if env.get(f"GUI_TEST_{key}_HOST"):
            values["host"] = env[f"GUI_TEST_{key}_HOST"]
        if values.get("os") not in ("windows", "linux"):
            raise SettingsError(f"vms.{role}.os must be 'windows' or 'linux'")
        values["credential_item"] = values.get("credential_item") or values["name"]
        fields = VmSettings.__dataclass_fields__
        vms[role] = VmSettings(role=role, **{k: v for k, v in values.items() if k in fields})
    return Settings(
        vm_root=vm_root_path,
        iso_dir=iso_dir,
        switch=env.get("GUI_TEST_SWITCH") or raw["switch"],
        ssh_key=Path(os.path.expandvars(env.get("GUI_TEST_SSH_KEY") or raw["ssh_key"])).expanduser(),
        known_hosts=Path(os.path.expandvars(raw["known_hosts"])).expanduser(),
        ssh_key_item=raw["ssh_key_item"],
        checkpoint=raw["checkpoint"],
        secrets=raw["secrets"],
        vms=vms,
        source=source,
    )
