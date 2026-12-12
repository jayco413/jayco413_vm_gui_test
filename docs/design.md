# Design notes and lessons learned

This tool merges three project-specific copies of a VM GUI-test harness. What they learned shaped it.

## Input

- **`SendInput` inside a Windows guest does nothing when no Hyper-V console window is attached.** The test would have
  to keep a VMConnect window open on the host, which also steals the host's focus. Instead, input comes from the
  host through the Hyper-V WMI provider: `Msvm_SyntheticMouse.SetAbsolutePosition`/`SetButtonState`/`ClickButton`
  and `Msvm_Keyboard.TypeKey`/`PressKey`/`TypeText`. Coordinates are guest screen pixels. It needs membership of
  "Hyper-V Administrators", not elevation. `hv-input.ps1 -Stdin` stays running for a whole test so each input costs
  milliseconds, not a PowerShell start-up.
- **Screenshots of a Windows guest** come from the host too (`GetVirtualSystemThumbnailImage`, RGB565), so nothing
  opens on the guest desktop.
- **SSH sessions have no desktop.** Starting an app over SSH on Windows puts it in a session nobody sees. The harness
  starts it through a one-shot scheduled task with an interactive principal for the signed-in user
  (`run-on-desktop.ps1`), and the same path runs UI Automation and window listing.
- **UI Automation** (by accessible name) is the alternative when an app does not expose its layout, and it also
  checks that controls have names. It needs no input at all.
- **Ubuntu**: `xdotool` through the X server is real input, but only on Xorg. The installer sets
  `WaylandEnable=false`; Ubuntu 24.04 LTS is the base because later releases drop the GNOME Xorg session. A locked
  GNOME screen swallows input, so idle lock and dimming are off (system dconf defaults) and `unlock.sh` unlocks the
  user's own session without `sudo`. Apps are started with `systemd-run --user`, so their output is in the journal.

## Checking results

- The reliable pattern is an app-written **UI state file** (enabled by an environment variable): windows with titles,
  state, active flag and on-screen rectangles, plus named controls. Every input is aimed from it and every check
  reads it, instead of hard-coded coordinates or image matching. Resolution and theme differences stop mattering.
- After each run the harness looks for unhandled exceptions in the user journal (Linux) or the Application event log
  (`.NET Runtime`, `Application Error`, Windows).

## VMs

- **Unattended Windows without elevation.** Applying the image to a VHD needs `Mount-VHD` (admin). Booting the ISO with
  a second "seed" disk holding `autounattend.xml` needs nothing special: Windows Setup searches removable media for
  it. The seed ISO is made with Windows' built-in IMAPI2 COM object. The DVD's "Press any key" prompt is answered by
  synthetic key presses. TPM/Secure Boot checks are skipped with the documented `LabConfig` values, because a virtual
  TPM needs the host guardian, whose first creation can need admin.
- **OpenSSH on a fresh Windows** from Windows Update was unreliable while the new machine was busy updating; the signed
  MSI from Microsoft's GitHub releases on the seed disk always works. The test user is an administrator, so its key
  goes into `administrators_authorized_keys` with Administrators/SYSTEM-only permissions.
- **Windows Setup stops on its product key page unless the answer file has a key it accepts.** A short or truncated
  key makes it stop silently, and Windows 11 24H2 rejects the all-zero placeholder key. Without `--product-key` the
  answer file uses Microsoft's published generic (KMS client setup) key for the edition, which installs it
  unactivated; evaluation editions need no key. A real key is a parameter and is never stored.
- **Unattended Ubuntu without ISO tools.** Repacking the ISO needs `xorriso`. Instead the boot menu file
  `/boot/grub/grub.cfg` is rewritten in place inside a copy of the ISO (same extent, padded with a comment), adding
  the `autoinstall` kernel argument; the answers come from a `CIDATA` seed disk. Nothing else in the ISO moves, so
  the hybrid/El Torito boot data stays valid.
- **Boot order**: the empty disk first, then the DVD. The empty disk is skipped the first time; after the installer
  restarts, the VM boots the installed system instead of installing again.
- **Addresses**: the Default Switch gives new addresses after host restarts, and the Default Switch's DNS names are not
  reliable. The harness asks Hyper-V (KVP integration service; Ubuntu needs `hv-kvp-daemon`) and falls back to the
  host neighbor table for the VM's MAC. SSH host keys are pinned per VM name (`HostKeyAlias`), not per address.
- **Standard checkpoints** include memory, so restoring `clean` returns to a running, signed-in desktop in seconds;
  each run starts from it.
- **Credentials** are generated per VM, stored before the install starts, and only exist on the seed disk until the
  install is done. Ubuntu needs a SHA-512 crypt hash; Python 3.13 dropped `crypt`, so the algorithm is implemented
  here (and tested against the specification's vectors).
