# PyInstaller 설정: python -m PyInstaller packaging/mini-heaven.spec (scripts/build.ps1 이 부른다)
# onedir 방식(백신 오탐이 적고 시작이 빠름). 결과: build/dist/MiniHeaven/
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent

# 도구(app/tools/*/tool.py)는 실행 중에 파일에서 불러오므로, 도구가 쓰는 라이브러리를 직접 알려 준다
hidden = collect_submodules("app") + [
    "pymupdf", "pdf2docx", "docx", "cv2", "numpy", "fontTools",
    "PIL", "pillow_heif", "olefile", "msoffcrypto",
    "win32com", "win32com.client", "pythoncom", "pywintypes",
    # 2차 도구: 배경 지우기(onnxruntime), 화면 캡처(mss), QR(qrcode), 음성 인식(faster-whisper)
    "onnxruntime", "mss", "qrcode", "qrcode.image.pil", "faster_whisper", "ctranslate2", "tokenizers", "av",
    # 3차 도구: 파일 비교(엑셀 .xlsx·.xls), 프로그램 강제 제거(바로 가기·알려진 폴더)
    "openpyxl", "xlrd", "win32com.shell", "win32com.shell.shell",
]
binaries = []
collected = []
# 음성 인식: VAD 모델(assets/*.onnx)과 CTranslate2 DLL까지 통째로
# DICOM: pydicom(사전·플러그인), 압축 풀기 pylibjpeg(+libjpeg·openjpeg 플러그인은 설치 정보(entry point)로 찾으므로 메타데이터도)
for _pkg in ("faster_whisper", "ctranslate2", "pydicom", "pylibjpeg", "libjpeg", "openjpeg"):
    _d, _b, _h = collect_all(_pkg)
    collected += _d
    binaries += _b
    hidden += _h
for _dist in ("pydicom", "pylibjpeg", "pylibjpeg-libjpeg", "pylibjpeg-openjpeg"):
    collected += copy_metadata(_dist)

datas = [
    (str(ROOT / "ui" / "dist"), "ui/dist"),
    (str(ROOT / "ui" / "fonts" / "LICENSES.md"), "ui/fonts"),  # 내장 글꼴 라이선스(OFL)
    (str(ROOT / "ui" / "fonts" / "OFL.txt"), "ui/fonts"),
    (str(ROOT / "themes"), "themes"),
    (str(ROOT / "assets" / "character"), "assets/character"),
    (str(ROOT / "assets" / "brand"), "assets/brand"),  # 만든 사람 마크
    (str(ROOT / "guide" / "guide.md"), "guide"),  # 사용 설명서 글(사람이 고침) + 그림
    (str(ROOT / "guide" / "img"), "guide/img"),
    (str(ROOT / "app" / "tools"), "app/tools"),
    (str(ROOT / "vendor" / "hwp2hwpx"), "vendor/hwp2hwpx"),
    (str(ROOT / "vendor" / "rvc"), "vendor/rvc"),  # 보이스 모델용 ONNX 구조 틀(가중치 없음, 약 1MB)
    (str(ROOT / "vendor" / "spellfix"), "vendor/spellfix"),  # 맞춤법 교정 ONNX 구조 틀(가중치 없음, 약 3MB)·라이선스
]
# VC++ 런타임: 처음 쓸 때 받는 LibreOffice(MSI를 풀기만 함)와 Ghostscript 옆에 복사해 둘 것
_system32 = Path(r"C:\Windows\System32")
datas += [(str(_system32 / n), "vendor/vcruntime")
          for n in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll")]

datas += collected

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "matplotlib", "IPython", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MiniHeaven",
    icon=str(ROOT / "packaging" / "icon.ico"),
    console=False,
    version=str(ROOT / "packaging" / "version.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="MiniHeaven")
