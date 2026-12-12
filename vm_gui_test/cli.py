"""Command line: ``python -m vm_gui_test <command>``. Nothing here elevates."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from vm_gui_test import __version__, config, runner
from vm_gui_test import settings as settings_mod
from vm_gui_test.host import SETUP, HostError, HyperV
from vm_gui_test.secrets_store import SecretError


def cmd_run(args, settings) -> int:
    cfg = config.load(args.config)
    roles = args.vm or cfg.vms
    out = Path(args.out or (cfg.root / "vm-gui-test-output")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    print(f"{cfg.name}: {', '.join(roles)} -> {out}", flush=True)
    artifacts: dict[str, Path] = {}
    results = []
    for role in roles:
        vm = settings.vm(role)
        if vm.os not in artifacts:
            values = {"out": str(out / "build" / vm.os), "root": str(cfg.root), "os": vm.os}
            if args.no_build:
                cfg.raw = {**cfg.raw, "build": None}
            artifacts[vm.os] = runner.build(cfg, vm.os, out, values)
        results.append(runner.run_on_vm(cfg, settings, role, out, artifacts[vm.os], restore=not args.no_restore))
    summary = {r.vm: {"passed": r.passed, "failed": r.failed, "error": r.error} for r in results}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print("summary: " + "; ".join(f"{r.vm} {r.passed} passed, {r.failed} failed" + (" (error)" if r.error else "")
                                  for r in results))
    return 0 if all(r.ok for r in results) else 1


def cmd_vm(args, settings) -> int:
    hyperv = HyperV()
    action = args.action
    if action == "list":
        for role, vm in settings.vms.items():
            try:
                info = hyperv.info(vm.name)
                state = f"{info['state']} {','.join(info['ipv4'])} checkpoints: {','.join(info['checkpoints']) or '-'}"
            except HostError as e:
                state = f"missing ({str(e)[:80]})"
            print(f"{role:10} {vm.name:24} {vm.os:8} {state}")
        return 0
    if action == "create":
        from vm_gui_test import vmcreate

        vm = vmcreate.create(settings, args.target, name=args.name, iso=Path(args.iso) if args.iso else None,
                             image_name=args.image_name, product_key=args.product_key, timeout_min=args.timeout)
        if args.name:
            settings.vms[args.target] = vm
        rows = vmcreate.verify(settings, args.target, Path(args.out or ".").resolve())
        return 0 if all(ok for ok, _, _ in rows) else 1
    if action == "verify":
        from vm_gui_test import vmcreate

        rows = vmcreate.verify(settings, args.target, Path(args.out or ".").resolve())
        return 0 if all(ok for ok, _, _ in rows) else 1
    if action == "delete":
        from vm_gui_test import vmcreate

        role = args.target in settings.vms
        name = settings.vm(args.target).name if role else args.target
        if not args.yes:
            print(f"refusing to delete '{name}' without --yes")
            return 2
        print(vmcreate.delete(settings, name))
        if not args.keep_credentials:
            from vm_gui_test.secrets_store import open_store

            item = settings.vm(args.target).credential_item if role else name
            with open_store(settings.secrets) as store:
                if store.delete(item):
                    print(f"deleted the stored password '{item}'")
        return 0
    if action == "key":
        from vm_gui_test import vmcreate
        from vm_gui_test.secrets_store import open_store

        with open_store(settings.secrets) as store:
            print(vmcreate.ensure_ssh_key(settings, store))
        return 0
    vm = settings.vm(args.target)
    if action == "ssh":
        ssh = runner.connect(settings, vm, hyperv)
        command = " ".join(args.command) if args.command else None
        if command:
            sys.stdout.write(ssh.run(command, check=False))
            return 0
        import subprocess

        return subprocess.call(["ssh", *ssh.options, ssh.target])
    mapping = {"start": "start", "stop": "stop", "restart": "restart", "restore": "restore",
               "checkpoint": "checkpoint", "status": "info", "turnoff": "turnoff"}
    if action == "status":
        print(json.dumps(hyperv.info(vm.name), indent=2))
        return 0
    info = hyperv.action(vm.name, mapping[action], checkpoint=args.checkpoint or settings.checkpoint)
    print(json.dumps(info, indent=2))
    if action in ("start", "restore", "restart") and args.wait:
        t0 = time.time()
        runner.connect(settings, vm, hyperv)
        print(f"{vm.name} answers SSH after {int(time.time() - t0)} s")
    return 0


def cmd_settings(args, settings) -> int:
    print(json.dumps(settings.public(), indent=2))
    print(f"settings file: {settings_mod.settings_path()} ({'found' if settings.source else 'not present; defaults'})")
    return 0


def cmd_host(args, settings) -> int:
    script = SETUP / "Install-HostPrerequisites.ps1"
    print("One-time host setup (the only step that needs an elevated PowerShell):")
    print(f"  {script}")
    try:
        HyperV().info(next(iter(settings.vms.values())).name)
        print("Hyper-V answers this (non-elevated) user: the prerequisites look fine.")
    except HostError as e:
        print(f"Hyper-V check: {e}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vm-gui-test", description="Real-desktop GUI tests on Hyper-V VMs.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="build the app, copy it into the VMs and run the project's GUI test")
    run.add_argument("config", help="the project's vm-gui-test.json")
    run.add_argument("--vm", action="append", help="VM role to test (repeatable; default: the config's 'vms')")
    run.add_argument("--out", help="output folder (default: <project>/vm-gui-test-output)")
    run.add_argument("--no-build", action="store_true", help="use the existing artifact")
    run.add_argument("--no-restore", action="store_true", help="do not restore the clean checkpoint first")
    run.set_defaults(func=cmd_run)

    vm = sub.add_parser("vm", help="create, verify, start, stop, restore or delete the test VMs")
    vm.add_argument("action", choices=["list", "create", "verify", "delete", "start", "stop", "turnoff", "restart",
                                       "restore", "checkpoint", "status", "ssh", "key"])
    vm.add_argument("target", nargs="?", default="", help="VM role (windows, ubuntu) or, for delete, a VM name")
    vm.add_argument("command", nargs="*", help="for ssh: a command to run")
    vm.add_argument("--name", help="create: VM name (default: from settings)")
    vm.add_argument("--iso", help="create: install ISO (Windows: required unless exactly one *win*11*.iso is in the ISO folder)")
    vm.add_argument("--image-name", default="Windows 11 Pro", help="create (Windows): edition in the ISO")
    vm.add_argument("--product-key", help="create (Windows): product key (default: none)")
    vm.add_argument("--timeout", type=int, default=120, help="create: minutes to wait for the install")
    vm.add_argument("--checkpoint", help="checkpoint name (default: from settings)")
    vm.add_argument("--wait", action="store_true", help="start/restore/restart: wait until SSH answers")
    vm.add_argument("--out", help="verify: folder for the screenshot")
    vm.add_argument("--yes", action="store_true", help="delete: confirm")
    vm.add_argument("--keep-credentials", action="store_true", help="delete: keep the VM's stored password")
    vm.set_defaults(func=cmd_vm)

    s = sub.add_parser("settings", help="print the effective per-machine settings")
    s.set_defaults(func=cmd_settings)
    h = sub.add_parser("host", help="where the one-time (elevated) host setup script is, and whether it is needed")
    h.set_defaults(func=cmd_host)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = settings_mod.load()
        if args.command == "vm" and args.action not in ("list", "key", "delete") and not args.target:
            print("name a VM role, for example: vm verify ubuntu", file=sys.stderr)
            return 2
        return args.func(args, settings)
    except (HostError, SecretError, config.ConfigError, settings_mod.SettingsError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

