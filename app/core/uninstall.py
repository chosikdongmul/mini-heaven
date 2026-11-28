"""프로그램 강제 제거. 앱에서 유일하게 '지우는' 기능이라 되돌릴 수 있게, 그리고 넓게 지우지 않게 만든다.

흐름
1. list_programs(): '앱 및 기능'과 같은 목록(레지스트리 Uninstall 키 3곳)을 읽고, 고장(제거 프로그램·설치 폴더·
   윈도우 설치 관리자 기록이 없음)과 보호(윈도우·런타임·드라이버·이 앱 자신) 여부를 붙인다. 읽기만 한다.
2. run_uninstaller(): 먼저 프로그램이 가진 제거 프로그램을 연다(정상 제거).
3. scan(): 남은 것 후보를 찾는다. 등록 정보(Uninstall 키), 설치 폴더, 바로 가기, (기본 해제) 설정 폴더·설정 레지스트리.
4. execute(): 고른 항목을 지운다.
   - 지우기 직전에 scan()을 다시 돌려, 그 결과에 있는 항목만 지운다(계획 파일이 바뀌어도 다른 것은 못 지움).
   - 레지스트리는 .reg 로 백업한 뒤에만 지운다(백업이 안 되면 안 지움). 파일·폴더는 휴지통으로 보낸다.
   - 관리자 권한이 필요한 항목이 있으면 같은 앱을 관리자 권한으로 한 번 더 띄워(UAC 확인 창) 그쪽에서 지운다.

안전 규칙(is_safe_folder): 드라이브 맨 위, 윈도우 폴더, Program Files·ProgramData·사용자 폴더 같은 뿌리 폴더,
그 안의 Microsoft·Common Files, 바로 가기 연결(정션)은 지우지 않는다. 다른 프로그램이 설치된 폴더를 품은 폴더도 지우지 않는다.

시험용 안전 장치: 환경 변수 MINIHEAVEN_UNINSTALL_TEST_PREFIX 가 있으면 그 글자가 들어간 항목만 지운다.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import winreg
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths

UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
ROOTS = {
    # id 앞부분: (루트, 레지스트리 보기, reg.exe 이름, reg.exe 보기 스위치)
    "HKLM64": (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "HKLM", "/reg:64"),
    "HKLM32": (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "HKLM", "/reg:32"),
    "HKCU": (winreg.HKEY_CURRENT_USER, 0, "HKCU", "/reg:64"),
}
TEST_PREFIX_ENV = "MINIHEAVEN_UNINSTALL_TEST_PREFIX"
GUID = re.compile(r"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 강제 제거를 막는 프로그램(정상 제거는 됨): 윈도우 동작·다른 프로그램이 기대는 것
PROTECTED_NAMES = [
    r"^Microsoft Visual C\+\+", r"^Microsoft \.NET", r"^Microsoft ASP\.NET", r"^Microsoft Windows Desktop Runtime",
    r"^Microsoft Edge", r"WebView2", r"^Windows ", r"^Microsoft Update Health", r"^Microsoft Windows",
    r"^Update for ", r"^Security Update", r"^Hotfix", r"\(KB\d+\)",
]
PROTECTED_SELF = "미니프로그램천국"
SELF_APP_ID = "{6B8E3A52-5C1E-4F7A-9D3B-2A7C1E9F4D10}"  # packaging/installer.iss 의 AppId


# ---------- 경로 ----------

def _env(name: str) -> str | None:
    v = os.environ.get(name)
    return os.path.normcase(os.path.abspath(v)) if v else None


def _known_folder(fid: str) -> str | None:
    """바탕화면·문서 같은 사용자 폴더(위치를 옮겼어도 맞게)."""
    try:
        from win32com.shell import shell  # type: ignore[import-not-found]

        return os.path.normcase(shell.SHGetKnownFolderPath(fid, 0, None))
    except Exception:
        return None


def protected_roots() -> tuple[set[str], set[str]]:
    """(그 자체를 지우면 안 되는 폴더, 그 안 전체를 지우면 안 되는 폴더)"""
    exact = set()
    for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "USERPROFILE", "APPDATA",
                 "LOCALAPPDATA", "PUBLIC", "TEMP", "TMP", "ALLUSERSPROFILE"):  # 드라이브 맨 위는 따로 막음
        v = _env(name)
        if v:
            exact.add(v)
    local = _env("LOCALAPPDATA")
    if local:
        exact.add(os.path.join(local, "programs"))
        exact.add(os.path.join(local, "temp"))
    home = _env("USERPROFILE")
    if home:
        exact.add(os.path.dirname(home))  # C:\Users
        for sub in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive", "AppData",
                    r"AppData\LocalLow", "Favorites", "Links", "Saved Games", "Contacts", "Searches"):
            exact.add(os.path.normcase(os.path.join(home, sub)))
    for fid in ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
                "{374DE290-123F-4565-9164-39C4925E467B}", "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
                "{4BD8D571-6D19-48D3-BE97-422220080E43}", "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
                "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}", "{625B53C3-AB48-4EC1-BA1F-A1EF4146FC19}",
                "{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}", "{0139D44E-6AFE-49F2-8690-3DAFCAE6FFB8}"):
        p = _known_folder(fid)
        if p:
            exact.add(p)
    inside = set()
    windir = _env("WINDIR") or _env("SystemRoot")
    if windir:
        inside.add(windir)
    for name in ("CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432"):
        v = _env(name)
        if v:
            inside.add(v)
    for base in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        v = _env(base)
        if v:
            for sub in ("WindowsApps", "Windows Defender", "Windows Defender Advanced Threat Protection", "Windows NT",
                        "Windows Mail", "Windows Media Player", "Windows Photo Viewer", "Windows Sidebar",
                        "Windows Security", "Microsoft", "ModifiableWindowsApps", "Internet Explorer"):
                inside.add(os.path.join(v, sub.lower()))
    for base in ("ProgramData", "APPDATA", "LOCALAPPDATA"):
        v = _env(base)
        if v:
            inside.add(os.path.join(v, "microsoft"))
            inside.add(os.path.join(v, "packages"))
    pd = _env("ProgramData")
    if pd:
        inside.add(os.path.join(pd, "package cache"))
    inside.add(os.path.normcase(str(paths.ROOT)))  # 이 앱 자신
    return exact, inside


def _is_link(p: str) -> bool:
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(p)
        return attrs != -1 and attrs != 0xFFFFFFFF and bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except Exception:
        return False


def _within(child: str, parent: str) -> bool:
    child, parent = os.path.normcase(child).rstrip("\\"), os.path.normcase(parent).rstrip("\\")
    return child == parent or child.startswith(parent + "\\")


def is_safe_folder(path: str, others: list[str] | None = None, tokens: list[str] | None = None) -> str | None:
    """지워도 되는 폴더면 None, 아니면 이유 코드.

    others: 다른 프로그램들이 설치된 폴더(이 폴더가 그것을 품으면 안 됨)
    tokens: 프로그램 이름 조각(드라이브 바로 아래 폴더는 이름이 맞을 때만)"""
    if not path or not os.path.isabs(path):
        return "not_absolute"
    p = os.path.normcase(os.path.abspath(path)).rstrip("\\")
    if not os.path.isdir(p):
        return "missing"
    # 정션·심볼릭 링크(자신이나 위 폴더): 다른 곳을 가리킬 수 있어 건드리지 않는다
    cur = p
    while len(cur) > 3:
        if _is_link(cur):
            return "link"
        cur = os.path.dirname(cur)
    drive, rest = os.path.splitdrive(p)
    parts = [x for x in rest.split("\\") if x]
    if not drive or not parts:
        return "drive_root"
    exact, inside = protected_roots()
    if p in exact:
        return "protected"
    if any(_within(p, x) for x in inside):
        return "protected"
    if any(_within(x, p) for x in inside | exact if len(x) > 3):
        return "protected"  # 보호 폴더를 품은 폴더(예: C:\Users)
    if len(parts) == 1:
        name = parts[0].lower()
        if not tokens or not any(t in name for t in tokens):
            return "too_shallow"
    for other in others or []:
        if other and _within(other, p) and os.path.normcase(other).rstrip("\\") != p:
            return "shared"
    return None


def _norm_tokens(*names: str) -> list[str]:
    out = []
    for n in names:
        for t in re.split(r"[\s\-_.,()\[\]]+", (n or "").lower()):
            if len(t) >= 3 and not t.isdigit() and t not in ("inc", "ltd", "corp", "corporation", "co", "the", "and", "for",
                                                               "x64", "x86", "bit", "version", "setup", "korea"):
                out.append(t)
    return out


def _clean_path(value: str | None) -> str:
    v = os.path.expandvars((value or "").strip().strip('"').strip())
    v = re.sub(r",\s*-?\d+$", "", v)  # 아이콘 번호(",0")
    return v.rstrip("\\")


def command_exe(cmd: str | None) -> str | None:
    """제거 명령에서 실행 파일 경로. rundll32 는 뒤의 DLL 경로."""
    if not cmd:
        return None
    cmd = os.path.expandvars(cmd.strip())
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        exe, args = (cmd[1:end], cmd[end + 1:]) if end > 0 else (cmd[1:], "")
    else:
        m = re.match(r"(.+?\.(?:exe|cmd|bat|com))(?=\s|$)(.*)", cmd, re.I)
        exe, args = (m.group(1), m.group(2)) if m else (cmd.split(" ")[0], "")
    if os.path.basename(exe).lower() == "rundll32.exe":
        m = re.match(r'\s*"?([^",]+\.dll)', args, re.I)
        if m:
            return m.group(1)
    return exe


def _exe_exists(exe: str | None) -> bool:
    if not exe:
        return False
    if os.path.isabs(exe):
        return os.path.isfile(exe)
    found = subprocess.run(["where", exe], capture_output=True, creationflags=_NO_WINDOW).returncode == 0
    return found or os.path.isfile(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", exe))


# ---------- 윈도우 설치 관리자(MSI) ----------

def _msi_state(code: str) -> tuple[int, str | None]:
    """(설치 상태, 보관된 설치 파일 경로). 상태 5 = 설치됨."""
    try:
        msi = ctypes.WinDLL("msi")
        state = msi.MsiQueryProductStateW(ctypes.c_wchar_p(code))
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        rc = msi.MsiGetProductInfoW(ctypes.c_wchar_p(code), ctypes.c_wchar_p("LocalPackage"), buf, ctypes.byref(size))
        return state, (buf.value if rc == 0 else None)
    except OSError:
        return -1, None


# ---------- 목록 ----------

@dataclass
class Program:
    id: str
    name: str
    version: str = ""
    publisher: str = ""
    location: str = ""
    uninstall: str = ""
    msi: str = ""
    size_kb: int = 0
    date: str = ""
    icon: str = ""
    scope: str = "machine"  # machine | user
    problems: list[str] = field(default_factory=list)
    protected: str = ""  # 이유 코드(있으면 강제 제거 막음)

    @property
    def root(self) -> str:
        return self.id.split("\\", 1)[0]

    @property
    def key(self) -> str:
        return self.id.split("\\", 1)[1]


def _value(k, name: str):
    try:
        return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _read_program(root_id: str, sub: str) -> Program | None:
    hive, view, *_ = ROOTS[root_id]
    try:
        k = winreg.OpenKey(hive, f"{UNINSTALL}\\{sub}", 0, winreg.KEY_READ | view)
    except OSError:
        return None
    with k:
        name = _value(k, "DisplayName")
        if not name or not str(name).strip():
            return None
        if _value(k, "SystemComponent") == 1 or _value(k, "ParentKeyName") or \
                str(_value(k, "ReleaseType") or "") in ("Update", "Hotfix", "Security Update"):
            return None
        uninstall = str(_value(k, "UninstallString") or "")
        msi = ""
        if GUID.fullmatch(sub) and (_value(k, "WindowsInstaller") == 1 or "msiexec" in uninstall.lower()):
            msi = sub.upper()
        elif "msiexec" in uninstall.lower():
            m = GUID.search(uninstall)
            msi = m.group(0).upper() if m else ""
        date = str(_value(k, "InstallDate") or "")
        p = Program(
            id=f"{root_id}\\{sub}", name=str(name).strip(), version=str(_value(k, "DisplayVersion") or ""),
            publisher=str(_value(k, "Publisher") or "").strip(), location=_clean_path(_value(k, "InstallLocation")),
            uninstall=uninstall, msi=msi, size_kb=int(_value(k, "EstimatedSize") or 0) if str(_value(k, "EstimatedSize") or "0").isdigit() else 0,
            date=f"{date[:4]}-{date[4:6]}-{date[6:8]}" if re.fullmatch(r"\d{8}", date) else "",
            icon=_clean_path(_value(k, "DisplayIcon")), scope="user" if root_id == "HKCU" else "machine",
        )
    _diagnose(p)
    return p


def _diagnose(p: Program) -> None:
    if p.msi:
        state, package = _msi_state(p.msi)
        if state != 5:
            p.problems.append("msi_unregistered")
        elif not package or not os.path.isfile(package):
            p.problems.append("msi_cache_missing")
    elif not p.uninstall:
        p.problems.append("no_uninstall_command")
    elif not _exe_exists(command_exe(p.uninstall)):
        p.problems.append("uninstaller_missing")
    if p.location and not os.path.isdir(p.location):
        p.problems.append("folder_missing")
    if any(re.search(rx, p.name, re.I) for rx in PROTECTED_NAMES):
        p.protected = "system"
    if p.name == PROTECTED_SELF or p.key.upper().startswith(SELF_APP_ID):
        p.protected = "self"


def list_programs() -> list[Program]:
    out: dict[str, Program] = {}
    for root_id, (hive, view, *_rest) in ROOTS.items():
        try:
            k = winreg.OpenKey(hive, UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                p = _read_program(root_id, sub)
                if p:
                    out[p.id] = p
    # 64비트 레지스트리 보기가 없는(32비트) 경우 같은 키가 두 번 읽힐 수 있다
    seen, unique = set(), []
    for p in sorted(out.values(), key=lambda x: x.name.lower()):
        sig = (p.name, p.version, p.key, p.scope)
        if sig not in seen:
            seen.add(sig)
            unique.append(p)
    return unique


def get_program(program_id: str) -> Program | None:
    root_id, _, sub = program_id.partition("\\")
    if root_id not in ROOTS or not sub or "\\" in sub:
        return None
    return _read_program(root_id, sub)


# ---------- 남은 것 찾기 ----------

@dataclass
class Item:
    id: str
    kind: str  # uninstall_key | folder | shortcut | data_folder | settings_key
    target: str  # 레지스트리: "HKLM64\\Software\\...", 파일: 전체 경로
    default: bool
    admin: bool
    size: int = 0
    display: str = ""  # 화면에 보일 위치(레지스트리는 HKEY_... 전체 경로)

    def __post_init__(self) -> None:
        if self.display:
            return
        if self.kind in ("uninstall_key", "settings_key"):
            root_id, _, sub = self.target.partition("\\")
            hive = "HKEY_CURRENT_USER" if root_id == "HKCU" else "HKEY_LOCAL_MACHINE"
            if self.kind == "uninstall_key":
                sub = f"{UNINSTALL}\\{sub}"
            if root_id == "HKLM32":
                sub = re.sub(r"^Software\\", r"Software\\WOW6432Node\\", sub, count=1, flags=re.I)
            self.display = f"{hive}\\{sub}"
        else:
            self.display = self.target


def _folder_size(p: str, limit: int = 200_000) -> int:
    total = n = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
            n += 1
            if n > limit:
                return total
    return total


def _needs_admin(path: str) -> bool:
    home = _env("USERPROFILE")
    return not (home and _within(path, home))


def _install_folder(p: Program, others: list[str]) -> tuple[str | None, str]:
    """설치 폴더(지워도 되는 것만)와, 못 쓰는 이유"""
    tokens = _norm_tokens(p.name, p.publisher)
    candidates = []
    if p.location:
        candidates.append((p.location, True))
    else:
        # 위치가 안 적힌 프로그램: 아이콘·제거 프로그램이 있는 폴더 중 이름이 맞는 것만
        for guess in (p.icon, command_exe(p.uninstall) or ""):
            if guess and os.path.isabs(guess):
                d = os.path.dirname(guess)
                if any(t in os.path.basename(d).lower() for t in tokens):
                    candidates.append((d, False))
    reason = "none"
    for folder, _stated in candidates:
        r = is_safe_folder(folder, others, tokens)
        if r is None:
            return os.path.abspath(folder), ""
        reason = r
    return None, reason


def _shell():
    """바로 가기(.lnk) 읽기 도구(IShellLink). 없으면 None"""
    try:
        import pythoncom
        from win32com.shell import shell  # type: ignore[import-not-found]

        pythoncom.CoInitialize()
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        return link
    except Exception:
        return None


def _shortcut_target(link, lnk: str) -> str:
    try:
        import pythoncom

        link.QueryInterface(pythoncom.IID_IPersistFile).Load(lnk, 0)
        return str(link.GetPath(0x4)[0] or "")  # SLGP_RAWPATH: 환경 변수 그대로가 아니라 적힌 경로
    except Exception:
        return ""


def _shortcut_dirs() -> list[str]:
    dirs = []
    for base, sub in (("APPDATA", r"Microsoft\Windows\Start Menu\Programs"), ("ProgramData", r"Microsoft\Windows\Start Menu\Programs")):
        v = os.environ.get(base)
        if v:
            dirs.append(os.path.join(v, sub))
    for fid in ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}"):  # 바탕화면, 공용 바탕화면
        d = _known_folder(fid)
        if d:
            dirs.append(d)
    return [d for d in dirs if os.path.isdir(d)]


def _shortcuts(folders: list[str]) -> list[str]:
    """설치 폴더(지금 없어도 원래 위치)를 가리키는 바로 가기"""
    folders = [f for f in folders if f]
    shell = _shell() if folders else None
    if shell is None:
        return []
    out = []
    for d in _shortcut_dirs():
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f.lower().endswith(".lnk"):
                    full = os.path.join(root, f)
                    target = os.path.expandvars(_shortcut_target(shell, full))
                    if target and any(_within(target, x) for x in folders):
                        out.append(full)
    return out


def _settings_keys(p: Program) -> list[tuple[str, str]]:
    """설정 레지스트리: Software\\<게시자>\\<이름> 만(게시자 키 전체는 절대 아님)"""
    pub = re.sub(r"[\\/]", "", p.publisher).strip()
    name = re.sub(r"[\\/]", "", re.sub(r"\s+\d+(\.\d+)+.*$", "", p.name)).strip()
    if len(pub) < 3 or len(name) < 3 or pub.lower() in ("microsoft", "microsoft corporation", "classes", "policies",
                                                       "wow6432node", "windows", "clients", "registeredapplications"):
        return []
    found = []
    for root_id in ("HKCU", "HKLM64", "HKLM32"):
        hive, view, *_ = ROOTS[root_id]
        sub = f"Software\\{pub}\\{name}"
        try:
            winreg.CloseKey(winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | view))
            found.append((root_id, sub))
        except OSError:
            pass
    return found


def _data_folders(p: Program, install: str | None, others: list[str]) -> list[str]:
    names = {re.sub(r"\s+v?\d+(\.\d+)+.*$", "", p.name).strip()}
    if install:
        names.add(os.path.basename(install))
    deny = {"microsoft", "windows", "temp", "packages", "programs", "common files", "local", "roaming", "google", "adobe"}
    names = {n for n in names if len(n) >= 3 and n.lower() not in deny}
    out = []
    for base in ("APPDATA", "LOCALAPPDATA", "ProgramData"):
        b = os.environ.get(base)
        if not b:
            continue
        for n in names:
            for cand in (os.path.join(b, n), os.path.join(b, p.publisher, n) if len(p.publisher) >= 3 else None):
                if cand and os.path.isdir(cand) and is_safe_folder(cand, others) is None and \
                        not (install and _within(cand, install)) and cand not in out:
                    out.append(cand)
    return out


def scan(program_id: str) -> tuple[Program, list[Item]]:
    p = get_program(program_id)
    if p is None:
        raise LookupError("gone")
    if p.protected:
        raise PermissionError(p.protected)
    others = [o.location for o in list_programs() if o.id != p.id and o.location]
    items = [Item(id="key", kind="uninstall_key", target=p.id, default=True, admin=p.scope == "machine")]
    install, _reason = _install_folder(p, others)
    if install:
        items.append(Item(id="folder", kind="folder", target=install, default=True, admin=_needs_admin(install),
                          size=_folder_size(install)))
    for n, lnk in enumerate(_shortcuts([install or "", p.location])):
        items.append(Item(id=f"lnk{n}", kind="shortcut", target=lnk, default=True, admin=_needs_admin(lnk)))
    for n, d in enumerate(_data_folders(p, install, others)):
        items.append(Item(id=f"data{n}", kind="data_folder", target=d, default=False, admin=_needs_admin(d),
                          size=_folder_size(d)))
    for n, (root_id, sub) in enumerate(_settings_keys(p)):
        items.append(Item(id=f"set{n}", kind="settings_key", target=f"{root_id}\\{sub}", default=False,
                          admin=root_id != "HKCU"))
    return p, items


# ---------- 지우기 ----------

def _key_path(item: Item) -> tuple[str, str]:
    """(reg.exe 키 이름, 레지스트리 보기 스위치)"""
    if item.kind == "uninstall_key":
        root_id, _, sub = item.target.partition("\\")
        return f"{ROOTS[root_id][2]}\\{UNINSTALL}\\{sub}", ROOTS[root_id][3]
    root_id, _, sub = item.target.partition("\\")
    return f"{ROOTS[root_id][2]}\\{sub}", ROOTS[root_id][3]


def _reg(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["reg", *args], capture_output=True, creationflags=_NO_WINDOW, timeout=60)


def _backup_and_delete_key(item: Item, backup: Path, n: int) -> str:
    key, switch = _key_path(item)
    out = backup / f"레지스트리 {n:02d}.reg"
    r = _reg(["export", key, str(out), "/y", switch])
    if r.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        return "backup_failed"
    r = _reg(["delete", key, "/f", switch])
    return "ok" if r.returncode == 0 else "failed"


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


FO_DELETE = 3
FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 0x4, 0x10, 0x40, 0x400, 0x4000


def to_recycle_bin(path: str) -> str:
    """휴지통으로. 휴지통에 안 들어갈 만큼 크면 윈도우가 '영구 삭제할까요?'를 묻는다(사용자가 정함)."""
    op = _SHFILEOPSTRUCTW(None, FO_DELETE, os.path.abspath(path) + "\0", None,
                          FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT | FOF_WANTNUKEWARNING,
                          False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if op.fAnyOperationsAborted:
        return "canceled"
    return "ok" if rc == 0 and not os.path.exists(path) else "failed"


def needs_admin(items: list[Item]) -> bool:
    return any(i.admin for i in items)


def backup_dir(p: Program) -> Path:
    safe = re.sub(r'[\\/:*?"<>|]', "_", p.name)[:60]
    return paths.data_dir() / "제거 백업" / f"{dt.datetime.now():%Y-%m-%d %H%M%S} {safe}"


def execute(program_id: str, chosen: list[str], backup: str) -> dict:
    """고른 항목(id)을 지운다. 이 함수 안에서 다시 찾은 항목만 지운다."""
    p, items = scan(program_id)
    by_id = {i.id: i for i in items}
    picked = [by_id[c] for c in chosen if c in by_id]
    prefix = os.environ.get(TEST_PREFIX_ENV)
    if prefix:
        bad = [i.target for i in picked if prefix not in i.target]
        if bad:
            raise PermissionError(f"시험 중에는 '{prefix}'가 들어간 항목만 지운다: {bad}")
    folder = Path(backup)
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    # 파일 먼저(실패해도 등록 정보가 남아 다시 시도할 수 있게), 등록 정보는 맨 끝에
    order = sorted(picked, key=lambda i: i.kind == "uninstall_key")
    for n, item in enumerate(order, 1):
        if item.kind in ("uninstall_key", "settings_key"):
            outcome = _backup_and_delete_key(item, folder, n)
        else:
            outcome = to_recycle_bin(item.target)
        results.append({**asdict(item), "outcome": outcome})
    record = {"program": asdict(p), "when": dt.datetime.now().isoformat(timespec="seconds"), "results": results,
              "skipped": [c for c in chosen if c not in by_id]}
    (folder / "제거 기록.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"results": results, "backup": str(folder), "skipped": record["skipped"]}


# ---------- 관리자 권한으로 지우기 ----------

class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


SEE_MASK_NOCLOSEPROCESS = 0x40
ERROR_CANCELLED = 1223


def _shell_execute(file: str, params: str, verb: str, directory: str | None, wait: bool) -> tuple[bool, int]:
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb, info.lpFile, info.lpParameters, info.lpDirectory = verb, file, params, directory
    info.nShow = 0 if verb == "runas" else 1
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return False, ctypes.get_last_error()
    if wait and info.hProcess:
        kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        kernel32.CloseHandle(info.hProcess)
        return True, code.value
    if info.hProcess:
        kernel32.CloseHandle(info.hProcess)
    return True, 0


def _self_command() -> tuple[str, list[str], str | None]:
    if getattr(sys, "frozen", False):
        return sys.executable, [], None
    return sys.executable, ["-m", "app.main"], str(paths.ROOT)


def execute_elevated(program_id: str, chosen: list[str], backup: str) -> dict:
    """관리자 권한으로 이 앱을 한 번 더 띄워 지운다. 계획 파일의 SHA-256을 명령줄로 넘겨, 중간에 바뀌면 거절하게 한다."""
    work = paths.data_dir() / "uninstall-plan"
    work.mkdir(parents=True, exist_ok=True)
    plan_file = work / f"plan-{os.getpid()}-{dt.datetime.now():%H%M%S%f}.json"
    result_file = plan_file.with_suffix(".result.json")
    plan = {"program": program_id, "chosen": chosen, "backup": backup, "result": str(result_file),
            # 관리자 권한으로 뜬 쪽은 환경 변수를 물려받지 않을 수 있어, 시험용 안전 장치는 계획에 담아 넘긴다(해시로 보호됨)
            "test_prefix": os.environ.get(TEST_PREFIX_ENV, "")}
    data = json.dumps(plan, ensure_ascii=False).encode("utf-8")
    plan_file.write_bytes(data)
    # 결과 파일은 내가 먼저 만들어 둔다. 관리자 쪽이 새로 만들면 주인이 'Administrators'가 되어 내가 못 읽을 수 있다
    result_file.write_text("", encoding="utf-8")
    Path(backup).mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    exe, pre, cwd = _self_command()
    params = subprocess.list2cmdline([*pre, "--uninstall-helper", str(plan_file), digest])
    try:
        ok, code = _shell_execute(exe, params, "runas", cwd, wait=True)
        if not ok:
            return {"error": "uac_denied" if code == ERROR_CANCELLED else "elevation_failed"}
        text = result_file.read_text(encoding="utf-8") if result_file.is_file() else ""
        if not text.strip():
            return {"error": "elevation_failed", "code": code}
        return json.loads(text)
    finally:
        for f in (plan_file, result_file):
            try:
                f.unlink()
            except OSError:
                pass


def helper_main(argv: list[str]) -> int:
    """관리자 권한으로 뜬 쪽: 계획 파일을 확인하고 지운다."""
    plan_file, digest = Path(argv[0]), argv[1]
    data = plan_file.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        return 3
    plan = json.loads(data.decode("utf-8"))
    if plan.get("test_prefix"):
        os.environ[TEST_PREFIX_ENV] = plan["test_prefix"]
    try:
        result = execute(plan["program"], list(plan["chosen"]), plan["backup"])
    except LookupError:
        result = {"error": "program_gone"}
    except PermissionError as exc:
        result = {"error": "protected", "detail": str(exc)}
    Path(plan["result"]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


# ---------- 정상 제거 ----------

def run_uninstaller(program_id: str) -> str:
    """프로그램이 가진 제거 프로그램을 연다(기다리지 않음). MSI는 msiexec /x."""
    p = get_program(program_id)
    if p is None:
        return "program_gone"
    if p.msi and "msi_unregistered" not in p.problems:
        file, params = "msiexec.exe", f"/x {p.msi}"
    else:
        exe = command_exe(p.uninstall)
        if not _exe_exists(exe):
            return "uninstaller_missing"
        cmd = os.path.expandvars(p.uninstall.strip())
        if cmd.startswith('"'):
            end = cmd.find('"', 1)
            file, params = cmd[1:end], cmd[end + 1:].strip()
        else:
            m = re.match(r"(.+?\.(?:exe|cmd|bat|com))(?=\s|$)(.*)", cmd, re.I)
            file, params = (m.group(1), m.group(2).strip()) if m else (cmd, "")
    ok, code = _shell_execute(file, params, "open", None, wait=False)
    if not ok:
        return "uac_denied" if code == ERROR_CANCELLED else "launch_failed"
    return "ok"
