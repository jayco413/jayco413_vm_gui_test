"""Unit tests for the harness itself. They need no VM, no Hyper-V and no network, so CI runs them anywhere."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from vm_gui_test import config, expr, isopatch, keys, settings
from vm_gui_test.sha512crypt import sha512_crypt
from vm_gui_test.vmcreate import hostname_for, latest_ubuntu_server, new_password, product_key_element, render, xml_escape

PACKAGE = Path(__file__).resolve().parents[1] / "vm_gui_test"


# --- sha512-crypt (vectors from the specification) ---------------------------------------------------------------
def test_sha512_crypt_default_rounds():
    assert sha512_crypt("Hello world!", "saltstring") == (
        "$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJuesI68u4OTLiBFdcbYEdFCoEOfaS35inz1")


def test_sha512_crypt_custom_rounds_and_long_salt():
    assert sha512_crypt("Hello world!", "saltstringsaltstring", 10000) == (
        "$6$rounds=10000$saltstringsaltst$OW1/O6BYHV6BcXZu8QVeXbDWra3Oeqh0sbHbbMCVNSnCM/UrjmM0Dp8vOuZeHBy/YTBmSK6H9qs/y3RnOaw5v.")


def test_sha512_crypt_random_salt_differs():
    assert sha512_crypt("pw") != sha512_crypt("pw")


# --- ISO patching -----------------------------------------------------------------------------------------------
def _make_iso(path: Path, grub: bytes) -> None:
    pycdlib = pytest.importorskip("pycdlib")
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=3, rock_ridge="1.09", joliet=3)
    iso.add_directory("/BOOT", rr_name="boot", joliet_path="/boot")
    iso.add_directory("/BOOT/GRUB", rr_name="grub", joliet_path="/boot/grub")
    import io

    iso.add_fp(io.BytesIO(grub), len(grub), "/BOOT/GRUB/GRUB.CFG;1", rr_name="grub.cfg", joliet_path="/boot/grub/grub.cfg")
    iso.add_fp(io.BytesIO(b"x" * 5000), 5000, "/OTHER.BIN;1", rr_name="other.bin", joliet_path="/other.bin")
    iso.write(str(path))
    iso.close()


STOCK_GRUB = (b"set timeout=30\n\nloadfont unicode\n\nmenuentry \"Try or Install Ubuntu Server\" {\n\tset gfxpayload=keep\n"
              b"\tlinux\t/casper/vmlinuz  ---\n\tinitrd\t/casper/initrd\n}\n" + b"# padding\n" * 40)


def test_iso_find_and_read(tmp_path):
    iso = tmp_path / "t.iso"
    _make_iso(iso, STOCK_GRUB)
    assert isopatch.read(str(iso), "/boot/grub/grub.cfg") == STOCK_GRUB


def test_iso_patch_in_place_keeps_size_and_other_files(tmp_path):
    iso = tmp_path / "t.iso"
    _make_iso(iso, STOCK_GRUB)
    size = iso.stat().st_size
    isopatch.make_ubuntu_autoinstall(str(iso))
    patched = isopatch.read(str(iso), "/boot/grub/grub.cfg")
    assert len(patched) == len(STOCK_GRUB)
    assert patched.startswith(isopatch.UBUNTU_AUTOINSTALL_GRUB)
    assert b"autoinstall" in patched
    assert iso.stat().st_size == size
    assert isopatch.read(str(iso), "/other.bin") == b"x" * 5000
    isopatch.make_ubuntu_autoinstall(str(iso))  # idempotent


def test_iso_patch_refuses_non_ubuntu(tmp_path):
    iso = tmp_path / "t.iso"
    _make_iso(iso, b"set timeout=5\n" + b"#" * 300 + b"\n")
    with pytest.raises(ValueError):
        isopatch.make_ubuntu_autoinstall(str(iso))


def test_iso_missing_file(tmp_path):
    iso = tmp_path / "t.iso"
    _make_iso(iso, STOCK_GRUB)
    with pytest.raises(FileNotFoundError):
        isopatch.read(str(iso), "/boot/nothing.cfg")


def test_pad():
    assert isopatch.pad(b"ab", 6) == b"ab\n##\n"
    assert len(isopatch.pad(b"abc\n", 4)) == 4
    with pytest.raises(ValueError):
        isopatch.pad(b"toolong", 3)


def test_not_an_iso(tmp_path):
    f = tmp_path / "x.iso"
    f.write_bytes(b"\0" * 40000)
    with pytest.raises(ValueError):
        isopatch.read(str(f), "/a")


# --- keys -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("combo,windows,x", [
    ("Return", "key:13", "Return"),
    ("ctrl+Tab", "combo:17+9", "ctrl+Tab"),
    ("ctrl+shift+n", "combo:17+16+78", "ctrl+shift+n"),
    ("ctrl+F4", "combo:17+115", "ctrl+F4"),
    ("alt+p", "combo:18+80", "alt+p"),
    ("Escape", "key:27", "Escape"),
    ("5", "key:53", "5"),
])
def test_keys(combo, windows, x):
    assert keys.to_windows(combo) == windows
    assert keys.to_xdotool(combo) == x


@pytest.mark.parametrize("bad", ["", "ctrl+", "nosuchkey", "F99"])
def test_bad_keys(bad):
    with pytest.raises(ValueError):
        keys.to_windows(bad)
    with pytest.raises(ValueError):
        keys.to_xdotool(bad)


# --- expressions ------------------------------------------------------------------------------------------------
STATE = {"windows": [{"title": "Document 1", "active": True, "titleBarScreen": [10, 20, 300, 30],
                      "screen": [10, 20, 300, 200]},
                     {"title": "Document 2", "active": False, "titleBarScreen": [50, 60, 300, 30]}],
         "desktop": [800, 600]}


def test_expressions_over_state():
    ns = expr.namespace(STATE, [{"title": "Main", "rect": [0, 0, 10, 10]}], {"L": 5})
    assert expr.evaluate("len(s['windows'])", ns) == 2
    assert expr.evaluate("w['Document 1']['active']", ns) is True
    assert expr.evaluate("left(w['Document 1']['titleBarScreen'], 60)", ns) == (70, 35)
    assert expr.evaluate("right(w['Document 1']['titleBarScreen'], 28)", ns) == (282, 35)
    assert expr.evaluate("corner(w['Document 1']['screen'])", ns) == (307, 217)
    assert expr.evaluate("center([0, 0, 100, 50])", ns) == (50, 25)
    assert expr.evaluate("L + 1", ns) == 6
    assert expr.evaluate("find(s['windows'], title='Doc.*2')['active']", ns) is False
    assert expr.evaluate("find(wins, title='^Main$')['rect']", ns) == [0, 0, 10, 10]
    assert expr.evaluate("[t for t, x in w.items() if x['active']]", ns) == ["Document 1"]


def test_let_lambdas_can_use_helpers():
    ns = expr.namespace(STATE, [], {})
    ns["first"] = expr.evaluate("lambda s, t: find(s['windows'], title=t)['titleBarScreen']", ns)
    assert expr.evaluate("center(first(s, 'Document 2'))", ns) == (200, 75)


def test_expressions_have_no_dangerous_builtins():
    ns = expr.namespace({}, [], {})
    with pytest.raises(expr.ExprError):
        expr.evaluate("__import__('os')", ns)
    with pytest.raises(expr.ExprError):
        expr.evaluate("open('x')", ns)


def test_expression_errors_name_the_expression():
    with pytest.raises(expr.ExprError, match="nope"):
        expr.evaluate("s['nope']", expr.namespace({}, [], {}))


@pytest.mark.parametrize("value,expected", [((1, 2), (1, 2)), ([3.6, 4.2], (4, 4)), ("5,6", (5, 6)), ("7 8", (7, 8))])
def test_point(value, expected):
    assert expr.point(value) == expected


def test_point_rejects_garbage():
    with pytest.raises(expr.ExprError):
        expr.point("abc")


def test_fill():
    assert expr.fill("{app_dir}/x {{literal}}", {"app_dir": "/a"}) == "/a/x {literal}"
    with pytest.raises(expr.ExprError):
        expr.fill("{missing}", {})


# --- project config ---------------------------------------------------------------------------------------------
def _write(tmp_path, data) -> Path:
    (tmp_path / ".git").mkdir(exist_ok=True)
    sub = tmp_path / "tests" / "vm"
    sub.mkdir(parents=True, exist_ok=True)
    p = sub / "vm-gui-test.json"
    p.write_text(json.dumps(data))
    return p


def test_config_loads_and_finds_repo_root(tmp_path):
    p = _write(tmp_path, {"name": "demo", "app": {"windows": "{app_dir}\\a.exe", "linux": "{app_dir}/a"},
                          "steps": [{"check": "x", "expr": "True"}, {"key": "ctrl+n", "only": "linux"}]})
    cfg = config.load(p)
    assert cfg.root == tmp_path
    assert cfg.vms == ["windows", "ubuntu"]
    assert cfg.get("app", "linux") == "{app_dir}/a"
    assert cfg.get("app", "windows").endswith("a.exe")
    assert cfg.get("missing", "linux", 7) == 7


@pytest.mark.parametrize("steps,message", [
    ([{"check": "x"}], "needs an 'expr'"),
    ([{"click": "1,2", "key": "a"}], "exactly one action"),
    ([{"nothing": 1}], "exactly one action"),
    ([{"drag": "1,2"}], "needs 'by'"),
    ([{"key": "a", "only": "mac"}], "'only'"),
    (["click"], "must be an object"),
])
def test_config_rejects_bad_steps(tmp_path, steps, message):
    p = _write(tmp_path, {"name": "demo", "app": "a", "steps": steps})
    with pytest.raises(config.ConfigError, match=message):
        config.load(p)


def test_config_requires_name_app_steps(tmp_path):
    p = _write(tmp_path, {"name": "demo"})
    with pytest.raises(config.ConfigError, match="missing"):
        config.load(p)


def test_pick_only_unwraps_per_os_maps():
    assert config.pick({"windows": 1, "linux": 2}, "linux") == 2
    assert config.pick({"MDI_STATE": "x"}, "linux") == {"MDI_STATE": "x"}
    assert config.pick("same", "windows") == "same"


def test_example_configs_are_valid():
    for p in (PACKAGE.parent / "examples").glob("*.json"):
        if p.name == "settings.example.json":
            continue
        config.load(p)


# --- settings ---------------------------------------------------------------------------------------------------
def test_settings_defaults_are_portable(tmp_path):
    s = settings.load(env={"HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}, path=tmp_path / "none.json")
    assert s.vm_root == tmp_path / "VirtualMachines"
    assert s.iso_dir == tmp_path / "VirtualMachines" / "iso"
    assert s.vm("windows").name == "gui-test-windows11"
    assert s.vm("ubuntu").credential_item == "gui-test-ubuntu"
    assert s.vm("gui-test-ubuntu").role == "ubuntu"
    assert s.vm_dir(s.vm("ubuntu")) == tmp_path / "VirtualMachines" / "Hyper-V" / "gui-test-ubuntu"


def test_settings_file_and_environment_override(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"switch": "Lab", "vms": {"ubuntu": {"name": "u2", "memory_gb": 4},
                                                        "extra": {"os": "linux", "name": "x", "user": "me"}}}))
    env = {"HOME": str(tmp_path), "VM_ROOT": str(tmp_path / "vms"), "GUI_TEST_WINDOWS_VM": "w2",
           "GUI_TEST_UBUNTU_HOST": "192.0.2.5"}
    s = settings.load(env=env, path=f)
    assert s.switch == "Lab"
    assert s.vm_root == tmp_path / "vms"
    assert s.vm("windows").name == "w2"
    assert s.vm("ubuntu").name == "u2" and s.vm("ubuntu").memory_gb == 4 and s.vm("ubuntu").host == "192.0.2.5"
    assert s.vm("ubuntu").cpus == 4  # merged with the defaults
    assert s.vm("extra").credential_item == "x"


def test_settings_unknown_vm(tmp_path):
    s = settings.load(env={"HOME": str(tmp_path)}, path=tmp_path / "none.json")
    with pytest.raises(settings.SettingsError, match="unknown VM"):
        s.vm("macos")


def test_settings_bad_os(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"vms": {"odd": {"os": "beos", "name": "b"}}}))
    with pytest.raises(settings.SettingsError):
        settings.load(env={"HOME": str(tmp_path)}, path=f)


# --- VM creation helpers ----------------------------------------------------------------------------------------
def test_latest_ubuntu_server():
    sums = "\n".join([
        "a" * 64 + " *ubuntu-24.04.3-live-server-amd64.iso",
        "b" * 64 + " *ubuntu-24.04.10-live-server-amd64.iso",
        "c" * 64 + " *ubuntu-24.04.5.1-desktop-amd64.iso",
        "d" * 64 + " *ubuntu-24.04.5-live-server-amd64.iso",
    ])
    assert latest_ubuntu_server(sums) == ("ubuntu-24.04.10-live-server-amd64.iso", "b" * 64)


def test_render_fails_on_missing_placeholder():
    assert render("a {{x}} b", {"x": "1"}) == "a 1 b"
    with pytest.raises(Exception, match="y"):
        render("{{x}} {{y}}", {"x": "1"})


def test_templates_render_completely():
    ubuntu = render((PACKAGE / "setup" / "ubuntu" / "user-data.yaml").read_text(),
                    {"hostname": "h", "user": "u", "password_hash": "$6$x$y", "ssh_public_key": "ssh-ed25519 AAA k"})
    assert ubuntu.startswith("#cloud-config")
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(ubuntu)["autoinstall"]
    assert all(isinstance(c, str) for c in data["late-commands"])  # no command was parsed as a mapping
    assert data["identity"]["password"] == "$6$x$y"
    assert data["late-commands"][-1].endswith("/var/lib/vm-gui-test-installed")
    assert "AutomaticLogin=u" in ubuntu and "WaylandEnable=false" in ubuntu
    windows = render((PACKAGE / "setup" / "windows" / "autounattend.xml").read_text(),
                     {"hostname": "h", "user": "u", "password": xml_escape("p<&>'\""), "image_name": "Windows 11 Pro",
                      "product_key_element": product_key_element("Windows 11 Pro", None)})
    import xml.dom.minidom

    xml.dom.minidom.parseString(windows.encode())  # well-formed even with XML characters in the password


def test_generated_passwords_and_hostnames():
    pw = new_password()
    assert len(pw) == 22 and pw == pw.strip()
    assert all(c.isalnum() or c in "-." for c in pw)
    assert new_password() != pw
    assert hostname_for("gui-test_windows 11") == "gui-test-windows-11"


def test_product_key_element():
    assert "W269N" in product_key_element("Windows 11 Pro", None)
    assert "AAAAA-BBBBB" in product_key_element("Windows 11 Pro", "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE")
    assert product_key_element("Windows 11 Enterprise Evaluation", None) == ""
    with pytest.raises(Exception, match="no generic setup key"):
        product_key_element("Windows 11 Home", None)
