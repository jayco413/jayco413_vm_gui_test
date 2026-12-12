"""Host-side helpers: Hyper-V (through the PowerShell scripts in ``hyperv/`` and ``setup/``) and SSH/SCP.

Nothing here elevates. Hyper-V calls need membership of the local "Hyper-V Administrators" group.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
HYPERV = PACKAGE / "hyperv"
SETUP = PACKAGE / "setup"
GUEST = PACKAGE / "guest"


class HostError(Exception):
    pass


def powershell(script: Path, *args: str, check: bool = True, timeout: float | None = None) -> str:
    """Runs one of the package's PowerShell scripts with Windows PowerShell 5.1 and returns its stdout."""
    if sys.platform != "win32":
        raise HostError("Hyper-V operations run on a Windows host")
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        message = (r.stderr.strip() or r.stdout.strip()).splitlines()
        raise HostError(f"{script.name}: " + (message[0] if message else f"exit {r.returncode}"))
    return r.stdout


def _json_tail(text: str):
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise HostError(f"no JSON in output: {text.strip()[:200]}")


class HyperV:
    def info(self, name: str) -> dict:
        return _json_tail(powershell(HYPERV / "vm.ps1", "-Name", name, "-Action", "info"))

    def exists(self, name: str) -> bool:
        return bool(_json_tail(powershell(HYPERV / "vm.ps1", "-Name", name, "-Action", "exists"))["exists"])

    def action(self, name: str, action: str, checkpoint: str = "clean", new_name: str | None = None) -> dict:
        args = ["-Name", name, "-Action", action, "-Checkpoint", checkpoint]
        if new_name:
            args += ["-NewName", new_name]
        return _json_tail(powershell(HYPERV / "vm.ps1", *args, timeout=1800))

    def ip(self, name: str, timeout: float = 0) -> str | None:
        deadline = time.time() + timeout
        while True:
            info = self.info(name)
            if info["ipv4"]:
                return info["ipv4"][0]
            if time.time() >= deadline:
                return None
            time.sleep(5)

    def screenshot(self, name: str, out: Path) -> None:
        powershell(HYPERV / "hv-shot.ps1", "-Vm", name, "-Out", str(out))


class HvInput:
    """A long-lived ``hv-input.ps1 -Stdin`` process: one PowerShell start-up for a whole test run."""

    def __init__(self, vm_name: str):
        if sys.platform != "win32":
            raise HostError("Hyper-V input runs on a Windows host")
        self.proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(HYPERV / "hv-input.ps1"), "-Vm", vm_name, "-Stdin"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)

    def send(self, steps: str) -> None:
        if self.proc.poll() is not None:
            raise HostError("hv-input stopped: " + (self.proc.stderr.read() or "").strip()[:300])
        self.proc.stdin.write(steps.replace("\n", " ") + "\n")
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline().strip()
        if reply != "ok":
            raise HostError(f"hv-input {steps!r}: {reply or (self.proc.stderr.read() or '').strip()[:300]}")

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class Ssh:
    """Key-only, non-interactive SSH/SCP to one guest. The host key is pinned under the VM's name
    (``HostKeyAlias``), so a changing DHCP address does not matter."""

    def __init__(self, host: str, user: str, key: Path, known_hosts: Path, alias: str):
        self.host, self.user, self.key, self.known_hosts, self.alias = host, user, key, known_hosts, alias

    @property
    def options(self) -> list[str]:
        self.known_hosts.parent.mkdir(parents=True, exist_ok=True)
        return ["-i", str(self.key), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "LogLevel=ERROR",
                "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={self.known_hosts}",
                "-o", f"HostKeyAlias={self.alias}", "-o", "ServerAliveInterval=15"]

    @property
    def target(self) -> str:
        return f"{self.user}@{self.host}"

    def run(self, command: str, check: bool = True, input: str | None = None, timeout: float | None = 600) -> str:
        io = {"input": input} if input is not None else {"stdin": subprocess.DEVNULL}
        r = subprocess.run(["ssh", *self.options, self.target, command], capture_output=True, text=True,
                           timeout=timeout, **io)
        if check and r.returncode != 0:
            raise HostError(f"ssh {self.alias} failed ({r.returncode}): {(r.stderr.strip() or r.stdout.strip())[:400]}")
        return r.stdout

    def ok(self, command: str = "echo ok") -> bool:
        try:
            return "ok" in self.run(command, timeout=30)
        except (HostError, subprocess.TimeoutExpired):
            return False

    def put(self, local: Path, remote: str) -> None:
        r = subprocess.run(["scp", "-q", "-r", *self.options, str(local), f"{self.target}:{remote}"],
                           capture_output=True, text=True)
        if r.returncode:
            raise HostError(f"scp to {self.alias}:{remote} failed: {r.stderr.strip()[:300]}")

    def get(self, remote: str, local: Path) -> None:
        r = subprocess.run(["scp", "-q", *self.options, f"{self.target}:{remote}", str(local)],
                           capture_output=True, text=True)
        if r.returncode:
            raise HostError(f"scp from {self.alias}:{remote} failed: {r.stderr.strip()[:300]}")

    def forget_host_key(self) -> None:
        if self.known_hosts.exists():
            subprocess.run(["ssh-keygen", "-R", self.alias, "-f", str(self.known_hosts)], capture_output=True)


def quote_sh(value: str) -> str:
    return shlex.quote(value)


def quote_ps(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
