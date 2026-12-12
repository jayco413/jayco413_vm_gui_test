"""Guest drivers: the same operations on Ubuntu (xdotool over SSH) and Windows (Hyper-V synthetic input from the
host, everything else over SSH and in the desktop session through a scheduled task)."""
from __future__ import annotations

import json
import shutil
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from vm_gui_test import keys
from vm_gui_test.host import GUEST, HostError, HvInput, HyperV, Ssh, quote_ps, quote_sh


def _json_lines(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


class Driver:
    os_name = ""
    sep = "/"

    def __init__(self, ssh: Ssh, vm_name: str, work_dir: str, settle: float = 0.8):
        self.ssh, self.vm_name, self.work, self.settle = ssh, vm_name, work_dir, settle
        self.state_file: str | None = None
        self.unit = "gui-test-app"
        self.process: str | None = None

    def path(self, *parts: str) -> str:
        return self.sep.join([self.work.rstrip("/\\"), *parts])

    def close(self) -> None:
        pass


class LinuxDriver(Driver):
    os_name = "linux"

    def __init__(self, ssh: Ssh, vm_name: str, work_dir: str, settle: float = 0.8):
        super().__init__(ssh, vm_name, work_dir, settle)
        if self.work.startswith("~/"):
            home = ssh.run("echo $HOME").strip()
            self.work = home + self.work[1:]
        self.tools = self.path("tools")

    def x(self, command: str, check: bool = True) -> str:
        return self.ssh.run(f". {quote_sh(self.tools + '/desktop-env.sh')}; {command}", check=check)

    def prepare(self, project_dir: str) -> None:
        self.ssh.run(f"mkdir -p {quote_sh(self.tools)} {quote_sh(project_dir)}")
        for f in (GUEST / "linux").iterdir():
            self.ssh.put(f, self.tools + "/")
        self.ssh.run(f"chmod +x {quote_sh(self.tools)}/*.sh; bash {quote_sh(self.tools + '/unlock.sh')}", check=False)

    def upload_dir(self, local: Path, remote: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "payload.tgz"
            with tarfile.open(archive, "w:gz") as tar:
                if local.is_dir():
                    for child in sorted(local.iterdir()):
                        tar.add(child, arcname=child.name)
                else:
                    tar.add(local, arcname=local.name)
            self.ssh.run(f"rm -rf {quote_sh(remote)} && mkdir -p {quote_sh(remote)}")
            self.ssh.put(archive, remote + "/payload.tgz")
        self.ssh.run(f"cd {quote_sh(remote)} && tar xzf payload.tgz && rm payload.tgz")

    def guest(self, command: str, check: bool = False) -> str:
        return self.ssh.run(f"cd {quote_sh(self.work)} && {command}", check=check, timeout=1800)

    def start_app(self, spec: dict) -> dict:
        self.state_file = spec.get("state_file")
        self.unit = spec.setdefault("unit", "gui-test-app")
        local = Path(tempfile.mkdtemp()) / "launch.json"
        local.write_text(json.dumps(spec))
        self.ssh.put(local, self.path("launch.json"))
        shutil.rmtree(local.parent, ignore_errors=True)
        out = self.ssh.run(f"bash {quote_sh(self.tools + '/start-app.sh')} {quote_sh(self.path('launch.json'))}",
                           timeout=int(spec.get("timeout") or 60) + 60)
        lines = _json_lines(out)
        return lines[-1] if lines else {"started": False, "output": out[-300:]}

    def read_state(self) -> dict:
        return json.loads(self.ssh.run(f"cat {quote_sh(self.state_file)}"))

    def list_windows(self) -> list[dict]:
        return _json_lines(self.ssh.run(f"bash {quote_sh(self.tools + '/windows.sh')}", check=False))

    def click(self, x: int, y: int, button: int = 1, double: bool = False) -> None:
        repeat = "--repeat 2 --delay 80 " if double else ""
        self.x(f"xdotool mousemove {x} {y} sleep 0.15 click {repeat}{button}")
        time.sleep(self.settle)

    def drag(self, x: int, y: int, x2: int, y2: int, steps: int = 5) -> None:
        moves = " ".join(f"mousemove {x + (x2 - x) * k // steps} {y + (y2 - y) * k // steps} sleep 0.05"
                         for k in range(1, steps + 1))
        self.x(f"xdotool mousemove {x} {y} sleep 0.2 mousedown 1 sleep 0.1 {moves} mouseup 1")
        time.sleep(self.settle)

    def key(self, combo: str) -> None:
        self.x(f"xdotool key --clearmodifiers {quote_sh(keys.to_xdotool(combo))}")
        time.sleep(self.settle)

    def type_text(self, text: str) -> None:
        self.x(f"xdotool type --delay 20 -- {quote_sh(text)}")
        time.sleep(self.settle)

    def screenshot(self, out: Path) -> None:
        remote = "/tmp/vm-gui-test-shot.png"
        self.x(f"import -window root {remote}")
        self.ssh.get(remote, out)

    def uia(self, process: str, steps: str) -> list[str]:
        raise HostError("UI Automation steps run on Windows guests only (use 'only': 'windows')")

    def stop_app(self, ignore: list[str]) -> str:
        self.ssh.run(f"systemctl --user stop {quote_sh(self.unit)} 2>/dev/null; true", check=False)
        log = self.ssh.run(f"journalctl --user -u {quote_sh(self.unit)} --no-pager -q -o cat 2>/dev/null"
                           " | grep -i -E 'unhandled|exception' | head -20", check=False)
        lines = [line for line in log.splitlines() if not any(i.lower() in line.lower() for i in ignore)]
        return "\n".join(lines[:5])


class WindowsDriver(Driver):
    os_name = "windows"
    sep = "\\"

    def __init__(self, ssh: Ssh, vm_name: str, work_dir: str, settle: float = 0.8):
        super().__init__(ssh, vm_name, work_dir, settle)
        self.tools = self.path("tools")
        self.hyperv = HyperV()
        self._input: HvInput | None = None

    def ps(self, command: str, check: bool = True, timeout: float | None = 600) -> str:
        return self.ssh.run(command, check=check, timeout=timeout).replace("\r", "")

    @property
    def input(self) -> HvInput:
        if self._input is None:
            self._input = HvInput(self.vm_name)
        return self._input

    def close(self) -> None:
        if self._input:
            self._input.close()
            self._input = None

    def prepare(self, project_dir: str) -> None:
        self.ps(f"New-Item -ItemType Directory -Force {quote_ps(self.tools)}, {quote_ps(project_dir)} | Out-Null")
        for f in (GUEST / "windows").iterdir():
            self.ssh.put(f, self.tools.replace("\\", "/") + "/")

    def desktop(self, script: str, arguments: str = "", timeout: int = 300) -> str:
        """Runs a guest script in the signed-in user's desktop session and returns its output."""
        runner = self.tools + "\\run-on-desktop.ps1"
        return self.ps(f"& {quote_ps(runner)} -Script {quote_ps(script)} -Arguments {quote_ps(arguments)} "
                       f"-TimeoutSeconds {timeout}", timeout=timeout + 60)

    def upload_dir(self, local: Path, remote: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "payload.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                if local.is_dir():
                    for f in sorted(local.rglob("*")):
                        if f.is_file():
                            z.write(f, f.relative_to(local).as_posix())
                else:
                    z.write(local, local.name)
            self.ps(f"Remove-Item -Recurse -Force {quote_ps(remote)} -ErrorAction SilentlyContinue; "
                    f"New-Item -ItemType Directory -Force {quote_ps(remote)} | Out-Null")
            self.ssh.put(archive, remote.replace("\\", "/") + "/payload.zip")
        zip_path = remote + "\\payload.zip"
        self.ps(f"Expand-Archive -Force {quote_ps(zip_path)} {quote_ps(remote)}; Remove-Item {quote_ps(zip_path)}",
                timeout=1800)

    def guest(self, command: str, check: bool = False) -> str:
        return self.ps(f"Set-Location {quote_ps(self.work)}; {command}", check=check, timeout=1800)

    def start_app(self, spec: dict) -> dict:
        self.state_file = spec.get("state_file")
        self.process = spec.get("process")
        self.started_at = time.time()
        local = Path(tempfile.mkdtemp()) / "launch.json"
        local.write_text(json.dumps(spec))
        self.ssh.put(local, self.path("launch.json").replace("\\", "/"))
        shutil.rmtree(local.parent, ignore_errors=True)
        out = self.desktop(self.tools + "\\start-app.ps1", f"-Spec '{self.path('launch.json')}'",
                           int(spec.get("timeout") or 60) + 60)
        lines = _json_lines(out)
        return lines[-1] if lines else {"started": False, "output": out[-300:]}

    def read_state(self) -> dict:
        return json.loads(self.ps(f"Get-Content -Raw {quote_ps(self.state_file)}"))

    def list_windows(self) -> list[dict]:
        return _json_lines(self.desktop(self.tools + "\\windows.ps1", "", 60))

    def click(self, x: int, y: int, button: int = 1, double: bool = False) -> None:
        tail = f";wait:80;click:{button}" if double else ""
        self.input.send(f"move:{x},{y};wait:150;click:{button}{tail}")
        time.sleep(self.settle)

    def drag(self, x: int, y: int, x2: int, y2: int, steps: int = 5) -> None:
        moves = ";".join(f"move:{x + (x2 - x) * k // steps},{y + (y2 - y) * k // steps}" for k in range(1, steps + 1))
        self.input.send(f"move:{x},{y};wait:150;down;{moves};up")
        time.sleep(self.settle)

    def key(self, combo: str) -> None:
        self.input.send(keys.to_windows(combo))
        time.sleep(self.settle)

    def type_text(self, text: str) -> None:
        if ";" in text or "\n" in text:
            raise HostError("text to type on Windows may not contain ';' or new lines")
        self.input.send(f"text:{text}")
        time.sleep(self.settle)

    def screenshot(self, out: Path) -> None:
        self.hyperv.screenshot(self.vm_name, out)

    def uia(self, process: str, steps: str) -> list[str]:
        out = self.desktop(self.tools + "\\uia.ps1", f"-Process {quote_ps(process)} -Steps {quote_ps(steps)}", 300)
        return [line for line in out.splitlines() if line.strip()]

    def stop_app(self, ignore: list[str]) -> str:
        if self.process:
            self.ps(f"Get-Process {quote_ps(self.process)} -ErrorAction SilentlyContinue | Stop-Process -Force",
                    check=False)
        name = self.process or ""
        since = int(time.time() - getattr(self, "started_at", time.time())) + 60
        log = self.ps(
            f"Get-WinEvent -FilterHashtable @{{LogName='Application'; Level=2; StartTime=(Get-Date).AddSeconds(-{since})}} "
            "-ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -in '.NET Runtime','Application Error' "
            f"-and $_.Message -like {quote_ps('*' + name + '*')} }} | Select-Object -First 5 -ExpandProperty Message",
            check=False)
        lines = [line for line in log.splitlines() if not any(i.lower() in line.lower() for i in ignore)]
        return "\n".join(lines[:5])
