"""Runs a project's GUI test on one VM: build, restore the clean checkpoint, copy the app in, start it, run the
steps, collect screenshots and errors, report PASS/FAIL per step."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from vm_gui_test import expr
from vm_gui_test.config import ProjectConfig, pick
from vm_gui_test.drivers import Driver, LinuxDriver, WindowsDriver
from vm_gui_test.host import HostError, HyperV, Ssh
from vm_gui_test.settings import Settings, VmSettings


@dataclass
class Result:
    vm: str
    passed: int = 0
    failed: int = 0
    lines: list[str] = field(default_factory=list)
    error: str | None = None

    def record(self, ok: bool, name: str, detail: str = "") -> None:
        line = f"{'PASS' if ok else 'FAIL'} {name}" + (f" ({detail})" if detail else "")
        print(f"  [{self.vm}] {line}", flush=True)
        self.lines.append(line)
        if ok:
            self.passed += 1
        else:
            self.failed += 1

    @property
    def ok(self) -> bool:
        return self.failed == 0 and self.error is None


def build(cfg: ProjectConfig, os_name: str, out: Path, values: dict) -> Path:
    """Runs the project's build command for this OS on the host and returns the artifact path."""
    command = cfg.get("build", os_name)
    artifact = cfg.get("artifact", os_name)
    if not artifact:
        raise HostError(f"'artifact' is not set for {os_name}")
    artifact_path = Path(expr.fill(artifact, values))
    if not artifact_path.is_absolute():
        artifact_path = cfg.root / artifact_path
    if command:
        print(f"build ({os_name}): {expr.fill(command, values)}", flush=True)
        r = subprocess.run(expr.fill(command, values), shell=True, cwd=cfg.root)
        if r.returncode:
            raise HostError(f"build for {os_name} failed with exit code {r.returncode}")
    if not artifact_path.exists():
        raise HostError(f"artifact {artifact_path} does not exist (build it, or fix 'artifact')")
    return artifact_path


def connect(settings: Settings, vm: VmSettings, hyperv: HyperV, start: bool = True, timeout: float = 300) -> Ssh:
    """Makes sure the VM runs and answers SSH, and returns a connection to it."""
    if not settings.ssh_key.exists():
        raise HostError(f"no SSH key at {settings.ssh_key}: run 'python -m vm_gui_test vm key' (restores it from "
                        "the secret store, or creates one)")
    if vm.host:
        host = vm.host
    else:
        if start:
            info = hyperv.info(vm.name)
            if info["state"] != "Running":
                print(f"starting {vm.name}", flush=True)
                hyperv.action(vm.name, "start")
        host = hyperv.ip(vm.name, timeout=timeout)
        if not host:
            raise HostError(f"{vm.name} reports no IPv4 address (is it running, with the Hyper-V integration "
                            "services / hv-kvp-daemon?); or set vms.<role>.host")
    ssh = Ssh(host, vm.user, settings.ssh_key, settings.known_hosts, vm.name)
    deadline = time.time() + timeout
    while not ssh.ok():
        if time.time() > deadline:
            raise HostError(f"{vm.name} ({host}) does not answer SSH as {vm.user}")
        time.sleep(5)
        if not vm.host:
            host = hyperv.ip(vm.name) or host
            ssh.host = host
    return ssh


class Session:
    """Executes the steps against one driver."""

    def __init__(self, cfg: ProjectConfig, driver: Driver, result: Result, out: Path, values: dict):
        self.cfg, self.d, self.result, self.out, self.values = cfg, driver, result, out, values
        self.vars: dict = {}
        self.state: dict = {}
        self.windows: list | None = None
        self.os = driver.os_name

    # --- state -------------------------------------------------------------------------------------------------
    def refresh(self, need_windows: bool = False) -> None:
        if self.d.state_file:
            # The app writes its state after it has handled the input, and a busy guest (a fresh VM still indexing
            # and scanning) can be seconds late: wait until two reads in a row agree.
            self.state = self._stable_state()
        self.windows = self.d.list_windows() if need_windows else None

    def _stable_state(self) -> dict:
        previous, failures, deadline = None, 0, time.monotonic() + 8
        while True:
            try:
                current = self.d.read_state()
            except (HostError, json.JSONDecodeError):
                failures += 1
                if failures >= 10:
                    raise
                time.sleep(0.5)
                continue
            if current == previous or time.monotonic() > deadline:
                return current
            previous = current
            time.sleep(0.4)

    def ns(self) -> dict:
        return expr.namespace(self.state, self.windows, self.vars)

    def evaluate(self, expression):
        uses_windows = isinstance(expression, str) and "wins" in expression
        self.refresh(need_windows=uses_windows)
        return expr.evaluate(expression, self.ns())

    def text(self, value) -> str:
        return expr.fill(str(value), {**self.values, **self.vars})

    # --- app ---------------------------------------------------------------------------------------------------
    def launch_spec(self) -> dict:
        cfg, os_name = self.cfg, self.os
        spec = {
            "app": self.text(cfg.get("app", os_name)),
            "args": [self.text(a) for a in cfg.get("args", os_name, [])],
            "env": {k: self.text(v) for k, v in (cfg.get("env", os_name, {}) or {}).items()},
            "unset_env": cfg.get("unset_env", os_name, []),
            "cwd": self.text(cfg.get("cwd", os_name)) if cfg.get("cwd", os_name) else None,
            "process": cfg.get("process", os_name),
            "title": cfg.get("title", os_name),
            "window": cfg.get("window", os_name),
            "timeout": cfg.get("start_timeout", os_name, 60),
            "state_file": None,
        }
        state_env = cfg.get("state_env", os_name)
        if state_env:
            spec["state_file"] = self.values["state_file"]
            spec["env"][state_env] = self.values["state_file"]
        return spec

    def start(self) -> bool:
        info = self.d.start_app(self.launch_spec())
        self.result.record(bool(info.get("started")), "app starts", str(info.get("title") or info.get("output") or ""))
        if not info.get("started"):
            return False
        ready = self.cfg.get("ready", self.os)
        if ready:
            ok = self.wait_until(ready.get("expr"), float(ready.get("timeout", 60)))
            self.result.record(ok, ready.get("name", "app is ready"), "" if ok else str(ready.get("expr")))
            return ok
        return True

    def wait_until(self, expression, timeout: float) -> bool:
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                if self.evaluate(expression):
                    return True
            except (expr.ExprError, HostError, json.JSONDecodeError) as e:
                last = e
            time.sleep(0.5)
        if last:
            print(f"  [{self.result.vm}] last error while waiting: {last}", flush=True)
        return False

    # --- steps -------------------------------------------------------------------------------------------------
    def run_steps(self, steps: list[dict]) -> None:
        for i, step in enumerate(steps, 1):
            only = step.get("only")
            if only and only != self.os:
                continue
            try:
                self.step(step)
            except (expr.ExprError, HostError, json.JSONDecodeError, subprocess.TimeoutExpired) as e:
                name = step.get("name") or step.get("check") or f"step {i}"
                self.result.record(False, str(name), str(e)[:300])
                if step.get("stop_on_fail", self.cfg.raw.get("stop_on_fail", False)):
                    break

    def step(self, step: dict) -> None:
        d = self.d
        if "check" in step:
            got = self.evaluate(step["expr"])
            if "equals" in step:
                ok = got == step["equals"] or (isinstance(got, float) and got == float(step["equals"]))
                detail = f"{got!r}" if ok else f"expected {step['equals']!r}, got {got!r}"
            elif "contains" in step:
                ok = step["contains"] in (got or "")
                detail = f"{got!r}"[:120]
            elif "matches" in step:
                ok = bool(re.search(step["matches"], str(got)))
                detail = f"{got!r}"[:120]
            else:
                ok, detail = bool(got), ("" if got is True else f"{got!r}"[:120])
            self.result.record(ok, self.text(step["check"]), detail)
        elif "let" in step:
            for name, expression in step["let"].items():
                self.vars[name] = self.evaluate(expression)
        elif "click" in step or "double_click" in step or "right_click" in step:
            key = next(k for k in ("click", "double_click", "right_click") if k in step)
            x, y = expr.point(self.evaluate(step[key]))
            d.click(x, y, button=2 if key == "right_click" else 1, double=key == "double_click")
        elif "drag" in step:
            x, y = expr.point(self.evaluate(step["drag"]))
            if "to" in step:
                x2, y2 = expr.point(self.evaluate(step["to"]))
            else:
                dx, dy = expr.point(step["by"])
                x2, y2 = x + dx, y + dy
            d.drag(x, y, x2, y2)
        elif "key" in step:
            d.key(step["key"])
        elif "type" in step:
            d.type_text(self.text(pick(step["type"], self.os)))
        elif "wait" in step:
            time.sleep(float(step["wait"]))
        elif "wait_until" in step:
            ok = self.wait_until(step["wait_until"], float(step.get("timeout", 30)))
            self.result.record(ok, self.text(step.get("name", f"wait until {step['wait_until']}")))
        elif "shot" in step:
            d.screenshot(self.out / f"{step['shot']}.png")
        elif "window" in step:
            pattern = self.text(step["window"])
            timeout = float(step.get("timeout", 15))
            deadline = time.time() + timeout
            found = None
            while True:
                found = next((x for x in d.list_windows() if re.search(pattern, x.get("title", ""))), None)
                if found or time.time() > deadline or step.get("exists", True) is False:
                    break
                time.sleep(1)
            want = step.get("exists", True)
            label = step.get("name", f"window '{pattern}' {'exists' if want else 'is gone'}")
            self.result.record(bool(found) == want, self.text(label), found.get("title", "") if found else "")
        elif "uia" in step:
            process = step.get("process") or self.cfg.get("process", self.os)
            lines = d.uia(process, self.text(step["uia"]))
            errors = [line for line in lines if line.startswith("error")]
            self.result.record(not errors, self.text(step.get("name", f"uia {step['uia']}")),
                               "; ".join(errors)[:300] or "; ".join(lines)[-200:])
        elif "guest" in step:
            command = pick(step["guest"], self.os)
            if command:
                output = d.guest(self.text(command))
                if "expect" in step:
                    ok = bool(re.search(step["expect"], output))
                    self.result.record(ok, self.text(step.get("name", f"guest: {command}")), output.strip()[-200:])
        elif "restart_app" in step:
            self.start()


def run_on_vm(cfg: ProjectConfig, settings: Settings, role: str, out_root: Path, artifact: Path,
              restore: bool, hyperv: HyperV | None = None) -> Result:
    vm = settings.vm(role)
    hyperv = hyperv or HyperV()
    result = Result(vm=role)
    out = out_root / role
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    driver: Driver | None = None
    try:
        checkpoint = cfg.raw.get("checkpoint", settings.checkpoint)
        if restore and checkpoint and not vm.host:
            print(f"[{role}] restoring checkpoint '{checkpoint}' of {vm.name}", flush=True)
            hyperv.action(vm.name, "restore", checkpoint=checkpoint)
        ssh = connect(settings, vm, hyperv)
        driver_cls = WindowsDriver if vm.is_windows else LinuxDriver
        driver = driver_cls(ssh, vm.name, vm.work_dir, settle=float(cfg.raw.get("settle", 0.8)))
        project_dir = driver.path(cfg.name)
        app_dir = driver.sep.join([project_dir, "app"])
        values = {
            "work": project_dir, "app_dir": app_dir, "files": driver.sep.join([project_dir, "files"]),
            "state_file": driver.sep.join([project_dir, "state.json"]), "sep": driver.sep,
        }
        print(f"[{role}] {vm.name} at {ssh.host}: copying the app in", flush=True)
        driver.prepare(project_dir)
        driver.work = project_dir
        driver.upload_dir(artifact, app_dir)
        for item in cfg.raw.get("files", []):
            source = cfg.root / os.path.expandvars(item["from"])
            if "$" in str(source) or not source.exists():
                raise HostError(f"file to copy not found: {item['from']} (an environment variable in it may be unset)")
            target = driver.sep.join([values["files"], *item.get("to", source.name).split("/")])
            parent = target.rsplit(driver.sep, 1)[0]
            driver.guest(f"mkdir -p '{parent}'" if driver.sep == "/" else
                         f"New-Item -ItemType Directory -Force '{parent}' | Out-Null", check=True)
            ssh.put(source, target.replace("\\", "/"))
        session = Session(cfg, driver, result, out, values)
        for command in cfg.get("install", driver.os_name, []):
            output = driver.guest(session.text(command), check=False)
            print(f"[{role}] install: {command}\n{output.strip()[-400:]}", flush=True)
        if session.start():
            session.run_steps(cfg.steps)
            if cfg.raw.get("final_shot", True):
                driver.screenshot(out / "zz-end.png")
        errors = driver.stop_app(cfg.raw.get("error_ignore", []))
        if cfg.raw.get("check_errors", True):
            result.record(not errors.strip(), "no unhandled exceptions logged", errors.strip()[:300])
    except (HostError, subprocess.TimeoutExpired, expr.ExprError) as e:
        result.error = str(e)
        print(f"[{role}] ERROR {e}", flush=True)
    finally:
        if driver:
            driver.close()
    (out / "result.json").write_text(json.dumps(result.__dict__, indent=2))
    print(f"[{role}] {result.passed} passed, {result.failed} failed" + (f", error: {result.error}" if result.error else ""),
          flush=True)
    return result
