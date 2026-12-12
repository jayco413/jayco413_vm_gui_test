# vm-gui-test

Real-desktop GUI tests for desktop apps on **Hyper-V virtual machines**: a Windows 11 desktop and an Ubuntu
desktop, built from nothing by scripts in this repository, and a harness that copies your app in, starts it on the
signed-in desktop, drives it with **real mouse and keyboard input**, checks every step, and collects screenshots.

- **Blank to ready.** `vm create windows` / `vm create ubuntu` download (Ubuntu) or take (Windows) the install ISO,
  run a fully unattended install, provision OpenSSH (key only), automatic sign-in, no screen lock, the input tools,
  take a `clean` checkpoint and verify the VM.
- **No elevation for testing.** One script needs an elevated shell, once per computer
  ([`Install-HostPrerequisites.ps1`](vm_gui_test/setup/Install-HostPrerequisites.ps1): Hyper-V, the "Hyper-V
  Administrators" group, the switch). Creating, starting, restoring, copying and testing never elevate.
- **Real input that works headless.** Inside a Windows guest, `SendInput` does nothing while no console window is
  attached, so input is injected from the host through Hyper-V's synthetic mouse and keyboard; screenshots come from
  the host too. On Ubuntu, `xdotool` drives the real X11 session over SSH. UI Automation steps are available on
  Windows for apps you would rather drive by control name.
- **One config file per project.** Build command, artifact, how to start the app, and the steps and checks, in
  `vm-gui-test.json` in your repository ([reference](docs/config.md)).
- **Portable and secret-free.** VM names, sizes, paths and credential item names are per-machine settings with
  defaults; passwords are generated per VM and kept in Bitwarden (or Windows DPAPI), never in git.

## Quick start

On a Windows 10/11 Pro, Enterprise or Education host with Python 3.10+ and OpenSSH client (built in):

```powershell
# once, in an ELEVATED PowerShell (then sign out and in):
.\vm_gui_test\setup\Install-HostPrerequisites.ps1

# everything else as your normal user:
python -m pip install "vm-gui-test @ git+https://github.com/jayco413/jayco413_vm_gui_test@v0.1.0"
python -m vm_gui_test vm create ubuntu                          # about 20-30 minutes, unattended
python -m vm_gui_test vm create windows --iso <Windows 11 ISO>  # about 30-45 minutes, unattended
python -m vm_gui_test vm list
python -m vm_gui_test run path\to\your-repo\tools\vm-gui-test\vm-gui-test.json
```

`run` builds the app for each guest OS, restores each VM's `clean` checkpoint, copies the app in, runs the steps
and prints `PASS`/`FAIL` per step; screenshots and `result.json` land in `vm-gui-test-output/<vm>/`.

## Documentation

- [Setting up a host and the VMs](docs/setup.md) — prerequisites, settings, credentials, daily VM commands.
- [Adopting it in a project](docs/adopting.md) — what to put in your repository and how to run it.
- [Config reference](docs/config.md) — every field and step of `vm-gui-test.json`.
- [Design notes and lessons learned](docs/design.md) — why it works the way it does.

## Requirements

- Host: Windows 10/11 with Hyper-V, Windows PowerShell 5.1 (built in), Python 3.10+, `ssh`/`scp`.
- Guests: Windows 11 (your ISO or Microsoft's evaluation ISO) and Ubuntu 24.04 LTS (downloaded and
  checksum-verified automatically). Ubuntu 24.04 is used because it still offers the GNOME session on Xorg, which
  `xdotool` needs.
- Credentials: the Bitwarden CLI (`bw`), or set `secrets.backend` to `dpapi` to keep them encrypted in your Windows
  profile.

## License

[MIT](LICENSE). Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
