# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-12

### Added

- `vm create` / `verify` / `delete` and daily VM commands: Windows 11 and Ubuntu 24.04 test VMs from a blank host,
  fully unattended and without elevation (only `Install-HostPrerequisites.ps1` is elevated, once per computer).
- Config-driven harness (`run`): build per guest OS, restore the clean checkpoint, copy the app in, start it on the
  signed-in desktop, run steps with real input (Hyper-V synthetic input on Windows, xdotool on Ubuntu), UI Automation
  steps on Windows, screenshots, error-log check, `result.json`.
- Credentials generated per VM and stored in Bitwarden or DPAPI.
- Unit tests, lint, portability check and CI on Linux and Windows runners.

This release merges three project-specific copies of the harness into one generic tool.
