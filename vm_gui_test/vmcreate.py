"""Builds a GUI-test VM from nothing: install media, unattended OS install, provisioning, the "clean" checkpoint and
a verification. Runs as a normal user (member of "Hyper-V Administrators"); never elevates.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from vm_gui_test import isopatch
from vm_gui_test.host import GUEST, SETUP, HostError, HvInput, HyperV, Ssh, powershell
from vm_gui_test.secrets_store import open_store
from vm_gui_test.settings import Settings, VmSettings
from vm_gui_test.sha512crypt import sha512_crypt

UBUNTU_RELEASE = "24.04"
UBUNTU_BASE = f"https://releases.ubuntu.com/{UBUNTU_RELEASE}/"
OPENSSH_RELEASES = "https://api.github.com/repos/PowerShell/Win32-OpenSSH/releases"


def log(message: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {message}", flush=True)


def _download(url: str, target: Path) -> None:
    part = target.with_name(target.name + ".part")
    log(f"downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "vm-gui-test"})
    with urllib.request.urlopen(request) as r, open(part, "wb") as f:  # noqa: S310 (https URLs only)
        shutil.copyfileobj(r, f, 1 << 20)
    part.replace(target)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def latest_ubuntu_server(sums: str) -> tuple[str, str]:
    """(file name, sha256) of the newest live-server ISO listed in a SHA256SUMS file."""
    found = []
    for line in sums.splitlines():
        m = re.match(r"([0-9a-f]{64}) \*?(ubuntu-([\d.]+)-live-server-amd64\.iso)$", line.strip())
        if m:
            found.append((tuple(int(x) for x in m.group(3).split(".")), m.group(2), m.group(1)))
    if not found:
        raise HostError("no live-server ISO in SHA256SUMS")
    _, name, digest = max(found)
    return name, digest


def ubuntu_iso(settings: Settings, iso: Path | None) -> Path:
    """The Ubuntu Server ISO: the one given, else the newest 24.04 point release in the ISO folder, downloading and
    checksum-verifying it when missing."""
    if iso:
        return iso
    settings.iso_dir.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(UBUNTU_BASE + "SHA256SUMS") as r:  # noqa: S310
        sums = r.read().decode()
    name, digest = latest_ubuntu_server(sums)
    path = settings.iso_dir / name
    if not path.exists():
        _download(UBUNTU_BASE + name, path)
    log(f"checking {name}")
    if sha256(path) != digest:
        raise HostError(f"{path} does not match the published SHA256 checksum; delete it and try again")
    return path


def autoinstall_iso(settings: Settings, source: Path) -> Path:
    """A copy of the server ISO whose boot menu starts the unattended install at once (cached beside it)."""
    target = settings.iso_dir / (source.stem + ".autoinstall.iso")
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return target
    log(f"making {target.name}")
    part = target.with_name(target.name + ".part")
    shutil.copyfile(source, part)
    isopatch.make_ubuntu_autoinstall(str(part))
    part.replace(target)
    return target


def openssh_msi(settings: Settings) -> Path:
    """Microsoft's signed OpenSSH installer, cached in the ISO folder: the newest release GitHub doesn't mark as a
    pre-release (the project names every release "Preview" or "Beta")."""
    folder = settings.iso_dir / "downloads"
    folder.mkdir(parents=True, exist_ok=True)
    cached = sorted(folder.glob("OpenSSH-Win64-v*.msi"))
    if not cached:
        request = urllib.request.Request(OPENSSH_RELEASES, headers={"User-Agent": "vm-gui-test"})
        with urllib.request.urlopen(request) as r:  # noqa: S310
            releases = json.load(r)
        release = next(x for x in releases if not x["prerelease"] and not x["draft"]
                       and any(a["name"].startswith("OpenSSH-Win64-v") and a["name"].endswith(".msi") for a in x["assets"]))
        asset = next(a for a in release["assets"] if a["name"].startswith("OpenSSH-Win64-v") and a["name"].endswith(".msi"))
        _download(asset["browser_download_url"], folder / asset["name"])
        cached = [folder / asset["name"]]
    msi = cached[-1]
    status = powershell_text(f"(Get-AuthenticodeSignature -LiteralPath '{msi}').Status")
    if status != "Valid":
        raise HostError(f"{msi} has no valid signature ({status}); delete it and try again")
    return msi


# Microsoft's published KMS client setup keys ("Key Management Services (KMS) client activation and product keys" on
# learn.microsoft.com). They are not licenses: they only pick the edition so Setup does not stop on its product key
# page, and leave Windows unactivated. Pass --product-key to use your own key.
GENERIC_KEYS = {
    "Windows 11 Pro": "W269N-WFGWX-YVC9B-4J6C9-T83GX",
    "Windows 11 Pro N": "MH37W-N47XK-V7XM9-C7227-GCQG9",
    "Windows 11 Pro for Workstations": "NRG8B-VKK3Q-CXVCJ-9G2XF-6Q84J",
    "Windows 11 Education": "NW6C2-QMPVW-D7KKK-3GKT6-VCFB2",
    "Windows 11 Enterprise": "NPPR9-FWDCX-D2C8J-H872K-2YT43",
}


def product_key_element(image_name: str, product_key: str | None) -> str:
    """The answer file's ProductKey element: your key, else the edition's generic key; evaluation editions need none."""
    if not product_key and "evaluation" in image_name.lower():
        return ""
    key = product_key or generic_key(image_name)
    return f"<ProductKey><Key>{xml_escape(key)}</Key><WillShowUI>OnError</WillShowUI></ProductKey>"


def generic_key(image_name: str) -> str:
    if image_name not in GENERIC_KEYS:
        raise HostError(f"no generic setup key for '{image_name}'; pass --product-key "
                        f"(known editions: {', '.join(GENERIC_KEYS)})")
    return GENERIC_KEYS[image_name]


def powershell_text(command: str) -> str:
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                       capture_output=True, text=True)
    return r.stdout.strip()


def ensure_ssh_key(settings: Settings, store=None) -> Path:
    """The host's SSH key for the test VMs: kept outside the repository, backed up in the secret store, restored
    from it when this machine has no copy."""
    key = settings.ssh_key
    if key.exists():
        return key
    key.parent.mkdir(parents=True, exist_ok=True)
    item = store.get(settings.ssh_key_item) if store else None
    if item and item.get("notes"):
        key.write_text(item["notes"].strip() + "\n", newline="\n")
        Path(str(key) + ".pub").write_text(item["password"].strip() + "\n", newline="\n")
        log(f"restored the SSH key from the secret store item '{settings.ssh_key_item}'")
    else:
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "vm-gui-test", "-f", str(key)], check=True)
        if store:
            store.put(settings.ssh_key_item, "ssh-ed25519", Path(str(key) + ".pub").read_text().strip(),
                      notes=key.read_text())
            log(f"created an SSH key and stored it as '{settings.ssh_key_item}'")
    _restrict(key)
    return key


def _restrict(key: Path) -> None:
    """OpenSSH refuses a private key others can read: limit it to the current user."""
    if shutil.which("icacls"):
        subprocess.run(["icacls", str(key), "/inheritance:r", "/grant:r", f"{_whoami()}:F"], capture_output=True)
    else:
        key.chmod(0o600)


def _whoami() -> str:
    return subprocess.run(["whoami"], capture_output=True, text=True).stdout.strip()


def render(template: str, values: dict) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    missing = re.findall(r"\{\{(\w+)\}\}", out)
    if missing:
        raise HostError(f"template placeholders without a value: {missing}")
    return out


def xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")


def hostname_for(name: str) -> str:
    """A valid host name from a VM name (Windows: at most 15 characters)."""
    host = re.sub(r"[^A-Za-z0-9-]", "-", name).strip("-")
    return host


def new_password() -> str:
    # Letters, digits and a few symbols that need no quoting in XML, YAML or shells.
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    core = "".join(secrets.choice(alphabet) for _ in range(20))
    return core[:6] + "-" + core[6:13] + "." + core[13:]


def _make_seed(folder: Path, out: Path, label: str) -> None:
    powershell(SETUP / "new-iso.ps1", "-Source", str(folder), "-Out", str(out), "-Label", label)


def _wait(what: str, check, timeout: float, interval: float = 15) -> None:
    deadline = time.time() + timeout
    last = 0.0
    while True:
        if check():
            return
        if time.time() > deadline:
            raise HostError(f"timed out after {int(timeout / 60)} min waiting for {what}")
        if time.time() - last > 300:
            log(f"still waiting for {what}")
            last = time.time()
        time.sleep(interval)


def _ssh_for(settings: Settings, vm: VmSettings, hyperv: HyperV) -> Ssh | None:
    ip = hyperv.ip(vm.name)
    if not ip:
        return None
    return Ssh(ip, vm.user, settings.ssh_key, settings.known_hosts, vm.name)


def create(settings: Settings, role: str, name: str | None = None, iso: Path | None = None,
           image_name: str = "Windows 11 Pro", product_key: str | None = None, timeout_min: int = 120) -> VmSettings:
    vm = settings.vm(role)
    if name:
        vm = VmSettings(**{**vm.__dict__, "name": name, "credential_item": name})
    hyperv = HyperV()
    if hyperv.exists(vm.name):
        raise HostError(f"a VM named '{vm.name}' already exists (delete it with 'vm delete {vm.name}' first)")
    folder = settings.vm_dir(vm)
    folder.mkdir(parents=True, exist_ok=True)
    password = new_password()
    with open_store(settings.secrets) as store:
        ensure_ssh_key(settings, store)
        store.put(vm.credential_item, vm.user, password,
                  notes=f"vm-gui-test VM {vm.name} ({vm.os}); console/sign-in password of {vm.user}. "
                        f"SSH uses the key in '{settings.ssh_key_item}'.")
        log(f"stored the {vm.user} password as '{vm.credential_item}'")
    public_key = Path(str(settings.ssh_key) + ".pub").read_text().strip()
    seed = folder / "seed.iso"
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        if vm.is_windows:
            if not iso:
                candidates = sorted(settings.iso_dir.glob("*[Ww]in*11*.iso"))
                if len(candidates) != 1:
                    raise HostError("pass --iso <Windows 11 ISO> (Microsoft's evaluation ISO, or your own; "
                                    f"found {len(candidates)} candidates in {settings.iso_dir})")
                iso = candidates[0]
            values = {"hostname": hostname_for(vm.name)[:15].strip("-"), "user": vm.user, "password": xml_escape(password),
                      "image_name": xml_escape(image_name), "product_key_element": product_key_element(image_name, product_key)}
            (staging / "autounattend.xml").write_text(
                render((SETUP / "windows" / "autounattend.xml").read_text(encoding="utf-8"), values), encoding="utf-8")
            shutil.copy(SETUP / "windows" / "gui-test-firstlogon.ps1", staging)
            (staging / "authorized_keys").write_text(public_key + "\n", newline="\n")
            shutil.copy(openssh_msi(settings), staging / "OpenSSH-Win64.msi")
            _make_seed(staging, seed, "SEED")
            dvds, template, tpm = [str(iso), str(seed)], "MicrosoftWindows", True
        else:
            iso = autoinstall_iso(settings, ubuntu_iso(settings, iso))
            values = {"hostname": hostname_for(vm.name), "user": vm.user,
                      "password_hash": sha512_crypt(password), "ssh_public_key": public_key}
            (staging / "user-data").write_text(
                render((SETUP / "ubuntu" / "user-data.yaml").read_text(encoding="utf-8"), values), newline="\n")
            (staging / "meta-data").write_text(f"instance-id: {vm.name}\nlocal-hostname: {values['hostname']}\n",
                                               newline="\n")
            _make_seed(staging, seed, "CIDATA")
            dvds, template, tpm = [str(iso), str(seed)], "MicrosoftUEFICertificateAuthority", False
    args = ["-Name", vm.name, "-Folder", str(folder), "-Switch", settings.switch, "-MemoryGB", str(vm.memory_gb),
            "-Cpus", str(vm.cpus), "-DiskGB", str(vm.disk_gb), "-SecureBootTemplate", template, "-Dvd", "|".join(dvds)]
    if tpm:
        args.append("-Tpm")
    if vm.is_windows:
        # DVD first: its "Press any key" prompt shows only at the very first boot (answered below); later boots time
        # out to the disk. With the empty disk first, the prompt came at an unpredictable time.
        args.append("-DvdFirst")
    log(powershell(SETUP / "new-vm.ps1", *args).strip())
    Ssh("", vm.user, settings.ssh_key, settings.known_hosts, vm.name).forget_host_key()
    hyperv.action(vm.name, "start")
    log(f"started {vm.name}: unattended install running")
    if vm.is_windows:
        # The Windows DVD asks "Press any key to boot from CD or DVD": answer it through the synthetic keyboard.
        keyboard = HvInput(vm.name)
        try:
            # The prompt shows for about 5 s right after start. Keep pressing for 20 s from the first key the VM
            # accepts (the input process takes a few seconds to start), then stop before Setup's own pages.
            first_ok, deadline = None, time.monotonic() + 60
            while time.monotonic() < deadline and (first_ok is None or time.monotonic() - first_ok < 20):
                try:
                    keyboard.send("key:13")
                    first_ok = first_ok or time.monotonic()
                except HostError:
                    pass
                time.sleep(0.4)
        finally:
            keyboard.close()
    def installed() -> bool:
        ssh = _ssh_for(settings, vm, hyperv)
        if not ssh:
            return False
        if vm.is_windows:
            return "True" in _quiet(ssh, "Test-Path C:\\GuiTest\\installed.txt")
        return "ok" in _quiet(ssh, "test -f /var/lib/vm-gui-test-installed && echo ok")

    _wait("the unattended install to finish", installed, timeout_min * 60)
    log("installed; removing the seed disk (it holds the password)")
    hyperv.action(vm.name, "eject")
    seed.unlink(missing_ok=True)
    log("restarting once to prove automatic sign-in")
    hyperv.action(vm.name, "restart")
    time.sleep(30)
    _wait("the desktop session", lambda: desktop_ready(settings, vm, hyperv), 20 * 60)
    time.sleep(30)  # let the desktop settle before the checkpoint
    hyperv.action(vm.name, "checkpoint", checkpoint=settings.checkpoint)
    log(f"checkpoint '{settings.checkpoint}' taken")
    return vm


def _quiet(ssh: Ssh, command: str) -> str:
    try:
        return ssh.run(command, check=False, timeout=30)
    except (HostError, subprocess.TimeoutExpired):
        return ""


def desktop_ready(settings: Settings, vm: VmSettings, hyperv: HyperV) -> bool:
    ssh = _ssh_for(settings, vm, hyperv)
    if not ssh:
        return False
    if vm.is_windows:
        out = _quiet(ssh, "query user 2>&1")
        return bool(re.search(rf"{re.escape(vm.user)}\s+console\s+\d+\s+Active", out, re.I))
    out = _quiet(ssh, "loginctl list-sessions --no-legend | awk '$4==\"seat0\"{print $1}' | "
                      "xargs -r -n1 loginctl show-session -p Type -p State --value | tr '\\n' ' '")
    return "x11" in out and "active" in out


def verify(settings: Settings, role: str, out: Path) -> list[tuple[bool, str, str]]:
    """Checks a VM is ready for GUI tests, without elevation. Returns (ok, check, detail) rows."""
    vm = settings.vm(role)
    hyperv = HyperV()
    rows: list[tuple[bool, str, str]] = []

    def row(ok: bool, name: str, detail: str = "") -> None:
        rows.append((ok, name, detail))
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" ({detail})" if detail else ""), flush=True)

    info = hyperv.info(vm.name)
    row(True, "Hyper-V answers without elevation", f"state {info['state']}")
    if info["state"] != "Running":
        hyperv.action(vm.name, "start")
    row(settings.checkpoint in info["checkpoints"], f"checkpoint '{settings.checkpoint}' exists", ", ".join(info["checkpoints"]))
    root = str(settings.vm_root).rstrip("\\/").lower()
    row(info["path"].lower().startswith(root), "stored under VM_ROOT", info["path"])
    ip = vm.host or hyperv.ip(vm.name, timeout=300)
    row(bool(ip), "the host learns the VM's address", ip or "none")
    if not ip:
        return rows
    ssh = Ssh(ip, vm.user, settings.ssh_key, settings.known_hosts, vm.name)
    row(ssh.ok(), f"SSH with the key as {vm.user}")
    if vm.is_windows:
        row(desktop_ready(settings, vm, hyperv), f"{vm.user} is signed in to the console desktop")
        row("powershell" in _quiet(ssh, "$PSVersionTable.PSEdition; 'powershell'").lower(), "SSH shell is PowerShell")
        keyboard = HvInput(vm.name)
        try:
            keyboard.send("move:200,200;wait:50;move:210,210")
            row(True, "Hyper-V synthetic input")
        except HostError as e:
            row(False, "Hyper-V synthetic input", str(e))
        finally:
            keyboard.close()
        shot = out / f"{vm.name}.png"
        out.mkdir(parents=True, exist_ok=True)
        hyperv.screenshot(vm.name, shot)
        row(shot.exists() and shot.stat().st_size > 1000, "host-side screenshot", str(shot))
    else:
        row(desktop_ready(settings, vm, hyperv), f"{vm.user} has an active X11 desktop session")
        tools = _quiet(ssh, "command -v xdotool import xprop python3 | wc -l").strip()
        row(tools == "4", "xdotool, ImageMagick, xprop, python3 installed", tools)
        row("ok" in _quiet(ssh, "sudo -n true && echo ok"), "passwordless sudo for provisioning")
        ssh.run("mkdir -p ~/gui-test/tools", check=False)
        for f in (GUEST / "linux").iterdir():
            ssh.put(f, "~/gui-test/tools/")
        moved = _quiet(ssh, ". ~/gui-test/tools/desktop-env.sh; xdotool mousemove 200 200 && xdotool getmouselocation")
        row("x:200 y:200" in moved, "xdotool input reaches the desktop", moved.strip())
    return rows


def delete(settings: Settings, name: str) -> str:
    out = powershell(SETUP / "remove-vm.ps1", "-Name", name, "-Root", str(settings.vm_root), timeout=1800).strip()
    Ssh("", "", settings.ssh_key, settings.known_hosts, name).forget_host_key()
    return out
