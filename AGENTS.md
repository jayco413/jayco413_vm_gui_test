# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository. Read [CONTRIBUTING.md](CONTRIBUTING.md) too.

## What this is

A Python package (`vm_gui_test/`) with PowerShell scripts for the Hyper-V host (`hyperv/`, `setup/`) and scripts that
run inside the guests (`guest/`). `docs/design.md` explains why things are done the way they are; read it before
changing how input, start-up or VM creation works.

## Rules

1. **Portability.** Nothing in the repository may depend on one computer: no drive letters, absolute paths, user or
   host names, IP addresses, or existing VMs. Machine values are settings with portable defaults (`VM_ROOT`, default
   `%USERPROFILE%\VirtualMachines`; the settings file; environment variables). Repository paths are relative.
   `bash eng/check-portability.sh` must pass.
2. **Virtual machines.** VMs live under `VM_ROOT` (`VM_ROOT\Hyper-V\<name>`, install media in `VM_ROOT\iso`). The
   scripts take a VM from blank to ready: media download and checksum, unattended install, provisioning, checkpoint,
   verification. VM names, sizes, switch and credential item names are settings, never constants.
3. **No elevation for testing.** Only `vm_gui_test/setup/Install-HostPrerequisites.ps1` may require admin. Creating,
   starting, stopping, restoring and testing VMs must work as a normal user in the "Hyper-V Administrators" group.
   Scripts detect a missing prerequisite and explain it; they never elevate.
4. **No secrets** in the repository, on command lines, in logs or in test output. Credentials are generated per VM
   and stored through `secrets_store.py`; pass secrets on stdin or in a child process's environment.
5. **Tests.** Every behavior change comes with unit tests that run without VMs (`python -m pytest`), and
   `python -m ruff check .` stays clean. Changes to host or guest behavior are also verified on real VMs by the
   person making them (`vm verify`, a project run), and the pull request says how.
6. **Flow.** Branch from `develop` (`feature/...`, `fix/...`), open a pull request to `develop`, merge when CI is
   green. Update `CHANGELOG.md` under Unreleased and the docs with the change.
7. **Guest scripts** stay dependency-free: Windows PowerShell 5.1 in Windows guests, bash and python3 in Ubuntu.
