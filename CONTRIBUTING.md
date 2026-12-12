# Contributing to vm-gui-test

Thanks for your interest! Bug reports, ideas, documentation fixes and code are all welcome. By participating you
agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting bugs and requesting features

- Search the [existing issues](https://github.com/jayco413/jayco413_vm_gui_test/issues) first.
- Use the issue templates; include the version, the host Windows version, the guest OS and the exact command.
- Security problems: **do not** open an issue; follow [SECURITY.md](SECURITY.md).

## Development setup

- Python 3.10 or later. The unit tests run on any OS and need no VM.
- For end-to-end work: a Windows host with Hyper-V, set up as in [docs/setup.md](docs/setup.md).

```shell
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
bash eng/check-portability.sh
```

CI runs exactly these on Linux and Windows runners. VM runs never happen in CI: when you change anything that runs
on a host or in a guest, run `python -m vm_gui_test vm verify <role>` and a real project config on your own VMs and
say so in the pull request.

## Rules of the road

- **Portable**: no drive letters, absolute paths, user names, host names or addresses of a particular machine in the
  repository. Machine values are settings with defaults (`docs/setup.md`); the portability check enforces it
  (add your own domains or host names to an untracked `.portability-patterns.local`, one regex per line).
- **No elevation** outside `Install-HostPrerequisites.ps1`. Scripts detect a missing prerequisite and explain it.
- **No secrets** in the repository, on command lines or in logs. Pass them on stdin or in a child's environment.
- Keep the guest scripts dependency-free (Windows PowerShell 5.1; bash + python3 on Ubuntu).
- Add or update unit tests for behavior you change, and the docs and `CHANGELOG.md` (under **Unreleased**).

## Branches and pull requests

- `master` holds released code; `develop` is the integration branch and the target for pull requests.
- Branch from `develop` as `feature/<short-name>` or `fix/<short-name>`; keep pull requests focused.
- CI must be green before merging.

## Releases

Maintainers bump `__version__` in `vm_gui_test/__init__.py`, move the changelog entries under the new version, merge
`develop` into `master` and tag `vX.Y.Z` on `master`. Projects pin that tag. Versions follow
[Semantic Versioning](https://semver.org/).

## License

By contributing you agree that your contributions are licensed under the project's [MIT License](LICENSE).
