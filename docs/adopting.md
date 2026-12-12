# Adopting vm-gui-test in a project

## What goes in your repository

```
tools/vm-gui-test/
  vm-gui-test.json   the build, the app and the steps (see config.md)
  README.md          what the test covers and how to run it (template below)
```

Nothing else: no VM scripts, no host names, no credentials, no copies of the harness. The VMs and their settings
belong to the machine that runs the test, described by the [setup guide](setup.md).

## How a project gets the harness

Pin a released version and install it as a package; this works on any computer and needs no particular folder
layout:

```powershell
python -m pip install "vm-gui-test @ git+https://github.com/jayco413/jayco413_vm_gui_test@v0.1.0"
python -m vm_gui_test run tools/vm-gui-test/vm-gui-test.json
```

(A virtual environment or `pipx` keeps it separate from other tools.) Working on the harness itself, use a clone
instead, anywhere you like, and run it from there:

```powershell
git clone https://github.com/jayco413/jayco413_vm_gui_test
python -m pip install -e .\jayco413_vm_gui_test
```

GUI tests on VMs are **opt-in maintainer tooling**: keep them out of the project's build and CI, which should rely on
headless tests.

## README template for the project

```markdown
# Real-desktop GUI test (opt-in)

Drives the app on a Windows 11 and an Ubuntu desktop VM with real input, using
[vm-gui-test](https://github.com/jayco413/jayco413_vm_gui_test) (set up the VMs once with its setup guide).

    python -m pip install "vm-gui-test @ git+https://github.com/jayco413/jayco413_vm_gui_test@v0.1.0"
    python -m vm_gui_test run tools/vm-gui-test/vm-gui-test.json [--vm ubuntu] [--no-build]

What it checks: ...
Output: vm-gui-test-output/<vm>/ (screenshots, result.json; git-ignored).
```

Add `vm-gui-test-output/` to the project's `.gitignore`.

## Writing the steps

Start from [`examples/avalonia-app.json`](../examples/avalonia-app.json). Run one VM at a time while writing
(`--vm ubuntu --no-build`), look at the screenshots, and prefer checks against the app's state file over
coordinates. The same steps run on both guests; use `"only"` for the few that differ.
