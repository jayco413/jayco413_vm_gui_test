"""Where VM credentials (console passwords, the SSH private key) are kept: never in the repository.

Backends (settings ``secrets.backend``):

* ``bitwarden`` (default): the Bitwarden CLI ``bw``. It uses ``BW_SESSION`` when that is set; otherwise it unlocks
  with the master password from the environment variable ``BW_PASSWORD``, or (Windows) from the Windows Credential
  Manager target named in ``secrets.bitwarden.password_wcm_target``. New items go into
  ``secrets.bitwarden.organization_id`` / ``collection`` when those are set. The vault is locked again afterwards.
* ``dpapi`` (Windows): one file per item under ``%LOCALAPPDATA%\\vm-gui-test\\secrets``, encrypted for the current
  Windows user with DPAPI.
There is deliberately no plain-text backend.

Secrets go to ``bw`` on stdin or in its environment, never on a command line, and are never printed.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


class SecretError(Exception):
    pass


def _wcm_read(target: str) -> str:
    if sys.platform != "win32":
        raise SecretError("password_wcm_target works on Windows only")
    import ctypes
    import ctypes.wintypes as w

    class CRED(ctypes.Structure):
        _fields_ = [
            ("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR), ("Comment", w.LPWSTR),
            ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)), ("Persist", w.DWORD),
            ("AttributeCount", w.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR),
        ]

    p = ctypes.POINTER(CRED)()
    if not ctypes.windll.advapi32.CredReadW(target, 1, 0, ctypes.byref(p)):
        raise SecretError(f"no Windows Credential Manager entry '{target}'")
    try:
        blob = ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize)
        return blob.decode("utf-16-le")
    finally:
        ctypes.windll.advapi32.CredFree(p)


class Bitwarden:
    def __init__(self, config: dict):
        self.config = config or {}
        exe = shutil.which("bw") or shutil.which("bw.cmd")
        if not exe:
            raise SecretError("the Bitwarden CLI 'bw' is not on PATH (npm install -g @bitwarden/cli), "
                              "or set secrets.backend to 'dpapi'")
        self.exe = exe
        self.env = dict(os.environ)
        self.session_was_given = bool(self.env.get("BW_SESSION"))

    def _bw(self, *args: str, stdin: str | None = None) -> str:
        io = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
        for _ in range(4):
            r = subprocess.run([self.exe, *args], capture_output=True, text=True, env=self.env, **io)
            # The CLI sometimes exits 0 with no output for a list; asking again helps.
            if r.returncode or args[0] != "list" or r.stdout.strip():
                break
        if r.returncode:
            # Only the first line: a full error can echo a session key.
            first = (r.stderr.strip().splitlines() or [""])[0][:150]
            raise SecretError(f"bw {args[0]}: {first}")
        return r.stdout

    def __enter__(self):
        if self.session_was_given:
            return self
        password = self.env.get("BW_PASSWORD")
        if not password and self.config.get("password_wcm_target"):
            password = _wcm_read(self.config["password_wcm_target"])
        if not password:
            raise SecretError("Bitwarden is locked: set BW_SESSION (bw unlock --raw), BW_PASSWORD, or "
                              "secrets.bitwarden.password_wcm_target in your settings")
        self.env["GUI_TEST_BW_PW"] = password
        try:
            session = self._bw("unlock", "--passwordenv", "GUI_TEST_BW_PW", "--raw").strip()
        except SecretError:
            if not self.config.get("email"):
                raise
            try:
                self._bw("logout")
            except SecretError:
                pass
            session = self._bw("login", self.config["email"], "--passwordenv", "GUI_TEST_BW_PW", "--raw").strip()
        self.env.pop("GUI_TEST_BW_PW", None)
        self.env["BW_SESSION"] = session
        try:
            self._bw("sync")
        except SecretError:
            pass
        return self

    def __exit__(self, *exc):
        if not self.session_was_given:
            try:
                self._bw("lock")
            except SecretError:
                pass

    def _json(self, *args: str):
        """A bw list command's JSON. bw sometimes prints nothing right after an unlock or a sync elsewhere: retry."""
        for attempt in range(4):
            out = self._bw(*args).strip()
            if out:
                return json.loads(out)
            time.sleep(2 + 3 * attempt)
            try:
                self._bw("sync")
            except SecretError:
                pass
        raise SecretError(f"bw {args[0]} {args[1]} printed nothing")

    def _find(self, name: str) -> list[dict]:
        return [i for i in self._json("list", "items", "--search", name) if i["name"] == name]

    def get(self, name: str) -> dict | None:
        items = self._find(name)
        if len(items) > 1:
            raise SecretError(f"{len(items)} Bitwarden items are named '{name}'")
        if not items:
            return None
        item = items[0]
        login = item.get("login") or {}
        return {"username": login.get("username"), "password": login.get("password"), "notes": item.get("notes")}

    def put(self, name: str, username: str, password: str, notes: str | None = None) -> None:
        items = self._find(name)
        if len(items) > 1:
            raise SecretError(f"{len(items)} Bitwarden items are named '{name}'")
        if items:
            item = items[0]
            item.setdefault("login", {})
            item["login"]["username"] = username
            item["login"]["password"] = password
            if notes is not None:
                item["notes"] = notes
            encoded = self._bw("encode", stdin=json.dumps(item)).strip()
            self._bw("edit", "item", item["id"], stdin=encoded)
        else:
            item = json.loads(self._bw("get", "template", "item"))
            item.update(type=1, name=name, notes=notes,
                        login={"username": username, "password": password, "uris": [], "totp": None})
            org = self.config.get("organization_id")
            if org:
                item["organizationId"] = org
                if self.config.get("collection"):
                    collections = self._json("list", "org-collections", "--organizationid", org)
                    match = [c["id"] for c in collections if c["name"] == self.config["collection"]]
                    if not match:
                        raise SecretError(f"no collection '{self.config['collection']}' in the organization")
                    item["collectionIds"] = match
            encoded = self._bw("encode", stdin=json.dumps(item)).strip()
            self._bw("create", "item", stdin=encoded)
        back = self.get(name)
        if not back or back["password"] != password:
            raise SecretError(f"Bitwarden item '{name}' did not read back correctly")

    def delete(self, name: str) -> bool:
        items = self._find(name)
        for item in items:
            self._bw("delete", "item", item["id"])
        return bool(items)


class Dpapi:
    """Per-user encrypted files (Windows DPAPI through PowerShell)."""

    def __init__(self, folder: Path | None = None):
        if sys.platform != "win32":
            raise SecretError("the dpapi backend works on Windows only")
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        self.folder = folder or Path(base) / "vm-gui-test" / "secrets"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def _ps(self, script: str, stdin: str) -> str:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           input=stdin, capture_output=True, text=True)
        if r.returncode:
            raise SecretError("DPAPI: " + (r.stderr.strip().splitlines() or [""])[0][:150])
        return r.stdout.strip()

    def _file(self, name: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        return self.folder / f"{safe}.json.dpapi"

    def get(self, name: str) -> dict | None:
        f = self._file(name)
        if not f.exists():
            return None
        script = ("Add-Type -AssemblyName System.Security; $b=[Convert]::FromBase64String([Console]::In.ReadToEnd());"
                  "[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Unprotect($b,$null,'CurrentUser'))")
        raw = base64.b64decode(self._ps(script, f.read_text()))
        return json.loads(raw.decode("utf-8"))

    def put(self, name: str, username: str, password: str, notes: str | None = None) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        payload = base64.b64encode(json.dumps({"username": username, "password": password, "notes": notes}).encode())
        script = ("Add-Type -AssemblyName System.Security; $b=[Convert]::FromBase64String([Console]::In.ReadToEnd());"
                  "[Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect($b,$null,'CurrentUser'))")
        self._file(name).write_text(self._ps(script, payload.decode()))

    def delete(self, name: str) -> bool:
        f = self._file(name)
        if not f.exists():
            return False
        f.unlink()
        return True


def open_store(secrets_settings: dict):
    backend = (secrets_settings or {}).get("backend", "bitwarden")
    if backend == "bitwarden":
        return Bitwarden((secrets_settings or {}).get("bitwarden") or {})
    if backend == "dpapi":
        return Dpapi()
    raise SecretError(f"secrets backend '{backend}' cannot store credentials; use 'bitwarden' or 'dpapi'")
