"""프로그램 강제 제거. 실제로 설치된 프로그램은 읽기만 하고, 지우기는 이 시험이 만든 가짜 프로그램에만 한다.

- 가짜 프로그램: HKCU 의 Uninstall 아래 'MiniHeavenTest_<무작위>' 키 + 임시 폴더
- MINIHEAVEN_UNINSTALL_TEST_PREFIX 로 그 이름이 없는 항목은 지우지 못하게 막는다(core/uninstall.execute)
- 휴지통으로 보낸 시험 폴더는 끝나고 휴지통에서도 지운다(원래 경로가 정확히 같은 것만)
- 관리자 권한(UAC) 경로는 사람이 허용 창을 눌러야 해서 자동 시험에서 뺀다(test_helper_* 는 같은 코드를 권한 없이 부름)
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import time
import uuid
import winreg
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.api import Api
from app.core import uninstall as u

HKCU_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


# ---------- 휴지통 정리(시험이 보낸 것만) ----------

def _sid() -> str:
    # 글자로 받으면 콘솔 코드 페이지에 따라 풀기에 실패해 비어 올 수 있다(사용자 이름이 한글일 때 등). SID는 영문·숫자뿐
    out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True).stdout.decode("ascii", "replace")
    return out.strip().split(",")[-1].strip('"')


def recycle_entries(original: Path, under: bool = False) -> list[tuple[Path, Path]]:
    """원래 경로가 original 인(under=True 면 그 폴더 안에 있던) 휴지통 항목($I 정보 파일, $R 내용)"""
    bin_dir = Path(f"{original.drive}\\$Recycle.Bin") / _sid()
    found = []
    if not bin_dir.is_dir():
        return found
    want = os.path.normcase(str(original))
    for info in bin_dir.glob("$I*"):
        data = info.read_bytes()
        if len(data) < 28:
            continue
        version = struct.unpack_from("<q", data, 0)[0]
        if version == 2:
            n = struct.unpack_from("<i", data, 24)[0]
            path = data[28:28 + n * 2].decode("utf-16-le").rstrip("\0")
        else:
            path = data[24:24 + 520].decode("utf-16-le").split("\0")[0]
        got = os.path.normcase(path)
        if got == want or (under and got.startswith(want + "\\")):
            found.append((info, bin_dir / ("$R" + info.name[2:])))
    return found


def purge(original: Path, under: bool = False) -> None:
    import shutil

    for info, content in recycle_entries(original, under):
        if content.is_dir():
            shutil.rmtree(content, ignore_errors=True)
        elif content.exists():
            content.unlink()
        info.unlink(missing_ok=True)


# ---------- 가짜 프로그램 ----------

@dataclass
class Fake:
    name: str
    id: str
    root: Path
    install: Path
    menu: Path
    appdata: Path


def _set(key: str, values: dict) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        for n, v in values.items():
            if isinstance(v, int):
                winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, v)
            else:
                winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)


def _delete_tree(key: str) -> None:
    subprocess.run(["reg", "delete", f"HKCU\\{key}", "/f"], capture_output=True)


def _key_exists(key: str) -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, key))
        return True
    except OSError:
        return False


def _shortcut(lnk: Path, target: Path) -> None:
    import pythoncom
    from win32com.shell import shell

    pythoncom.CoInitialize()
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.SetPath(str(target))
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(lnk), 0)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    name = f"MiniHeavenTest_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(u.TEST_PREFIX_ENV, name)
    root = tmp_path / "시험 PC"
    install = root / "Programs" / f"{name} 앱 🧪"
    (install / "bin").mkdir(parents=True)
    (install / "bin" / "app.exe").write_bytes(b"MZ fake")
    (install / "설정.ini").write_text("x=1", encoding="utf-8")
    menu = root / "시작 메뉴"
    menu.mkdir()
    appdata = root / "AppData" / "Roaming"
    appdata.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(appdata))
    monkeypatch.setenv("LOCALAPPDATA", str(root / "AppData" / "Local"))
    monkeypatch.setattr(u, "_shortcut_dirs", lambda: [str(menu)])
    f = Fake(name=name, id=f"HKCU\\{name}", root=root, install=install, menu=menu, appdata=appdata)
    created = [f"{HKCU_UNINSTALL}\\{name}", f"Software\\{name} 회사"]
    yield f
    for key in created:
        _delete_tree(key)
    purge(root, under=True)  # 이 시험의 임시 폴더 안에서 휴지통으로 간 것만


def register(f: Fake, **values) -> None:
    base = {"DisplayName": f"{f.name} 시험 프로그램", "DisplayVersion": "1.2.3", "Publisher": f"{f.name} 회사",
            "InstallLocation": str(f.install), "UninstallString": f'"{f.install / "unins000.exe"}" /SILENT'}
    base.update(values)
    _set(f"{HKCU_UNINSTALL}\\{f.name}", {k: v for k, v in base.items() if v is not None})


# ---------- 목록·진단 ----------

def test_list_reads_and_diagnoses(fake):
    register(fake, InstallLocation=str(fake.root / "없는 폴더"))
    p = next(x for x in u.list_programs() if x.id == fake.id)
    assert p.scope == "user" and p.version == "1.2.3"
    assert set(p.problems) == {"uninstaller_missing", "folder_missing"}
    assert not p.protected
    api_row = next(x for x in Api().uninstall_list() if x["id"] == fake.id)
    assert api_row["problems"] == p.problems


def test_protected_programs_cannot_be_force_removed(fake):
    register(fake, DisplayName=f"Microsoft Visual C++ 2099 Redistributable {fake.name}")
    p = u.get_program(fake.id)
    assert p.protected == "system"
    with pytest.raises(PermissionError):
        u.scan(fake.id)
    assert Api().uninstall_scan(fake.id)["error"] == "protected"
    assert Api().uninstall_execute(fake.id, ["key"])["error"] == "protected"
    assert _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")


def test_system_components_are_hidden(fake):
    register(fake, SystemComponent=1)
    assert all(x.id != fake.id for x in u.list_programs())


# ---------- 남은 것 찾기 ----------

def test_scan_finds_leftovers_with_safe_defaults(fake):
    register(fake)
    _shortcut(fake.menu / f"{fake.name} 실행.lnk", fake.install / "bin" / "app.exe")
    _shortcut(fake.menu / "다른 프로그램.lnk", fake.root / "다른 곳" / "x.exe")
    data = fake.appdata / f"{fake.name} 시험 프로그램"
    data.mkdir()
    (data / "기록.db").write_bytes(b"1")
    _set(f"Software\\{fake.name} 회사\\{fake.name} 시험 프로그램", {"Theme": "dark"})
    p, items = u.scan(fake.id)
    kinds = {i.kind: i for i in items}
    assert kinds["uninstall_key"].default and kinds["folder"].default and kinds["shortcut"].default
    assert not kinds["data_folder"].default and not kinds["settings_key"].default  # 설정은 기본으로 남김
    assert kinds["folder"].target == str(fake.install) and kinds["folder"].size > 0
    assert [i.target for i in items if i.kind == "shortcut"] == [str(fake.menu / f"{fake.name} 실행.lnk")]
    assert not any(i.admin for i in items)  # 사용자 폴더·HKCU만: 관리자 권한 필요 없음
    assert kinds["uninstall_key"].display == f"HKEY_CURRENT_USER\\{HKCU_UNINSTALL}\\{fake.name}"
    assert kinds["settings_key"].display == f"HKEY_CURRENT_USER\\Software\\{fake.name} 회사\\{fake.name} 시험 프로그램"
    assert kinds["folder"].display == str(fake.install)


def test_item_display_for_32bit_view():
    item = u.Item(id="key", kind="uninstall_key", target="HKLM32\\{ABC}", default=True, admin=True)
    assert item.display == "HKEY_LOCAL_MACHINE\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{ABC}"


@pytest.mark.parametrize("where", ["documents", "parent_of_other", "link"])
def test_unsafe_install_folder_is_never_offered(fake, where, tmp_path):
    if where == "documents":
        location = os.path.join(os.environ["USERPROFILE"], "Documents")
    elif where == "parent_of_other":
        # 다른 프로그램(가짜)이 설치된 폴더를 품은 폴더
        other = f"{fake.name}_other"
        (fake.root / "Programs" / "다른 앱").mkdir(parents=True)
        _set(f"{HKCU_UNINSTALL}\\{other}", {"DisplayName": f"{other} 다른 프로그램", "InstallLocation": str(fake.root / "Programs" / "다른 앱")})
        location = str(fake.root / "Programs")
    else:
        real = tmp_path / "링크가 가리키는 진짜 폴더"
        real.mkdir()
        (real / "중요.txt").write_text("지우면 안 됨", encoding="utf-8")
        link = fake.root / f"{fake.name} 연결"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], capture_output=True, check=True)
        location = str(link)
    try:
        register(fake, InstallLocation=location)
        _p, items = u.scan(fake.id)
        assert [i.kind for i in items if i.kind == "folder"] == []
        assert [i.kind for i in items] == ["uninstall_key"]
    finally:
        if where == "parent_of_other":
            _delete_tree(f"{HKCU_UNINSTALL}\\{fake.name}_other")
        if where == "link":
            os.rmdir(location)  # 연결만 지운다(가리키는 폴더는 그대로)
            assert (tmp_path / "링크가 가리키는 진짜 폴더" / "중요.txt").exists()


# ---------- 지우기 ----------

def test_execute_backs_up_and_uses_recycle_bin(fake):
    register(fake)
    lnk = fake.menu / f"{fake.name} 실행.lnk"
    _shortcut(lnk, fake.install / "bin" / "app.exe")
    _set(f"Software\\{fake.name} 회사\\{fake.name} 시험 프로그램", {"Theme": "dark"})
    _p, items = u.scan(fake.id)
    chosen = [i.id for i in items]
    result = Api().uninstall_execute(fake.id, chosen)
    assert all(r["outcome"] == "ok" for r in result["results"]), result
    assert not fake.install.exists() and not lnk.exists()
    assert not _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")
    assert not _key_exists(f"Software\\{fake.name} 회사\\{fake.name} 시험 프로그램")
    # 휴지통에 들어갔다(되살릴 수 있음)
    assert recycle_entries(fake.install) and recycle_entries(lnk)
    # 레지스트리는 .reg 백업이 있고, 두 번 누르면(가져오기) 되돌아온다
    backup = Path(result["backup"])
    regs = sorted(backup.glob("*.reg"))
    assert len(regs) == 2 and (backup / "제거 기록.json").is_file()
    record = json.loads((backup / "제거 기록.json").read_text(encoding="utf-8"))
    assert record["program"]["name"] == f"{fake.name} 시험 프로그램"
    for r in regs:
        assert subprocess.run(["reg", "import", str(r)], capture_output=True).returncode == 0
    assert _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")
    assert u.get_program(fake.id).name == f"{fake.name} 시험 프로그램"


def test_execute_only_what_scan_finds(fake, monkeypatch):
    register(fake)
    # 계획에 모르는 항목이 섞여도 지우지 않는다(경로가 아니라 id로만 고르고, 다시 찾은 것만 지움)
    result = u.execute(fake.id, ["folder", "../../../Windows", "lnk99"], str(fake.root / "백업"))
    assert [r["kind"] for r in result["results"]] == ["folder"]
    assert result["skipped"] == ["../../../Windows", "lnk99"]
    assert _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")  # 고르지 않은 등록 정보는 그대로
    # 시험용 안전 장치: 이름이 다르면 거절
    monkeypatch.setenv(u.TEST_PREFIX_ENV, "다른시험이름")
    with pytest.raises(PermissionError):
        u.execute(fake.id, ["key"], str(fake.root / "백업2"))
    assert _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")


def test_helper_checks_plan_hash(fake):
    """관리자 권한 쪽 도우미: 계획 파일이 바뀌었으면(해시 불일치) 아무것도 하지 않는다."""
    register(fake)
    plan = fake.root / "plan.json"
    result_file = fake.root / "result.json"
    data = json.dumps({"program": fake.id, "chosen": ["key"], "backup": str(fake.root / "백업"),
                       "result": str(result_file)}, ensure_ascii=False).encode("utf-8")
    plan.write_bytes(data)
    assert u.helper_main([str(plan), "0" * 64]) == 3
    assert _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}") and not result_file.exists()
    assert u.helper_main([str(plan), hashlib.sha256(data).hexdigest()]) == 0
    assert json.loads(result_file.read_text(encoding="utf-8"))["results"][0]["outcome"] == "ok"
    assert not _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")


def test_gone_program(fake):
    assert Api().uninstall_scan(fake.id)["error"] == "program_gone"
    assert Api().uninstall_execute(fake.id, ["key"])["error"] == "program_gone"
    assert Api().uninstall_scan("HKLM64\\..\\..\\Windows")["error"] == "program_gone"


# ---------- 정상 제거 ----------

def test_run_normal_uninstaller(fake):
    """프로그램이 가진 제거 프로그램을 연다. 가짜 제거 프로그램은 자기 등록 정보를 지운다."""
    script = fake.install / "unins000.cmd"
    script.write_text(f'@reg delete "HKCU\\{HKCU_UNINSTALL}\\{fake.name}" /f >nul\r\n', encoding="cp949")
    register(fake, UninstallString=f'"{script}"')
    assert not u.get_program(fake.id).problems
    assert Api().uninstall_run(fake.id) == "ok"
    deadline = time.time() + 15
    while time.time() < deadline and _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}"):
        time.sleep(0.2)
    assert not _key_exists(f"{HKCU_UNINSTALL}\\{fake.name}")


def test_command_parsing():
    assert u.command_exe(r'"C:\Program Files\Foo\unins000.exe" /SILENT') == r"C:\Program Files\Foo\unins000.exe"
    assert u.command_exe(r"C:\Program Files\Foo Bar\uninstall.exe -q") == r"C:\Program Files\Foo Bar\uninstall.exe"
    assert u.command_exe("MsiExec.exe /X{12345678-1234-1234-1234-123456789012}") == "MsiExec.exe"
    assert u.command_exe(r'rundll32.exe "C:\Program Files\X\x.dll",Uninstall') == r"C:\Program Files\X\x.dll"
    assert u.command_exe("") is None
