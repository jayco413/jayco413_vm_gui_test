# Setting up a host and the test VMs

## 1. One-time host setup (the only elevated step)

In an **elevated** PowerShell, from a clone of this repository (or the installed package's folder,
`python -c "import vm_gui_test, os; print(os.path.dirname(vm_gui_test.__file__))"`):

```powershell
.\vm_gui_test\setup\Install-HostPrerequisites.ps1 [-Switch 'Default Switch'] [-ExternalAdapter <adapter>]
```

It turns Hyper-V on (restart, then run it again), adds you to the local **Hyper-V Administrators** group, makes
sure the virtual switch exists and creates the `VM_ROOT` folders. Group membership only reaches new sign-ins: sign
out and in afterwards. From then on nothing needs elevation; `python -m vm_gui_test host` checks that Hyper-V answers
your normal shell.

The default switch is Hyper-V's built-in **Default Switch** (NAT and DHCP, addresses change between host restarts;
the harness asks Hyper-V for each VM's current address, so that does not matter). Any other name is created as an
external switch on your network adapter.

## 2. Per-machine settings

Every value has a portable default; change only what you need.

| Setting | Default | Set with |
|---|---|---|
| `VM_ROOT` (where VMs live: `VM_ROOT\Hyper-V\<name>`, install media in `VM_ROOT\iso`) | `%USERPROFILE%\VirtualMachines` | user environment variable `VM_ROOT`, or `vm_root` |
| switch | `Default Switch` | `switch` / `GUI_TEST_SWITCH` |
| VM names | `gui-test-windows11`, `gui-test-ubuntu` | `vms.<role>.name` / `GUI_TEST_<ROLE>_VM` |
| size | 8 GB RAM, 4 CPUs, disk 128 GB (Windows) / 64 GB (Ubuntu) | `vms.<role>.memory_gb`, `cpus`, `disk_gb` |
| test user | `tester` | `vms.<role>.user` |
| guest work folder | `C:\GuiTest`, `~/gui-test` | `vms.<role>.work_dir` |
| fixed address instead of asking Hyper-V | none | `vms.<role>.host` / `GUI_TEST_<ROLE>_HOST` |
| SSH key (host side) | `~/.ssh/gui-test_ed25519` | `ssh_key` / `GUI_TEST_SSH_KEY` |
| credential item names | the VM name; `gui-test-ssh-key` for the SSH key | `vms.<role>.credential_item`, `ssh_key_item` |
| checkpoint restored before each run | `clean` | `checkpoint` |
| where credentials are kept | `bitwarden` | `secrets.backend` (`bitwarden` or `dpapi`) |

The settings file is `~/.config/vm-gui-test/settings.json` (or the file named by `GUI_TEST_SETTINGS`); start from
[`examples/settings.example.json`](../examples/settings.example.json). `python -m vm_gui_test settings` prints the
effective values (no secrets).

## 3. Credentials

`vm create` generates a random password for the VM's test user and stores it **before** the install starts, under
the VM's credential item name. The SSH key pair is created once per machine (or restored from the store when this
machine has no copy) and its private half is stored too. Nothing secret is written into the repository, onto the
command line or into logs. The install seed disk holds the password while the OS installs and is deleted right
after.

- **Bitwarden** (default): needs the `bw` CLI. It uses `BW_SESSION` if set; otherwise it unlocks with `BW_PASSWORD`
  or, on Windows, with the master password kept in the Windows Credential Manager entry named by
  `secrets.bitwarden.password_wcm_target`. `email` lets it log in again when the CLI is logged out;
  `organization_id` and `collection` put new items into a shared organization collection. The vault is locked again
  afterwards.
- **DPAPI**: `"secrets": {"backend": "dpapi"}` keeps one file per item in `%LOCALAPPDATA%\vm-gui-test\secrets`,
  encrypted for your Windows account.

## 4. Create the VMs

```powershell
python -m vm_gui_test vm create ubuntu
python -m vm_gui_test vm create windows --iso <path to a Windows 11 ISO>
```

**Ubuntu**: the newest Ubuntu 24.04 LTS live-server ISO is downloaded into `VM_ROOT\iso` and checked against
Ubuntu's published SHA-256 list. A copy gets a boot menu that starts the unattended install at once (only
`/boot/grub/grub.cfg` changes, in place: no ISO tools needed). The answers (`user-data`) come from a small `CIDATA`
seed disk: minimal GNOME desktop on Xorg, automatic sign-in, no screen lock, OpenSSH with your key only,
passwordless `sudo` for the test user (it is a disposable test machine), `xdotool`, ImageMagick and the Hyper-V
daemons (so the host learns the VM's address).

**Windows**: pass any Windows 11 ISO. Microsoft's free **Windows 11 Enterprise evaluation** ISO works
(<https://www.microsoft.com/evalcenter/download-windows-11-enterprise>; use
`--image-name "Windows 11 Enterprise Evaluation"`). With a retail/consumer ISO the default edition is
`Windows 11 Pro`, installed with Microsoft's published generic setup key and left unactivated; pass `--product-key`
if you want it activated (keys are never stored). The answer file skips the
first-run screens and the TPM/Secure Boot checks, creates the test user with automatic sign-in, and the first sign-in
installs Microsoft's signed OpenSSH server (downloaded from its GitHub releases; the signature is checked), lets only
your key in, makes PowerShell the SSH shell, and turns off sleep and the lock screen. The "Press any key to boot
from CD" prompt is answered through the Hyper-V synthetic keyboard.

Both end by ejecting and deleting the seed disk, restarting once to prove the automatic sign-in, taking the
`clean` checkpoint (a standard checkpoint, so restoring it returns to a running, signed-in desktop in seconds) and
running `vm verify`.

To try a build without touching your real VMs: `vm create ubuntu --name gui-test-ubuntu-tmp`, then
`vm delete gui-test-ubuntu-tmp --yes` (it only deletes VMs stored under `VM_ROOT`, and also deletes the VM's stored
password unless you add `--keep-credentials`).

## 5. Daily commands (no elevation)

```text
python -m vm_gui_test vm list                       roles, names, state, address, checkpoints
python -m vm_gui_test vm verify ubuntu              readiness checks (SSH, desktop session, input, screenshot)
python -m vm_gui_test vm start|stop|restart windows [--wait]
python -m vm_gui_test vm restore ubuntu [--wait]    back to the clean checkpoint
python -m vm_gui_test vm checkpoint ubuntu          replace the clean checkpoint with the current state
python -m vm_gui_test vm ssh ubuntu ['command']     shell or one command in the guest
python -m vm_gui_test vm key                        create or restore this machine's SSH key
python -m vm_gui_test vm delete <name> --yes [--keep-credentials]
```

## Using VMs you already have

Any Hyper-V VM works if it matches what `vm create` produces: the test user signed in automatically to the desktop,
OpenSSH accepting your key (Windows: PowerShell as the SSH shell), Ubuntu on Xorg with `xdotool`, ImageMagick and
`linux-cloud-tools-virtual` (or set `vms.<role>.host`). Point `vms.<role>.name` at it, store its password under its
credential item, take a `clean` checkpoint and run `vm verify`.

## Troubleshooting

- **"No Hyper-V VM named …" for a VM that exists**: your sign-in predates your membership of Hyper-V Administrators;
  sign out and in.
- **Moving an existing VM's storage fails with "Access is denied"**: VMs whose folders were created by an elevated
  tool can only be moved elevated. VMs created by `vm create` belong to you.
- **No address**: Ubuntu needs `hv-kvp-daemon` (`linux-cloud-tools-virtual`); the harness falls back to the host's
  neighbor table for the VM's MAC address.
- **Input does nothing on Ubuntu**: the session is locked or on Wayland; `vm verify ubuntu` checks both.
- **Watching an install**: `vm status <role>` and `hyperv/hv-shot.ps1 -Vm <name> -Out shot.png` show progress
  without opening a console window.
