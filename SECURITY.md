# Security Policy

## Supported versions

Only the latest release of vm-gui-test receives security fixes.

## Reporting a vulnerability

Please **do not** open a public issue for security problems.

Report vulnerabilities privately through GitHub's
[private vulnerability reporting](https://github.com/jayco413/jayco413_vm_gui_test/security/advisories/new).
If that is not possible, open a minimal public issue asking a maintainer to contact you, without any details.

Please include a description of the issue, steps to reproduce, the affected version, and the impact you expect.
You can expect an acknowledgement within 7 days and a status update within 30 days.

## Security model

- The test VMs are disposable machines for testing: the test user is an administrator (Windows) or has
  passwordless `sudo` (Ubuntu), and sign-in is automatic. Keep them on a host-only or NAT switch and do not put
  anything of value in them.
- SSH into the VMs accepts only the host's key. Passwords are random per VM and kept in your secret store
  (Bitwarden or DPAPI). The install seed disk holds the password only until the install finishes and is then
  deleted.
- A project's `vm-gui-test.json` runs its build command on the host and its expressions in the harness: treat it
  like any build script of that project.
